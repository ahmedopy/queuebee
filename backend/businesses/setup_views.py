"""Owner-managed resumable setup, lifecycle and policy APIs.
All writes use existing business lock and existing workspace authorization.
No simulated tickets are written to the database.
"""
import json
from datetime import date
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from accounts.permissions import resolve_access, require_owner, require_branch, require_permission, require_business_wide_scope
from queues.models import Ticket
from .configuration_views import ConfigurationView, StaleConfiguration
from .configuration_serializers import StrictSerializer, validate_values
from .models import (Business, Branch, BranchLifecycle, OnboardingDraft, SetupAudit, Service, BranchService,
                     AdvancedServicePolicy, OfferingPolicy, Counter, StaffShift)
from .setup_domain import readiness, state_for, effective_admission
from .services import require_active_subscription
from .views import check_quota, Conflict

class Revision(StrictSerializer):
    revision = serializers.IntegerField(min_value=0)

class DraftInput(Revision):
    step = serializers.IntegerField(min_value=1,max_value=6)
    values = serializers.DictField(child=serializers.CharField(max_length=2000, allow_blank=True))

    def validate_values(self, values):
        # No credentials, payment data, or arbitrary fields in a setup draft.
        allowed = {"business_name","business_slug","branch_name","branch_slug","branch_address",
                   "service_name","service_slug","token_prefix","counter_number","counter_label","plan_code","address","description","prefix"}
        if set(values)-allowed:
            raise ValidationError("Unsupported draft fields.")
        return values

class BranchInput(Revision):
    region = serializers.CharField(max_length=100,allow_blank=True,required=False)
    department = serializers.CharField(max_length=100,allow_blank=True,required=False)
    latitude = serializers.DecimalField(max_digits=9,decimal_places=6,min_value=-90,max_value=90,allow_null=True,required=False)
    longitude = serializers.DecimalField(max_digits=9,decimal_places=6,min_value=-180,max_value=180,allow_null=True,required=False)
    holidays = serializers.ListField(child=serializers.DateField(),max_length=366,required=False)
    state = serializers.ChoiceField(choices=BranchLifecycle.State.values,required=False)

class PolicyInput(Revision):
    values = serializers.JSONField(required=False,default=dict)
    reset = serializers.ListField(child=serializers.ChoiceField(choices=("schedule","capacity","timeout")),max_length=3,required=False,default=list)
    def validate_values(self, values):
        return validate_values(values, {"schedule","capacity","timeout"})
    def validate(self, attrs):
        if set(attrs["values"]) & set(attrs["reset"]) or len(attrs["reset"]) != len(set(attrs["reset"])):
            raise ValidationError("Invalid reset keys.")
        return attrs

def parse(cls, request):
    s=cls(data=request.data);s.is_valid(raise_exception=True);return s.validated_data

def lock(request, page, action="edit", branch_id=None, owner=False):
    access=resolve_access(request)
    def authorize(a):
        require_permission(a,page,action)
        if owner: require_owner(a)
        if branch_id is not None: require_branch(a,branch_id)
    authorize(access)
    business=Business.objects.select_for_update().get(pk=access.business_id)
    access=resolve_access(request,business.pk)
    authorize(access)
    require_active_subscription(business)
    return business,access

def audit(request,business,operation,changes):
    SetupAudit.objects.create(business=business,actor=request.user,operation=operation,changes=changes)

def check_revision(row, expected):
    if (row.revision if row else 0)!=expected:
        raise StaleConfiguration()

def draft_payload(row):
    return {"revision":row.revision,"step":row.step,"values":row.values,"records":row.records} if row else {"revision":0,"step":1,"values":{},"records":{}}

class OnboardingView(ConfigurationView):
    def get(self, request):
        a=resolve_access(request);require_owner(a)
        return Response(draft_payload(OnboardingDraft.objects.filter(business_id=a.business_id).first()))
    @transaction.atomic
    def patch(self,request):
        b,a=lock(request,"setup",owner=True)
        d=parse(DraftInput,request)
        row=OnboardingDraft.objects.filter(business=b).first()
        check_revision(row,d["revision"])
        before=draft_payload(row)
        if d["step"] != before["step"]:
            raise ValidationError("Save the current onboarding step; use advance to complete it.")
        row,_=OnboardingDraft.objects.update_or_create(business=b,defaults={"step":d["step"],"values":d["values"],"revision":d["revision"]+1})
        audit(request,b,"onboarding_draft",{"step":row.step,"revision":row.revision})
        return Response(draft_payload(row))

def lifecycle_payload(branch,row):
    return {"branch_id":branch.pk,"state":state_for(branch),"revision":row.revision if row else 0,
            "region":row.region if row else "", "department":row.department if row else "",
            "latitude":str(row.latitude) if row and row.latitude is not None else None,
            "longitude":str(row.longitude) if row and row.longitude is not None else None,
            "holidays":row.holidays if row else [],"readiness":readiness(branch),
            "admission":effective_admission(branch)}

