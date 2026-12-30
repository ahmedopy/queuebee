"""Explicit managed-journey APIs. Browser ownership protects all customer mutations."""
import uuid
from django.conf import settings
from django.db import transaction, IntegrityError
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.utils.cache import patch_cache_control
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from businesses.models import Branch, Counter, ServicePackage, BranchService
from businesses.configuration_serializers import StrictSerializer
from .models import CustomerJourney, JourneyStage, JourneyReview, StaffChangeProposal, Ticket
from .services import ensure_browser, lock_queue_configuration, fail, add_event, transition_ticket, today_dhaka
from .journey_domain import (build_quote,digest,create_journey,payload,browser_owns,next_stage,activate,set_state,
    get_offering,candidates,assert_stage_operator,actor_can_operate,working_staff,OPEN)
from .rbac_access import PrivateQueueMixin,get_queue_scope,require_target_branch,scoped_ticket_queryset
from .throttles import PublicJoinThrottle,PublicTrackingThrottle,PublicCancelThrottle,PublicServicesThrottle
from .serializers import WorkspaceTicketSerializer

class Selection(StrictSerializer):
    branch_service_id=serializers.IntegerField(min_value=1)
    preferred_staff_id=serializers.IntegerField(min_value=1,allow_null=True,required=False,default=None)

class QuoteInput(StrictSerializer):
    special_assistance=serializers.BooleanField(required=False,default=False)
    selections=Selection(many=True,min_length=1,max_length=10)
    package_id=serializers.IntegerField(min_value=1,allow_null=True,required=False,default=None)
    channel=serializers.ChoiceField(choices=["walkin","remote"],required=False,default="walkin")
    def validate_selections(self,values):
        if len({v["branch_service_id"] for v in values})!=len(values):
            raise ValidationError("Repeated service selections are not supported.")
        return values

class JoinInput(QuoteInput):
    request_id=serializers.UUIDField()
    quote_hash=serializers.RegexField(r"^[a-f0-9]{64}$")
    location_proof=serializers.CharField(max_length=4096,required=False,write_only=True)

class DecisionInput(StrictSerializer):
    accept=serializers.BooleanField()

class ExceptionInput(StrictSerializer):
    reason=serializers.CharField(max_length=160,required=False,allow_blank=False)
    preferred_staff_id=serializers.IntegerField(min_value=1,required=False)
    counter_id=serializers.IntegerField(min_value=1,required=False)
    expected_status=serializers.ChoiceField(choices=["WAITING","HOLD","CALLED","SERVING"],required=False)

class ReviewInput(StrictSerializer):
    position=serializers.IntegerField(min_value=1)
    rating=serializers.IntegerField(min_value=1,max_value=5)
    comment=serializers.CharField(max_length=500,required=False,allow_blank=True,default="")

def parse(cls,request):
    s=cls(data=request.data);s.is_valid(raise_exception=True);return s.validated_data

def browser_id(request):
    try:
        return uuid.UUID(str(request.session.get("queuebee_browser_uuid")))
    except (ValueError,TypeError,AttributeError):
        return None

def public_branch(business_slug,branch_slug):
    return get_object_or_404(Branch.objects.select_related("business"),business__slug=business_slug,slug=branch_slug)

def get_journey(token,request,lock=False):
    j=get_object_or_404(CustomerJourney,tracking_token=token)
    # Stronger than legacy tracking: master journey details require original browser.
    browser_owns(j,browser_id(request))
    if lock:
        lock_queue_configuration(j.business_id)
        j=CustomerJourney.objects.select_for_update().get(pk=j.pk)
    return j

@method_decorator(csrf_protect,name="dispatch")
class PublicJourneyBase(APIView):
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[PublicJoinThrottle]
    def initial(self, request, *args, **kwargs):
        super().initial(request,*args,**kwargs)
        if isinstance(self, (StaffOptions, PublicPackageList, JourneyQuote, JourneyJoin)) and not getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False):
            raise NotFound("Managed journey rollout is disabled.")
    def finalize_response(self,request,response,*args,**kwargs):
        response=super().finalize_response(request,response,*args,**kwargs)
        patch_cache_control(response,private=True,no_store=True)
        return response

