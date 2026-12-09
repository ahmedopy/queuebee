"""Public verification and owner-controlled first-visit bonus configuration."""
from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import NotFound, ValidationError
from django.conf import settings
from businesses.configuration_serializers import StrictSerializer
from businesses.configuration_views import ConfigurationView, lock_config, snapshot, owner, commit, changes
from businesses.models import Branch, Service
from accounts.permissions import resolve_access
from .journey_views import PublicJourneyBase, public_branch, parse, browser_id
from .services import ensure_browser
from .customer_identity import configured, issue_challenge, verify_challenge, remember, current_customer, completed_visits

class PhoneInput(StrictSerializer):
    phone=serializers.RegexField(r"^\+[1-9][0-9]{7,14}$",max_length=16)

class CodeInput(StrictSerializer):
    token=serializers.UUIDField()
    code=serializers.RegexField(r"^[0-9]{6}$",max_length=6)

class IdentityBase(PublicJourneyBase):
    def initial(self,request,*args,**kwargs):
        super().initial(request,*args,**kwargs)
        if not getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False):
            raise NotFound("Managed journey rollout is disabled.")

class IdentityStatus(IdentityBase):
    def get(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        customer=current_customer(request,b.business_id,browser_id(request))
        return Response({"verification_available":configured(),"verified":bool(customer),
                         "completed_visits":completed_visits(customer) if customer else None})

class StartVerification(IdentityBase):
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        d=parse(PhoneInput,request)
        token=issue_challenge(b.business,ensure_browser(request),d["phone"])
        return Response({"token":str(token),"expires_in":300},status=201)

class ConfirmVerification(IdentityBase):
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        d=parse(CodeInput,request)
        customer=verify_challenge(b.business,browser_id(request),d["token"],d["code"]) if browser_id(request) else None
        if customer is None:
            # The verification transaction has finished; failed attempts are not rolled back.
            return Response({"code":"OTP_INVALID","detail":"Invalid or expired verification code."},status=400)
        remember(request,customer,browser_id(request))
        return Response({"verified":True,"completed_visits":completed_visits(customer)})

class ForgetIdentity(IdentityBase):
    def post(self,request,business_slug,branch_slug):
        b=public_branch(business_slug,branch_slug)
        identities=request.session.get("verified_customers",{})
        identities.pop(str(b.business_id),None)
        request.session["verified_customers"]=identities
        return Response({"verified":False})

class BonusInput(StrictSerializer):
    revision=serializers.IntegerField(min_value=0)
    enabled=serializers.BooleanField()
    type=serializers.ChoiceField(choices=["fixed","percentage"])
    value=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
    minimum=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
    valid_from=serializers.DateField(allow_null=True)
    valid_until=serializers.DateField(allow_null=True)
    stacking=serializers.BooleanField()
    service_ids=serializers.ListField(child=serializers.IntegerField(min_value=1),max_length=500)
    branch_ids=serializers.ListField(child=serializers.IntegerField(min_value=1),max_length=100)
    def validate(self,d):
        if d["type"]=="percentage" and d["value"]>100:
            raise ValidationError("Percentage must be at most 100.")
        if d["enabled"] and (d["value"]<=0 or not d["service_ids"] or not d["branch_ids"]):
            raise ValidationError("Enabled bonus needs positive value, services and branches.")
        if d["valid_from"] and d["valid_until"] and d["valid_from"]>d["valid_until"]:
            raise ValidationError("Invalid validity interval.")
        for field in ("service_ids","branch_ids"):
            if len(d[field])!=len(set(d[field])):
                raise ValidationError("Duplicate selections.")
        return d

DEFAULT={"enabled":False,"type":"percentage","value":"0.00","minimum":"0.00","valid_from":None,"valid_until":None,"stacking":False,"service_ids":[],"branch_ids":[]}

class BonusSettings(ConfigurationView):
    def get(self,request):
        access=resolve_access(request);owner(access)
        revision,values=snapshot(access.business_id)
        return Response({"revision":revision,"bonus":values.get("first_time_bonus",DEFAULT),
                         "verification_available":configured(),
                         "services":list(Service.objects.filter(business_id=access.business_id).order_by("pk").values("id","name","is_active")),
                         "branches":list(Branch.objects.filter(business_id=access.business_id).order_by("pk").values("id","name","is_active"))})
    @transaction.atomic
    def patch(self,request):
        owner(resolve_access(request))
        d=parse(BonusInput,request)
        business,access,revision,before=lock_config(request,d.pop("revision"),owner)
        for model,key in ((Service,"service_ids"),(Branch,"branch_ids")):
            if model.objects.filter(business=business,pk__in=d[key]).count()!=len(d[key]):
                raise ValidationError("Selections must belong to this business.")
        for key in ("value","minimum"):
            d[key]=str(d[key])
        for key in ("valid_from","valid_until"):
            d[key]=d[key].isoformat() if d[key] else None
        after={**before,"first_time_bonus":d}
        new_revision=commit(business,request.user,revision,after,"business_defaults",changes(before,after,scope="business"))
        return Response({"revision":new_revision,"bonus":d,"verification_available":configured()})


class ReviewSummary(ConfigurationView):
    def get(self,request):
        from django.db.models import Avg,Count
        from accounts.permissions import require_permission,require_branch_scope
        from .models import JourneyReview
        access=resolve_access(request)
        require_permission(access,"services","view")
        require_branch_scope(access)
        qs=JourneyReview.objects.filter(stage__journey__business_id=access.business_id,
                                       stage__ticket__status="COMPLETED")
        if access.branch_ids is not None:
            qs=qs.filter(stage__offering__branch_id__in=access.branch_ids)
        summary=qs.aggregate(count=Count("pk"),average=Avg("rating"))
        return Response({"count":summary["count"],"average":round(summary["average"],2) if summary["average"] is not None else None,
            "distribution":list(qs.values("rating").annotate(count=Count("pk")).order_by("-rating")),
            "services":list(qs.values("stage__offering__service_id","stage__offering__service__name").annotate(count=Count("pk"),average=Avg("rating")).order_by("stage__offering__service_id")),
            "staff":list(qs.filter(stage__assigned_staff__isnull=False).values("stage__assigned_staff_id","stage__assigned_staff__user__first_name").annotate(count=Count("pk"),average=Avg("rating")).order_by("stage__assigned_staff_id"))})