class BranchLifecycleView(ConfigurationView):
    def get(self,request,branch_id):
        a=resolve_access(request);require_permission(a,"branches","view");require_branch(a,branch_id)
        branch=get_object_or_404(Branch,pk=branch_id,business_id=a.business_id)
        return Response(lifecycle_payload(branch,BranchLifecycle.objects.filter(branch=branch).first()))
    @transaction.atomic
    def patch(self,request,branch_id):
        d=parse(BranchInput,request)
        b,a=lock(request,"branches",branch_id=branch_id)
        if not a.is_owner:
            if a.role_code!="MANAGER" or set(d)!={"revision","state"} or d["state"]!="EMERGENCY":
                require_owner(a)
            require_permission(a,"queue","edit")
        branch=get_object_or_404(Branch,pk=branch_id,business=b)
        row=BranchLifecycle.objects.filter(branch=branch).first()
        check_revision(row,d["revision"]);before=lifecycle_payload(branch,row)
        target=d.get("state",before["state"])
        if before["state"]=="ARCHIVED" and target!="ARCHIVED":
            raise ValidationError("Archived branches cannot be reopened through this endpoint.")
        if target!=before["state"]:
            if target in ("READY","OPEN") and not readiness(branch)["ready"]:
                raise Conflict("Resolve branch readiness checks before launching.")
            if target in ("DRAFT","CLOSED","ARCHIVED") and Ticket.objects.filter(branch=branch,status__in=Ticket.ACTIVE_STATUSES).exists():
                raise Conflict("Finish the active queue before closing or archiving.")
            if target in ("DRAFT","CLOSED","ARCHIVED"):
                from queues.appointments import reservations
                if reservations().filter(appointment__branch=branch).exists():
                    raise Conflict("Resolve active and future appointments before closing or archiving.")
            if target=="ARCHIVED" and StaffShift.objects.filter(counter__branch=branch,state__in=("SCHEDULED","WORKING","BREAK")).exists():
                raise Conflict("Resolve scheduled and active shifts before archiving.")
        if row is None:row=BranchLifecycle(branch=branch,state=before["state"])
        for key in ("region","department","latitude","longitude"):
            if key in d:setattr(row,key,d[key])
        if (row.latitude is None)!=(row.longitude is None):
            raise ValidationError("Provide both latitude and longitude, or neither.")
        if "holidays" in d:
            if len(set(d["holidays"]))!=len(d["holidays"]):raise ValidationError("Duplicate holidays.")
            row.holidays=sorted(x.isoformat() for x in d["holidays"])
        row.state=target;row.revision+=1;row.save()
        if target=="ARCHIVED":
            Counter.objects.filter(branch=branch,is_open=True).update(is_open=False)
            branch.is_active=False;branch.save(update_fields=["is_active"])
        after=lifecycle_payload(branch,row)
        audit(request,b,"branch_lifecycle",{"before":before,"after":after})
        return Response(after)

class ServicePolicyView(ConfigurationView):
    def get_objects(self,request,service_id,offering_id,action):
        a=resolve_access(request);require_permission(a,"services",action)
        if offering_id is not None:
            offering=get_object_or_404(BranchService,pk=offering_id,branch__business_id=a.business_id,service__business_id=a.business_id)
            require_branch(a,offering.branch_id)
            return a,offering.service,offering
        require_business_wide_scope(a)
        return a,get_object_or_404(Service,pk=service_id,business_id=a.business_id),None
    def payload(self,service,offering):
        master=AdvancedServicePolicy.objects.filter(service=service).first()
        defaults=master.values if master else {}
        override=OfferingPolicy.objects.filter(offering=offering).first() if offering else None
        values=override.overrides if override else {}
        return {"revision":master.revision if master else 0,"defaults":defaults,"overrides":values,
                "effective":{**defaults,**values},"enforcement_active":False}
    def get(self,request,service_id=None,offering_id=None):
        a,s,o=self.get_objects(request,service_id,offering_id,"view")
        return Response(self.payload(s,o))
    @transaction.atomic
    def patch(self,request,service_id=None,offering_id=None):
        a,s,o=self.get_objects(request,service_id,offering_id,"edit")
        b,_=lock(request,"services",branch_id=o.branch_id if o else None)
        a,s,o=self.get_objects(request,service_id,offering_id,"edit")
        d=parse(PolicyInput,request);before=self.payload(s,o)
        if before["revision"]!=d["revision"]:raise StaleConfiguration()
        values={**(before["overrides"] if o else before["defaults"]),**d["values"]}
        for key in d["reset"]:values.pop(key,None)
        master,_=AdvancedServicePolicy.objects.update_or_create(service=s,defaults={"values":before["defaults"] if o else values,"revision":d["revision"]+1})
        if o:OfferingPolicy.objects.update_or_create(offering=o,defaults={"overrides":values})
        after=self.payload(s,o)
        audit(request,b,"service_policy",{"service_id":s.pk,"offering_id":o.pk if o else None,"before":before,"after":after})
        return Response(after)