class StaffOptions(PublicJourneyBase):
    throttle_classes=[PublicServicesThrottle]
    def get(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        s=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("branch_service_id"))
        o=get_offering(b,s)
        from .journey_domain import check_admission,policy_for
        special=serializers.BooleanField().run_validation(request.query_params.get("special_assistance",False))
        # Advance special appointments use scheduled shifts, not today's working staff.
        appointment=special and request.query_params.get("visit_type")=="appointment"
        if not appointment:
            check_admission(o)
        vals,_=policy_for(b)
        enabled="features" not in vals or "Preferred staff" in vals["features"]
        if not enabled:
            return Response({"staff":[],**({"preferred_staff_enabled":False} if special else {})})
        if appointment:
            from .appointments import special_appointment_staff
            members=special_appointment_staff(o)
        else:
            members=(m for _,m in candidates(o,special_assistance=special))
        result={}
        for m in members:
            # No email, phone or other private staff identity fields.
            if m.pk in result:
                continue
            rating=JourneyReview.objects.filter(stage__assigned_staff=m,stage__journey__business=b.business,stage__ticket__status="COMPLETED")
            summary=rating.aggregate(average=Avg("rating"),count=Count("id"))
            result[m.pk]={"id":m.pk,"display_name":(m.user.first_name.strip() or f"Staff {m.pk}"),
                "average_rating":round(summary["average"],1) if summary["average"] is not None else None,"review_count":summary["count"]}
        return Response({"staff":list(result.values()),**({"preferred_staff_enabled":True} if special else {})})

