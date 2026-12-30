from datetime import datetime, time, timedelta, timezone as utc_timezone
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from businesses.configuration_serializers import StrictSerializer
from businesses.models import Branch, BranchService
from businesses.setup_views import audit
from .journey_views import PublicJourneyBase, public_branch, browser_id, parse, Selection
from .customer_identity import current_customer
from .rbac_access import PrivateQueueMixin,get_queue_scope,require_target_branch
from .models import Appointment, AppointmentPolicy, AppointmentChangeProposal, CustomerJourney, JourneyPayment, TicketEvent
from .appointments import planned_slots, reserve, reschedule, check_in, event, payload, reservation_quote_hash
from .services import fail,lock_queue_configuration, QueueConflict, eligible_counter_mappings
from .journey_domain import digest
from .payments import record, data as payment_data

class PolicyInput(StrictSerializer):
    revision=serializers.IntegerField(min_value=0)
    enabled=serializers.BooleanField()
    horizon_days=serializers.IntegerField(min_value=1,max_value=90)
    slot_minutes=serializers.ChoiceField(choices=[5,10,15,20,30,60])
    lead_minutes=serializers.IntegerField(min_value=0,max_value=10080)
    late_minutes=serializers.IntegerField(min_value=0,max_value=60)

class QuoteInput(StrictSerializer):
    special_assistance=serializers.BooleanField(required=False)
    selections=Selection(many=True,min_length=1,max_length=10)
    starts_at=serializers.DateTimeField()
    package_id=serializers.IntegerField(min_value=1,allow_null=True,required=False,default=None)

class BookInput(QuoteInput):
    request_id=serializers.UUIDField()
    quote_hash=serializers.RegexField(r"^[a-f0-9]{64}$")

class ChangeInput(QuoteInput):
    revision=serializers.IntegerField(min_value=0)
    quote_hash=serializers.RegexField(r"^[a-f0-9]{64}$")

class Revision(StrictSerializer):
    revision=serializers.IntegerField(min_value=0)

class PaymentInput(StrictSerializer):
    request_id=serializers.UUIDField()
    amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
    reference=serializers.CharField(max_length=100,allow_blank=False)

def manager(access):
    if not (access.is_owner or access.role_code=="MANAGER"):
        raise PermissionDenied("Owner or manager required.")

def get_branch(request,pk,action="view"):
    access,scope=get_queue_scope(request,action=action)
    branch=get_object_or_404(Branch,pk=pk,business_id=access.business_id)
    require_target_branch(access,scope,branch.pk)
    return access,branch

def policy_data(row):
    return {k:getattr(row,k) for k in ("enabled","horizon_days","slot_minutes","lead_minutes","late_minutes","revision")}

class AppointmentConfiguration(PrivateQueueMixin,APIView):
    def get(self,request,branch_id):
        _,b=get_branch(request,branch_id)
        return Response(policy_data(AppointmentPolicy.objects.filter(branch=b).first() or AppointmentPolicy(branch=b)))
    @transaction.atomic
    def patch(self,request,branch_id):
        access,b=get_branch(request,branch_id,"edit");manager(access)
        lock_queue_configuration(b.business_id)
        access,b=get_branch(request,branch_id,"edit");manager(access)
        d=parse(PolicyInput,request)
        row=AppointmentPolicy.objects.filter(branch=b).first() or AppointmentPolicy(branch=b)
        if row.revision!=d.pop("revision"): fail("STALE_CONFIGURATION","Refresh policy before editing.")
        if d["enabled"]:
            from businesses.entitlements import require_feature
            require_feature(b.business,"appointments")
        if not d["enabled"] and Appointment.objects.filter(branch=b,state__in=["RESERVED","CHECKED_IN"]).exclude(journey__state__in=["COMPLETED","CANCELLED","ABANDONED"]).exists():
            fail("ACTIVE_RESERVATIONS","Resolve active appointments before disabling.")
        before=policy_data(row)
        for k,v in d.items(): setattr(row,k,v)
        row.revision+=1;row.save()
        audit(request,b.business,"appointment_policy",{"branch_id":b.pk,"before":before,"after":policy_data(row)})
        return Response(policy_data(row))

