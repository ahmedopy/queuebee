"""Atomic, resumable wizard using the established configuration serializers."""
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from .configuration_views import ConfigurationView
from .setup_views import lock,parse,DraftInput,draft_payload,check_revision,audit
from .setup_domain import readiness
from .bulk_setup import create,unique_slug
from .views import check_quota,Conflict
from .models import (Branch,Service,BranchService,Counter,CounterService,BranchLifecycle,OnboardingDraft)
from .serializers import BranchSerializer,ServiceSerializer,BranchServiceSerializer,CounterSerializer,CounterServiceSerializer

def existing(model,b,records,key,**scope):
    row=model.objects.filter(pk=records.get(key),**scope).first()
    if row is None:raise Conflict("A previous setup record is unavailable. Resolve it in the existing management workspace.")
    return row

class OnboardingAdvanceView(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"setup",owner=True);d=parse(DraftInput,request)
        row=OnboardingDraft.objects.filter(business=b).first()
        check_revision(row,d["revision"]);before=draft_payload(row)
        step=before["step"]
        if step!=d["step"] or step>=6:raise Conflict("Reload the current onboarding step.")
        values=d["values"];records=dict(before["records"])
        try:
            if step==1:
                unique_slug(Branch,b,values.get("branch_slug",""));check_quota(b,"branches")
                br=create(BranchSerializer,{"name":values.get("branch_name",""),"slug":values.get("branch_slug",""),"address":values.get("address","")},business=b)
                BranchLifecycle.objects.create(branch=br,state="DRAFT")
                records["branch"]=br.pk
            else:
                br=existing(Branch,b,records,"branch",business=b,is_active=True)
                if step==2:
                    unique_slug(Service,b,values.get("service_slug",""))
                    s=create(ServiceSerializer,{"name":values.get("service_name",""),"slug":values.get("service_slug",""),"description":values.get("description","")},business=b)
                    records["service"]=s.pk
                elif step==3:
                    s=existing(Service,b,records,"service",business=b,is_active=True)
                    o=create(BranchServiceSerializer,{"branch":br.pk,"service":s.pk,"token_prefix":values.get("prefix","")})
                    records["offering"]=o.pk
                elif step==4:
                    check_quota(b,"counters")
                    c=create(CounterSerializer,{"branch":br.pk,"number":values.get("counter_number",""),"label":values.get("counter_label",""),"is_open":False},business=b)
                    records["counter"]=c.pk
                elif step==5:
                    c=existing(Counter,b,records,"counter",business=b,branch=br,is_active=True)
                    o=existing(BranchService,b,records,"offering",branch=br,service__business=b,is_active=True,service__is_active=True)
                    mapping=CounterService.objects.filter(counter=c,branch_service=o).first()
                    if mapping is None:create(CounterServiceSerializer,{"counter":c.pk,"branch_service":o.pk})
                    elif not mapping.is_active:
                        mapping.is_active=True;mapping.save(update_fields=["is_active"])
                    if not readiness(br)["ready"]:raise Conflict("Resolve branch readiness before launch.")
                    lc=BranchLifecycle.objects.get(branch=br)
                    if lc.state not in ("DRAFT","READY"):raise Conflict("Branch lifecycle changed. Review in branch settings.")
                    # Setup completion marks ready, not live; owner must explicitly launch.
                    lc.state="READY";lc.revision+=1;lc.save(update_fields=["state","revision"])
        except (DjangoValidationError,IntegrityError) as exc:
            raise ValidationError(getattr(exc,"messages",None) or "Conflicting setup record.") from exc
        row,_=OnboardingDraft.objects.update_or_create(business=b,defaults={"step":step+1,"values":values,"records":records,"revision":d["revision"]+1})
        audit(request,b,"onboarding_advance",{"step":step,"records":records})
        return Response(draft_payload(row))

class DraftBranchCreateView(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"branches",owner=True)
        if not isinstance(request.data,dict) or set(request.data)-{"name","slug","address"}:
            raise ValidationError("Expected name, slug and address.")
        unique_slug(Branch,b,request.data.get("slug",""))
        check_quota(b,"branches")
        try:
            br=create(BranchSerializer,request.data,business=b)
            BranchLifecycle.objects.create(branch=br,state="DRAFT")
        except (DjangoValidationError,IntegrityError) as exc:
            raise ValidationError(getattr(exc,"messages",None) or "Conflicting branch.") from exc
        audit(request,b,"branch_draft_created",{"branch_id":br.pk})
        return Response(BranchSerializer(br).data,status=201)