class PublicPackageList(PublicJourneyBase):
    throttle_classes=[PublicServicesThrottle]
    def get(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        from .journey_domain import policy_for
        from businesses.setup_domain import admission_allowed
        from businesses.entitlements import feature_map
        from businesses.services import require_active_subscription
        vals,_=policy_for(b)
        if not feature_map(require_active_subscription(b.business).plan)["packages"] or not admission_allowed(b) or ("features" in vals and "Packages & offers" not in vals["features"]):
            return Response({"packages":[]})
        day=today_dhaka()
        rows=[]
        for p in ServicePackage.objects.filter(business=b.business,branches=b,is_active=True).prefetch_related("services"):
            if (p.valid_from and p.valid_from>day) or (p.valid_until and p.valid_until<day):
                continue
            ids=list(p.services.order_by("pk").values_list("pk",flat=True))
            offerings=list(BranchService.objects.filter(branch=b,service_id__in=ids,service__business=b.business,is_active=True,service__is_active=True))
            if len(offerings)!=len(ids) or len(ids)<2:
                continue
            rows.append({"id":p.pk,"name":p.name,"branch_service_ids":[o.pk for o in offerings],
                         "discount_type":p.discount_type,"discount_value":str(p.discount_value)})
        return Response({"packages":rows})

class JourneyQuote(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        lock_queue_configuration(b.business_id)
        d=parse(QuoteInput,request)
        from .customer_identity import current_customer
        _,price=build_quote(b,d["selections"],d["package_id"],current_customer(request,b.business_id,browser_id(request)),d["channel"],d["special_assistance"])
        return Response({"price_snapshot":price,"quote_hash":digest(price),"join_enabled":price["payment_timing"]!="before" or __import__("queues.payments",fromlist=["available"]).available()})

class JourneyJoin(PublicJourneyBase):
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        d=parse(JoinInput,request)
        browser=ensure_browser(request)
        try:
            from .customer_identity import current_customer
            from .remote_admission import proof_claims
            claims=None
            if d["channel"]=="remote" and not CustomerJourney.objects.filter(request_id=d["request_id"]).exists():
                claims=proof_claims(b,browser,d.get("location_proof"),"join")
            if d["channel"]!="remote" and d.get("location_proof"):
                raise ValidationError("Location proof is only accepted for remote admission.")
            j,new=create_journey(b,browser,d["request_id"],d["selections"],d["package_id"],d["quote_hash"],
                current_customer(request,b.business_id,browser),d["channel"],claims,d["special_assistance"])
        except IntegrityError:
            fail("ACTIVE_JOURNEY_EXISTS","Concurrent or duplicate journey request.")
        return Response(payload(j,browser),status=201 if new else 200)

class JourneyDetail(PublicJourneyBase):
    throttle_classes=[PublicTrackingThrottle]
    def get(self,request,token):
        return Response(payload(get_journey(token,request),browser_id(request)))

class JourneyRecover(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token,action):
        j=get_journey(token,request,True)
        if action=="retry":
            if j.state!="BLOCKED":
                fail("INVALID_TRANSITION","Only a blocked journey can be retried.")
            stage=next_stage(j)
            if not stage:
                fail("INVALID_TRANSITION","No next stage.")
            activate(stage)
        elif action=="cancel":
            from .models import JourneyPayment
            if JourneyPayment.objects.filter(journey=j,state="RECORDED",amount__gt=0).exists():
                fail("PAYMENT_REVIEW_REQUIRED","A recorded payment requires authorized reconciliation before cancellation.")
            if j.state=="BLOCKED":
                j.stages.filter(ticket__isnull=True).update(skipped=True)
                set_state(j,"CANCELLED")
            elif j.state=="ACTIVE":
                st=j.stages.filter(ticket__status="WAITING").first()
                if not st:
                    fail("INVALID_TRANSITION","Only waiting journeys can be cancelled by the customer.")
                transition_ticket(st.ticket_id,Ticket.Status.CANCELLED,browser_id=browser_id(request))
            else:
                fail("INVALID_TRANSITION","Journey is already closed.")
        return Response(payload(CustomerJourney.objects.get(pk=j.pk),browser_id(request)))

class ReviewCreate(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token):
        j=get_journey(token,request,True)
        d=parse(ReviewInput,request)
        from .journey_domain import policy_for
        vals,_=policy_for(j.branch)
        if "features" in vals and "Customer feedback" not in vals["features"]:
            fail("FEATURE_DISABLED","Feedback is not enabled.")
        stage=get_object_or_404(j.stages,position=d["position"],ticket__status="COMPLETED")
        if JourneyReview.objects.filter(stage=stage).exists():
            fail("REVIEW_EXISTS","Review already submitted.")
        review=JourneyReview.objects.create(stage=stage,rating=d["rating"],comment=d["comment"])
        return Response({"id":review.pk,"rating":review.rating,"verified_completed_service":True},status=201)

class StaffDecision(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token,proposal_id):
        j=get_journey(token,request,True)
        p=get_object_or_404(StaffChangeProposal.objects.select_for_update(of=("self","stage","stage__offering")).select_related("stage__ticket","stage__offering"),pk=proposal_id,stage__journey=j)
        d=parse(DecisionInput,request)
        stage=p.stage
        if p.state!="PENDING":
            fail("STALE_PROPOSAL","Proposal already decided.")
        if not stage.ticket_id or stage.ticket.status not in ("HOLD","WAITING") or (stage.assigned_staff_id or stage.preferred_staff_id)!=p.from_staff_id:
            fail("STALE_PROPOSAL","Assignment or state changed.")
        if d["accept"]:
            if not candidates(stage.offering,p.to_staff_id,stage.journey.special_assistance):
                fail("STAFF_UNAVAILABLE","Replacement no longer available.")
            stage.assigned_staff_id=p.to_staff_id
            stage.save(update_fields=["assigned_staff"])
        p.state="ACCEPTED" if d["accept"] else "DECLINED"
        p.decided_at=timezone.now();p.save(update_fields=["state","decided_at"])
        return Response(payload(j,browser_id(request)))

class ExceptionAction(PrivateQueueMixin,APIView):
    @transaction.atomic
    def post(self,request,ticket_id,action):
        access,branch=get_queue_scope(request,action="edit")
        lock_queue_configuration(access.business_id)
        ticket=get_object_or_404(scoped_ticket_queryset(access,branch).select_for_update(of=("self",)),pk=ticket_id)
        require_target_branch(access,branch,ticket.branch_id)
        d=parse(ExceptionInput,request)
        return self.execute(request,access,ticket,action,d)

    def execute(self,request,access,ticket,action,d):
        if d.get("expected_status",ticket.status)!=ticket.status:
            fail("STALE_TICKET","Ticket state changed after selection.")
        # Queue edit alone does not grant destructive manager powers.
        manager=access.is_owner or access.role_code=="MANAGER"
        if action in ("cancel","terminate","propose-staff","transfer","specific-call") and not manager:
            raise PermissionDenied("Manager or owner required.")
        if action in ("cancel","terminate","hold","return","transfer","propose-staff","specific-call") and not d.get("reason"):
            raise ValidationError("Reason required.")
        stage=JourneyStage.objects.filter(ticket=ticket).select_related("offering","assigned_staff").first()
        old=ticket.status
        if old in ("CALLED","SERVING"):
            assert_stage_operator(ticket,request.user)
        if stage and (stage.assigned_staff_id or stage.preferred_staff_id) and not manager:
            from accounts.models import Membership
            fixed=stage.assigned_staff_id or stage.preferred_staff_id
            if not Membership.objects.filter(pk=fixed,user=request.user,is_active=True).exists():
                raise PermissionDenied("Only the assigned operator or a manager may modify this ticket.")
        if action=="specific-call" and old=="WAITING":
            from .services import call_next
            target=get_object_or_404(Counter,pk=d.get("counter_id"),business_id=ticket.business_id,branch_id=ticket.branch_id)
            ticket=call_next(target,request.user,ticket_id=ticket.pk,specific_reason=d["reason"])
        elif action=="recall" and old=="CALLED":
            ticket.called_at=timezone.now();ticket.save(update_fields=["called_at"])
            add_event(ticket,old,old,actor=request.user,reason="RECALLED")
        elif action in ("hold","return") and old in ("WAITING","CALLED") and (action=="hold" or old=="CALLED"):
            ticket.status="HOLD" if action=="hold" else "WAITING"
            ticket.counter=None;ticket.called_at=None
            ticket.save(update_fields=["status","counter","called_at"])
            add_event(ticket,old,ticket.status,actor=request.user,reason=action.upper(),detail=d["reason"])
        elif action=="resume" and old=="HOLD":
            if ticket.queue_date!=today_dhaka():
                fail("INVALID_TRANSITION","Held ticket is from an earlier day.")
            from .models import QueueDay
            if QueueDay.objects.filter(branch_service=ticket.branch_service,local_date=ticket.queue_date,status="CLOSED").exists():
                fail("QUEUE_DAY_CLOSED","Queue day is closed.")
            ticket.status="WAITING";ticket.save(update_fields=["status"])
            add_event(ticket,old,"WAITING",actor=request.user,reason="RESUMED")
        elif action=="cancel" and old in ("WAITING","HOLD","CALLED"):
            ticket.status="CANCELLED";ticket.closed_at=timezone.now()
            ticket.save(update_fields=["status","closed_at"])
            add_event(ticket,old,"CANCELLED",actor=request.user,reason="STAFF_CANCELLED",detail=d["reason"])
        elif action=="terminate" and old=="SERVING":
            ticket.status="TERMINATED";ticket.closed_at=timezone.now()
            ticket.save(update_fields=["status","closed_at"])
            add_event(ticket,old,"TERMINATED",actor=request.user,reason="STAFF_TERMINATED",detail=d["reason"])
        elif action=="transfer" and old=="CALLED":
            from .models import AppointmentStage
            if stage and AppointmentStage.objects.filter(journey_stage=stage).exists():
                fail("APPOINTMENT_ASSIGNMENT_RESERVED","Reserved counter changes require a separate reservation change.")
            from businesses.models import CounterService
            target=get_object_or_404(Counter.objects.select_for_update(),pk=d.get("counter_id"),business_id=ticket.business_id,branch_id=ticket.branch_id,is_active=True,is_open=True)
            if target.pk==ticket.counter_id or Ticket.objects.filter(counter=target,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists() or not CounterService.objects.filter(counter=target,branch_service=ticket.branch_service,is_active=True).exists():
                fail("COUNTER_UNAVAILABLE","Target counter is occupied or incompatible.")
            from businesses.models import CounterProfile
            dedicated=CounterProfile.objects.filter(counter=target,dedicated=True).exists()
            if dedicated != bool(stage and stage.journey.special_assistance):
                fail("COUNTER_UNAVAILABLE","Target counter is incompatible with the customer routing category.")
            if stage and (not stage.assigned_staff_id or not any(m.pk==stage.assigned_staff_id for m in working_staff(target,ticket.branch_service_id))):
                fail("STAFF_CHANGE_CONSENT_REQUIRED","The same assigned staff must be eligible at the destination; otherwise request customer consent.")
            ticket.counter=target;ticket.called_at=timezone.now();ticket.save(update_fields=["counter","called_at"])
            add_event(ticket,old,old,actor=request.user,reason="RECALLED",detail=d["reason"])
        elif action=="propose-staff" and stage and old in ("HOLD","WAITING"):
            from .models import AppointmentStage
            if AppointmentStage.objects.filter(journey_stage=stage).exists():
                fail("APPOINTMENT_ASSIGNMENT_RESERVED","Reserved staff changes require a separate reservation change.")
            current=stage.assigned_staff_id or stage.preferred_staff_id
            target=d.get("preferred_staff_id")
            if not current or not target or target==current or not candidates(stage.offering,target,stage.journey.special_assistance):
                fail("STAFF_UNAVAILABLE","Choose an eligible replacement for an existing assignment.")
            if stage.staff_proposals.filter(state="PENDING").exists():
                fail("PROPOSAL_EXISTS","A proposal already awaits customer decision.")
            p=StaffChangeProposal.objects.create(stage=stage,from_staff_id=current,to_staff_id=target,created_by=request.user)
            return Response({"proposal_id":p.pk,"state":p.state},status=201)
        else:
            fail("INVALID_TRANSITION","Action not supported for the current state.")
        return Response(WorkspaceTicketSerializer(ticket).data)