def verified(request,b):
    c=current_customer(request,b.business_id,browser_id(request))
    if c is None: raise PermissionDenied("Verify your mobile number to manage appointments.")
    return c

def own(request,token):
    row=get_object_or_404(Appointment.objects.select_related("branch","journey"),token=token)
    c=verified(request,row.branch)
    if row.browser_session_id!=browser_id(request) or row.customer_id!=c.pk:
        raise PermissionDenied("Original verified browser required.")
    return row

class AppointmentPublicQuote(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        # Advisory only: browsing and quoting never require a verified identity
        # or create a reservation. The booking endpoint still requires both.
        customer=current_customer(request,b.business_id,browser_id(request))
        lock_queue_configuration(b.business_id)
        d=parse(QuoteInput,request)
        _,rows,plan=planned_slots(b,d["selections"],d["starts_at"],d["package_id"],special_assistance=d.get("special_assistance",False))
        if customer is not None and Appointment.objects.filter(
                customer=customer,state="RESERVED",starts_at__lt=rows[-1][4],
                ends_at__gt=rows[0][3]).exists():
            fail("CUSTOMER_OVERLAP","You already have a reservation during this interval.")
        return Response({**plan,"quote_hash":reservation_quote_hash(plan,rows),"advisory":True})

class SlotSearchInput(StrictSerializer):
    special_assistance=serializers.BooleanField(required=False)
    selections=Selection(many=True,min_length=1,max_length=10)
    day=serializers.DateField()
    cursor=serializers.IntegerField(min_value=0,max_value=1439,default=0)
    package_id=serializers.IntegerField(min_value=1,allow_null=True,required=False,default=None)


class AppointmentSlots(PublicJourneyBase):
    def post(self,request,business_slug,branch_slug):
        from .appointments import policy
        from .journey_domain import policy_for
        b=public_branch(business_slug,branch_slug)
        # Existing verified customers get their overlap filter; anonymous
        # visitors can discover the same public capacity without an OTP.
        customer=current_customer(request,b.business_id,browser_id(request))
        d=parse(SlotSearchInput,request)
        p=policy(b)
        tz=ZoneInfo(policy_for(b)[1].get("timezone") or "Asia/Dhaka")
        now=timezone.localtime(timezone.now(),tz)
        day=d["day"]
        if day<now.date() or day>(now+timedelta(days=p.horizon_days)).date():
            raise serializers.ValidationError("Date is outside the configured booking horizon.")
        step=p.slot_minutes
        cursor=((d["cursor"]+step-1)//step)*step
        # Bounded advisory search. Booking still recomputes the entire quote
        # under the business lock and never treats these slots as reservations.
        earliest=timezone.localtime(timezone.now()+timedelta(minutes=p.lead_minutes),tz)
        if earliest.date()==day:
            minute=earliest.hour*60+earliest.minute+int(bool(earliest.second or earliest.microsecond))
            cursor=max(cursor,((minute+step-1)//step)*step)
        elif earliest.date()>day:
            cursor=1440
        result=[]
        checked=0
        while cursor<1440 and checked<24 and len(result)<12:
            wall=datetime.combine(day,time.min)+timedelta(minutes=cursor)
            start=wall.replace(tzinfo=tz)
            cursor+=step;checked+=1
            # Skip nonexistent or ambiguous wall times. Exact offset-aware
            # timestamps still work on the normal quote endpoint.
            if (start.astimezone(utc_timezone.utc).astimezone(tz).replace(tzinfo=None)!=wall
                or start.replace(fold=1).utcoffset()!=start.utcoffset()):
                continue
            try:
                _,rows,plan=planned_slots(b,d["selections"],start,d["package_id"],special_assistance=d.get("special_assistance",False))
            except QueueConflict as exc:
                if exc.get_codes() in ("BOOKING_WINDOW","OUTSIDE_SCHEDULE","SLOT_UNAVAILABLE","PACKAGE_UNAVAILABLE"):
                    continue
                raise
            if customer is not None and Appointment.objects.filter(customer=customer,state="RESERVED",
                    starts_at__lt=rows[-1][4],ends_at__gt=rows[0][3]).exists():
                continue
            result.append({"starts_at":rows[0][3].isoformat(),"ends_at":rows[-1][4].isoformat(),
                "price_snapshot":plan["price_snapshot"]})
        return Response({"day":str(day),"timezone":str(tz),"slots":result,"next_cursor":cursor if cursor<1440 else None,
            "advisory":True})


class AppointmentBook(PublicJourneyBase):
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        c=verified(request,b)
        row,new=reserve(b,browser_id(request),c,parse(BookInput,request))
        return Response(payload(row),status=201 if new else 200)

class AppointmentDetail(PublicJourneyBase):
    def get(self,request,token):
        a=own(request,token)
        result=payload(a)
        result["change_proposals"]=[proposal_data(p,a.revision) for p in a.change_proposals.select_related("appointment").filter(state="PENDING").order_by("-pk")[:10]]
        result["events"]=[{"id":e.pk,"kind":e.kind,"created_at":e.created_at.isoformat()} for e in a.events.order_by("pk")[:200]]
        return Response(result)

class AppointmentRescheduleQuote(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token):
        a=own(request,token)
        lock_queue_configuration(a.branch.business_id)
        if a.state!="RESERVED" or a.starts_at<=timezone.now(): fail("INVALID_STATE","Reservation cannot be rescheduled.")
        d=parse(QuoteInput,request)
        _,_,plan=planned_slots(a.branch,d["selections"],d["starts_at"],d["package_id"],exclude=a)
        return Response({**plan,"quote_hash":digest(plan),"revision":a.revision})

class AppointmentChange(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token,action):
        a=own(request,token)
        lock_queue_configuration(a.branch.business_id)
        a.refresh_from_db()
        if action=="reschedule":
            a=reschedule(a,parse(ChangeInput,request))
        elif action=="check-in":
            a=check_in(a)
        elif action=="cancel":
            d=parse(Revision,request)
            if a.state!="RESERVED" or a.revision!=d["revision"]: fail("STALE_APPOINTMENT","Reservation has changed.")
            a.state="CANCELLED";a.revision+=1;a.save(update_fields=["state","revision"]);event(a,"CANCELLED")
        return Response(payload(a))

def proposal_data(row, revision):
    stale=row.state=="PENDING" and (row.expires_at<=timezone.now() or row.base_revision!=revision or row.appointment.state!="RESERVED")
    return {"id":row.pk,"state":"STALE" if stale else row.state,"reason":row.reason,
        "expires_at":row.expires_at.isoformat(),"base_revision":row.base_revision,
        "plan":row.plan}


class ManagerChangeInput(StrictSerializer):
    revision=serializers.IntegerField(min_value=0)
    starts_at=serializers.DateTimeField()
    keep_staff=serializers.BooleanField(default=True)
    reason=serializers.CharField(max_length=160,allow_blank=False)


class AppointmentAdminPropose(PrivateQueueMixin,APIView):
    @transaction.atomic
    def post(self,request,branch_id,pk):
        access,b=get_branch(request,branch_id,"edit");manager(access)
        lock_queue_configuration(b.business_id)
        access,b=get_branch(request,branch_id,"edit");manager(access)
        a=get_object_or_404(Appointment.objects.select_for_update(),pk=pk,branch=b)
        d=parse(ManagerChangeInput,request)
        now=timezone.now()
        if a.state!="RESERVED" or a.revision!=d["revision"] or a.starts_at<=now:
            fail("STALE_APPOINTMENT","Reservation has changed.")
        # Existing services cannot be added or removed by this manager action.
        selections=[{"branch_service_id":r.offering_id,"preferred_staff_id":r.shift.membership_id if d["keep_staff"] else None}
                    for r in a.stages.select_related("shift")]
        req={"selections":selections,"starts_at":d["starts_at"],"package_id":a.price_snapshot.get("package_id")}
        _,rows,plan=planned_slots(b,selections,req["starts_at"],req["package_id"],exclude=a)
        if Appointment.objects.filter(customer=a.customer,state="RESERVED",starts_at__lt=rows[-1][4],
                ends_at__gt=rows[0][3]).exclude(pk=a.pk).exists():
            fail("CUSTOMER_OVERLAP","The proposed time conflicts with another reservation.")
        expires=min(now+timedelta(minutes=30),a.starts_at,rows[0][3])
        if expires<=now: fail("BOOKING_WINDOW","Choose a future time for customer review.")
        old=a.change_proposals.filter(state="PENDING").first()
        if old:
            if old.base_revision==a.revision and old.expires_at>now:
                fail("PROPOSAL_PENDING","A customer decision is already pending.")
            old.state="STALE";old.decided_at=now;old.save(update_fields=["state","decided_at"])
        req["starts_at"]=req["starts_at"].isoformat()
        proposal=AppointmentChangeProposal.objects.create(appointment=a,actor=request.user,base_revision=a.revision,
            reason=d["reason"],proposed_request=req,plan=plan,quote_hash=digest(plan),expires_at=expires)
        event(a,"CHANGE_PROPOSED",request.user,{"proposal_id":proposal.pk})
        return Response(proposal_data(proposal,a.revision),status=201)


class AppointmentProposalDecision(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token,proposal_id):
        from .journey_views import DecisionInput
        a=own(request,token)
        lock_queue_configuration(a.branch.business_id)
        a=Appointment.objects.select_for_update().get(pk=a.pk)
        row=get_object_or_404(AppointmentChangeProposal.objects.select_for_update(),pk=proposal_id,appointment=a)
        accept=parse(DecisionInput,request)["accept"]
        if row.state in ("ACCEPTED","DECLINED") and (row.state=="ACCEPTED")==accept:
            return Response({"proposal":proposal_data(row,a.revision),"appointment":payload(a)})
        if row.state!="PENDING" or row.expires_at<=timezone.now() or row.base_revision!=a.revision or a.state!="RESERVED":
            fail("STALE_PROPOSAL","This proposal is no longer available.")
        if accept:
            validated=ChangeInput(data={**row.proposed_request,"revision":row.base_revision,"quote_hash":row.quote_hash})
            validated.is_valid(raise_exception=True)
            # All live capacity and quote checks run again atomically.
            # A failure leaves the original reservation unchanged.
            a=reschedule(a,validated.validated_data)
        row.state="ACCEPTED" if accept else "DECLINED";row.decided_at=timezone.now()
        row.save(update_fields=["state","decided_at"])
        event(a,"CHANGE_"+row.state,details={"proposal_id":row.pk})
        return Response({"proposal":proposal_data(row,a.revision),"appointment":payload(a)})


class AppointmentList(PrivateQueueMixin,APIView):
    def get(self,request,branch_id):
        access,b=get_branch(request,branch_id)
        qs=Appointment.objects.filter(branch=b).select_related("journey").order_by("-starts_at","-pk")
        if access.role_code=="STAFF": qs=qs.filter(stages__shift__membership=access.membership).distinct()
        # Never expose the customer tracking token to the internal list.
        return Response({"results":[{**{k:v for k,v in payload(a).items() if k not in ("token","journey_token")},
            "change_proposals":[proposal_data(p,a.revision) for p in a.change_proposals.select_related("appointment").order_by("-pk")[:5]]}
            for a in qs[:100]],"truncated":qs.count()>100})

class AppointmentAdminCancel(PrivateQueueMixin,APIView):
    @transaction.atomic
    def post(self,request,branch_id,pk):
        access,b=get_branch(request,branch_id,"edit");manager(access)
        lock_queue_configuration(b.business_id)
        a=get_object_or_404(Appointment,pk=pk,branch=b)
        d=parse(Revision,request)
        if a.state!="RESERVED" or a.revision!=d["revision"]: fail("STALE_APPOINTMENT","Reservation has changed.")
        a.state="CANCELLED";a.revision+=1;a.save(update_fields=["state","revision"]);event(a,"CANCELLED_BY_MANAGER",request.user)
        return Response({"id":a.pk,"state":a.state,"revision":a.revision})

class PaymentList(PrivateQueueMixin,APIView):
    def get(self,request):
        access,branch=get_queue_scope(request,action="view");manager(access)
        qs=JourneyPayment.objects.filter(journey__business_id=access.business_id,journey__branch__business_id=access.business_id)
        if access.branch_ids is not None: qs=qs.filter(journey__branch_id__in=access.branch_ids)
        if branch is not None: qs=qs.filter(journey__branch_id=branch)
        from django.db.models import Q
        qs=qs.filter(Q(state="DUE")|Q(gateway_receipts__isnull=False)).distinct().select_related("journey").order_by("-pk")
        return Response({"results":[{"journey_id":p.journey_id,"branch_id":p.journey.branch_id,**payment_data(p.journey),"gateway_receipts":[{"id":r.pk,"transaction_id":r.transaction_id,"amount":str(r.amount),"currency":r.currency,"outcome":r.outcome,"refund_state":r.refund_state,"refund_available":__import__("queues.providers",fromlist=["configured"]).configured("refund") and r.refund_state!="REFUNDED" and (r.outcome=="REVIEW_REQUIRED" or p.journey.state in ("COMPLETED","CANCELLED","ABANDONED"))} for r in p.gateway_receipts.order_by("-pk")[:20]]} for p in qs[:100]],"truncated":qs.count()>100})

class PaymentRecord(PrivateQueueMixin,APIView):
    def post(self,request,pk):
        access,branch=get_queue_scope(request,action="edit");manager(access)
        j=get_object_or_404(CustomerJourney,pk=pk,business_id=access.business_id,branch__business_id=access.business_id)
        require_target_branch(access,branch,j.branch_id)
        record(j,request.user,parse(PaymentInput,request))
        j.refresh_from_db()
        return Response(payment_data(j))

class JourneyNotifications(PublicJourneyBase):
    def get(self,request,token):
        from .journey_views import get_journey
        j=get_journey(token,request)
        events=TicketEvent.objects.filter(ticket__journey_stage__journey=j).order_by("-pk")[:100]
        return Response({"events":[{"id":f"ticket-{e.pk}","kind":e.reason,"status":e.to_status,"created_at":e.created_at.isoformat()} for e in reversed(list(events))],
            "external_delivery":__import__("queues.providers",fromlist=["configured"]).configured("notification") and bool(j.customer_id),
            "notification_opt_in":__import__("queues.notifications",fromlist=["preference"]).preference(j.customer)})


class AppointmentCapability(PublicJourneyBase):
    def get(self,request,business_slug,branch_slug):
        from .appointments import policy
        from .customer_identity import configured
        from rest_framework.exceptions import APIException
        b=public_branch(business_slug,branch_slug)
        try:
            p=policy(b)
        except APIException:
            return Response({"enabled":False,"verification_available":configured()})
        from .journey_domain import policy_for
        from businesses.setup_domain import admission_allowed
        tz=ZoneInfo(policy_for(b)[1].get("timezone") or "Asia/Dhaka")
        now=timezone.localtime(timezone.now(),tz)
        # Advance booking is independent of today's queue capacity or hours.
        all_mappings=eligible_counter_mappings(branch_id=b.pk,business_id=b.business_id)
        mappings=all_mappings.filter(counter__counterprofile__dedicated=False)
        offerings=BranchService.objects.filter(branch=b,is_active=True,service__is_active=True,
            service__business_id=b.business_id).filter(Exists(mappings.filter(branch_service_id=OuterRef("pk"))))
        services=[{"id":o.pk,"branch_service_id":o.pk,"service_id":o.service_id,"name":o.service.name,
            "description":o.service.description,"token_prefix":o.token_prefix}
            for o in offerings.select_related("service").order_by("pk")] if admission_allowed(b) else []
        special_offerings=BranchService.objects.filter(branch=b,is_active=True,service__is_active=True,
            service__business_id=b.business_id).filter(Exists(all_mappings.filter(
                counter__counterprofile__dedicated=True,branch_service_id=OuterRef("pk"))))
        special_services=[{"id":o.pk,"branch_service_id":o.pk,"service_id":o.service_id,"name":o.service.name,
            "description":o.service.description,"token_prefix":o.token_prefix}
            for o in special_offerings.select_related("service").order_by("pk")] if admission_allowed(b) else []
        return Response({"enabled":True,"verification_available":configured(),"policy":policy_data(p),
            "timezone":str(tz),"services":services,"special_services":special_services,"min_day":str(now.date()),
            "max_day":str((now+timedelta(days=p.horizon_days)).date())})
