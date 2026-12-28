"""Provider-independent final configuration operations.

All writes share the existing business lock and subscription checks.
Review paths roll back; apply paths revalidate the whole request.
"""
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from accounts.permissions import resolve_access, require_owner, require_permission, require_branch, require_business_wide_scope
from queues.models import Ticket
from queues.services import fail as queue_fail
from .models import (Branch, BranchLifecycle, BranchConfiguration, BranchService, BranchServiceProfile,
    Service, Counter, CounterService, CounterProfile, OperationalResource, StaffShift,
    StaffQualification, BranchTemplate, OfferingPolicy, OfferingResourceRequirement)
from .configuration_views import ConfigurationView
from .configuration_serializers import StrictSerializer
from .setup_views import parse, lock, audit
from .bulk_setup import create, unique_slug, result
from .serializers import BranchSerializer, ServiceSerializer
from .views import check_quota
from .commitment_guards import assert_deactivation_allowed
from .entitlements import require_feature
from .operational_views import lock as operation_lock, access_branch, version, record, reserved, resource_data
from .queue_protection import serviceable_waiting_offerings, ensure_waiting_customers_protected

PRESETS = {
    "salon": ("Salon", [("Haircut", "haircut", "H"), ("Hair wash", "hair-wash", "W"), ("Styling", "styling", "S")]),
    "clinic": ("Clinic", [("Consultation", "consultation", "C"), ("Diagnostics", "diagnostics", "D"), ("Reception", "reception", "R")]),
    "desk": ("Service desk", [("General enquiry", "general-enquiry", "G"), ("Registration", "registration", "R"), ("Support", "support", "S")]),
}


class SaveTemplateInput(StrictSerializer):
    name = serializers.CharField(max_length=100)
    branch_id = serializers.IntegerField(min_value=1)


class ApplyTemplateInput(StrictSerializer):
    template_id = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=100)
    slug = serializers.SlugField(max_length=80)
    address = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    apply = serializers.BooleanField(default=False)


def capture_template(branch):
    # No operator/customer data, shifts, addresses, coordinates, QR identity or history.
    offerings = []
    for o in BranchService.objects.filter(branch=branch, is_active=True, service__is_active=True,
                                          service__business=branch.business).order_by("pk"):
        profile = BranchServiceProfile.objects.filter(branch_service=o).first()
        offerings.append({"service_id": o.service_id, "token_prefix": o.token_prefix,
            "price": str(profile.price) if profile and profile.price is not None else None,
            "duration_minutes": profile.duration_minutes if profile else None,
            "policy": OfferingPolicy.objects.filter(offering=o).values_list("overrides", flat=True).first() or {},
            "resource_ids": list(OfferingResourceRequirement.objects.filter(offering=o).values_list("resource_id", flat=True))})
    ids = {row["service_id"] for row in offerings}
    counters = []
    for c in Counter.objects.filter(branch=branch, business=branch.business, is_active=True).order_by("number"):
        profile = CounterProfile.objects.filter(counter=c).first()
        # Dedicated counters cannot safely inherit customer group assignments.
        if profile and profile.dedicated:
            continue
        mapped = list(CounterService.objects.filter(counter=c, is_active=True,
            branch_service__branch=branch, branch_service__service_id__in=ids,
            branch_service__is_active=True).values_list("branch_service__service_id", flat=True))
        counters.append({"number": c.number, "label": c.label, "service_ids": mapped,
            "profile": {"kind": profile.kind, "queue_mode": profile.queue_mode,
                "resource_ids": list(profile.resources.values_list("pk", flat=True))} if profile else None})
    resources = list(OperationalResource.objects.filter(branch=branch, is_active=True).order_by("pk").values("id","name","kind","exclusive"))
    if not offerings or not counters or not ids <= {v for c in counters for v in c["service_ids"]}:
        raise ValidationError("Template source requires an active service and regular counter mapping for every included offering.")
    if len(offerings)>100 or len(counters)>50 or len(resources)>100:
        raise ValidationError("Template exceeds supported configuration size.")
    resource_ids = {r["id"] for r in resources}
    if any(not set(o["resource_ids"]) <= resource_ids for o in offerings) or any(
        c["profile"] and not set(c["profile"]["resource_ids"]) <= resource_ids for c in counters):
        raise ValidationError("Resolve inactive or invalid resource requirements before saving a template.")
    overrides = BranchConfiguration.objects.filter(branch=branch).values_list("overrides", flat=True).first() or {}
    return {"offerings": offerings, "counters": counters, "resources": resources, "overrides": overrides}


class BranchTemplates(ConfigurationView):
    def get(self, request):
        a = resolve_access(request)
        require_owner(a)
        require_permission(a, "branches", "view")
        presets = [{"id": k, "name": title, "kind": "preset", "services": [r[0] for r in rows],
            "counters": 1} for k, (title, rows) in PRESETS.items()]
        saved = [{"id": str(t.pk), "name": t.name, "kind": "saved",
            "services": len(t.snapshot["offerings"]), "counters": len(t.snapshot["counters"])}
            for t in BranchTemplate.objects.filter(business_id=a.business_id,is_active=True).order_by("name")[:100]]
        return Response({"templates": presets + saved})

    @transaction.atomic
    def post(self, request):
        b, a = lock(request, "branches", owner=True)
        require_feature(b, "branch_clone")
        d = parse(SaveTemplateInput, request)
        source = get_object_or_404(Branch, pk=d["branch_id"], business=b, is_active=True)
        if BranchTemplate.objects.filter(business=b, name__iexact=d["name"]).exists():
            raise ValidationError("A template with this name already exists.")
        if BranchTemplate.objects.filter(business=b,is_active=True).count() >= 100:
            raise ValidationError("At most 100 active saved templates.")
        template = BranchTemplate.objects.create(business=b, name=d["name"], snapshot=capture_template(source))
        audit(request,b,"branch_template_saved",{"template_id":template.pk,"source_branch_id":source.pk})
        return Response({"id":str(template.pk),"name":template.name},status=201)


class ApplyBranchTemplate(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"branches",owner=True)
        d=parse(ApplyTemplateInput,request)
        require_feature(b,"branch_clone")
        unique_slug(Branch,b,d["slug"])
        check_quota(b,"branches")
        target=create(BranchSerializer,{"name":d["name"],"slug":d["slug"],"address":d["address"]},business=b)
        BranchLifecycle.objects.create(branch=target,state="DRAFT")
        if d["template_id"] in PRESETS:
            offerings = []
            for title,slug,prefix in PRESETS[d["template_id"]][1]:
                service=Service.objects.filter(business=b,slug__iexact=slug).first()
                if service and (not service.is_active or service.name.casefold()!=title.casefold()):
                    raise ValidationError("A preset service slug conflicts with the existing catalog; use a saved template instead.")
                if not service:
                    service=create(ServiceSerializer,{"name":title,"slug":slug},business=b)
                offerings.append({"service_id":service.pk,"token_prefix":prefix,"price":None,
                    "duration_minutes":None,"policy":{},"resource_ids":[]})
            snap={"offerings":offerings,"counters":[{"number":1,"label":"Counter 1",
                "service_ids":[r["service_id"] for r in offerings],"profile":None}],"resources":[],"overrides":{}}
        else:
            try:
                template_id=int(d["template_id"])
            except (ValueError,TypeError):
                raise ValidationError("Invalid template.")
            t=get_object_or_404(BranchTemplate,pk=template_id,business=b,is_active=True)
            snap=t.snapshot
        if any(snap.get("resources",[])) or any(c["profile"] for c in snap["counters"]):
            require_feature(b,"resources")
        if snap["overrides"]:
            BranchConfiguration.objects.create(branch=target,overrides=snap["overrides"])
        resources={}
        for r in snap["resources"]:
            row=OperationalResource.objects.create(branch=target,name=r["name"],kind=r["kind"],exclusive=r["exclusive"])
            resources[r["id"]]=row.pk
        offerings={}
        for row in snap["offerings"]:
            service=get_object_or_404(Service,pk=row["service_id"],business=b,is_active=True)
            o=BranchService.objects.create(branch=target,service=service,token_prefix=row["token_prefix"])
            offerings[service.pk]=o.pk
            if row["price"] is not None or row["duration_minutes"] is not None:
                BranchServiceProfile.objects.create(branch_service=o,price=row["price"],duration_minutes=row["duration_minutes"])
            if row["policy"]:
                OfferingPolicy.objects.create(offering=o,overrides=row["policy"])
            for resource_id in row["resource_ids"]:
                OfferingResourceRequirement.objects.create(offering=o,resource_id=resources[resource_id])
        for row in snap["counters"]:
            check_quota(b,"counters")
            c=Counter.objects.create(branch=target,business=b,number=row["number"],label=row["label"],is_open=False)
            for sid in row["service_ids"]:
                CounterService.objects.create(counter=c,branch_service_id=offerings[sid])
            if row["profile"]:
                profile=CounterProfile.objects.create(counter=c,kind=row["profile"]["kind"],queue_mode=row["profile"]["queue_mode"],dedicated=False)
                profile.resources.set([resources[r] for r in row["profile"]["resource_ids"]])
        rows=[{"branch_slug":target.slug,"state":"DRAFT","offerings":len(offerings),"counters":len(snap["counters"]),
            "resources":len(resources),**({"id":target.pk} if d["apply"] else {})}]
        return result(request,b,"branch_template_apply",d["apply"],rows)


class ActivationInput(StrictSerializer):
    kind=serializers.ChoiceField(choices=("services","offerings","counters","branches"))
    ids=serializers.ListField(child=serializers.IntegerField(min_value=1),allow_empty=False,max_length=100)
    is_active=serializers.BooleanField()
    apply=serializers.BooleanField(default=False)
    expected=serializers.DictField(child=serializers.BooleanField(),required=False)

    def validate_ids(self, ids):
        if len(set(ids))!=len(ids):
            raise ValidationError("Duplicate records.")
        return ids


class BulkActivation(ConfigurationView):
    @transaction.atomic
    def post(self, request):
        d=parse(ActivationInput,request)
        page={"counters":"counters","branches":"branches"}.get(d["kind"],"services")
        b,a=lock(request,page)
        if a.role_code=="STAFF":
            raise PermissionDenied("Staff cannot change configuration.")
        kind=d["kind"]
        if kind=="services":
            require_business_wide_scope(a)
            qs=Service.objects.filter(business=b)
        elif kind=="offerings":
            qs=BranchService.objects.filter(branch__business=b,service__business=b)
        elif kind=="branches":
            qs=Branch.objects.filter(business=b)
        else:
            qs=Counter.objects.filter(business=b,branch__business=b)
        items=list(qs.filter(pk__in=d["ids"]).order_by("pk"))
        if len(items)!=len(d["ids"]):
            raise ValidationError("Selection contains unknown or inaccessible records.")
        if kind!="services":
            for row in items: require_branch(a,row.pk if kind=="branches" else row.branch_id)
        expected={str(row.pk):row.is_active for row in items}
        if d["apply"] and d.get("expected")!=expected:
            queue_fail("STALE_BULK_REVIEW","Record activation state changed. Review again.")
        before=serviceable_waiting_offerings(b.pk)
        rows=[]
        # Reject changes that would invalidate current or future commitments.
        for row in items:
            if row.is_active==d["is_active"]:
                rows.append({"id":row.pk,"before":row.is_active,"is_active":row.is_active,"changed":False})
                continue
            if d["is_active"]:
                if kind=="counters":
                    if row.archived_at: queue_fail("COUNTER_ARCHIVED","Restore archived counters before activation.")
                    if not row.branch.is_active: raise ValidationError("Counter branch must be active.")
                    check_quota(b,"counters")
                elif kind=="branches":
                    if BranchLifecycle.objects.filter(branch=row,state="ARCHIVED").exists():
                        queue_fail("BRANCH_ARCHIVED","Archived branches cannot be reactivated.")
                    check_quota(b,"branches")
                elif kind=="offerings" and not (row.branch.is_active and row.service.is_active):
                    raise ValidationError("Offering requires active branch and service.")
            else:
                assert_deactivation_allowed(row)
                if kind=="counters":
                    row.is_open=False
                elif kind=="branches":
                    Counter.objects.filter(branch=row,is_open=True).update(is_open=False)
            old=row.is_active
            row.is_active=d["is_active"]
            row.save(update_fields=["is_active","is_open"] if kind=="counters" else ["is_active"])
            rows.append({"id":row.pk,"before":old,"is_active":row.is_active,"changed":True})
        ensure_waiting_customers_protected(b.pk,before)
        response=result(request,b,"bulk_activation",d["apply"],rows)
        response.data["expected"]=expected
        return response


class OfferingResourcesInput(StrictSerializer):
    revision=serializers.IntegerField(min_value=0)
    resource_ids=serializers.ListField(child=serializers.IntegerField(min_value=1),max_length=100)

    def validate_resource_ids(self, ids):
        if len(set(ids))!=len(ids): raise ValidationError("Duplicate resources.")
        return ids


class OfferingResources(ConfigurationView):
    def get(self,request,branch_id,pk):
        a,branch=access_branch(request,branch_id,"services")
        o=get_object_or_404(BranchService,pk=pk,branch=branch,service__business_id=a.business_id)
        return Response({"revision":version(branch),"offering_id":o.pk,
            "resource_ids":list(OfferingResourceRequirement.objects.filter(offering=o).values_list("resource_id",flat=True)),
            "resources":[resource_data(r) for r in OperationalResource.objects.filter(branch=branch).order_by("name")[:200]]})

    @transaction.atomic
    def patch(self,request,branch_id,pk):
        d=parse(OfferingResourcesInput,request)
        branch,rev=operation_lock(request,branch_id,d["revision"],"services")
        o=get_object_or_404(BranchService,pk=pk,branch=branch,service__business_id=branch.business_id)
        ids=set(d["resource_ids"])
        if OperationalResource.objects.filter(branch=branch,is_active=True,pk__in=ids).count()!=len(ids):
            raise ValidationError("Select active resources in the same branch.")
        old=set(OfferingResourceRequirement.objects.filter(offering=o).values_list("resource_id",flat=True))
        added=ids-old
        if added:
            from queues.models import JourneyStage
            if Ticket.objects.filter(branch_service=o,status__in=Ticket.ACTIVE_STATUSES).exists() or JourneyStage.objects.filter(
                    offering=o,journey__state__in=["ACTIVE","BLOCKED"],ticket__isnull=True,skipped=False).exists():
                queue_fail("ACTIVE_SERVICE_COMMITMENT","Finish or transfer active service commitments before adding requirements.")
            from queues.appointments import reservations
            if any(not added <= set(stage.resources.values_list("pk",flat=True))
                for stage in reservations().filter(offering=o).prefetch_related("resources")):
                queue_fail("SERVICE_RESERVED","A reserved appointment lacks the required resources.")
            shifts=reserved(StaffShift.objects.filter(counter__branch=branch,
                counter__counter_services__branch_service=o,counter__counter_services__is_active=True,
                membership__staffqualification__offering=o,membership__staffqualification__is_active=True)).distinct()
            if any(not added <= set(shift.resources.values_list("pk",flat=True)) for shift in shifts):
                queue_fail("SHIFT_RESERVED","Reschedule affected shifts with the required resources first.")
        OfferingResourceRequirement.objects.filter(offering=o).exclude(resource_id__in=ids).delete()
        for rid in sorted(ids-old):
            OfferingResourceRequirement.objects.create(offering=o,resource_id=rid)
        return record(request,rev,"OFFERING_RESOURCES",{"offering_id":o.pk,"resource_ids":sorted(old)},
            {"offering_id":o.pk,"resource_ids":sorted(ids)})

class BulkDeleteInput(StrictSerializer):
    ids=serializers.ListField(child=serializers.IntegerField(min_value=1),allow_empty=False,max_length=100)
    apply=serializers.BooleanField(default=False)
    expected=serializers.DictField(child=serializers.CharField(max_length=100),required=False)
    def validate_ids(self, ids):
        if len(set(ids))!=len(ids):
            raise ValidationError("Duplicate records.")
        return ids


class BulkServiceDelete(ConfigurationView):
    """Delete only unused, business-wide master services; rollback full batch on conflict."""
    @transaction.atomic
    def post(self,request):
        d=parse(BulkDeleteInput,request)
        b,a=lock(request,"services",action="delete")
        require_business_wide_scope(a)
        if a.role_code=="STAFF":
            raise PermissionDenied("Staff cannot delete catalog records.")
        items=list(Service.objects.filter(business=b,pk__in=d["ids"]).order_by("pk"))
        if len(items)!=len(d["ids"]):
            raise ValidationError("Selection contains unknown or inaccessible records.")
        expected={str(row.pk):row.slug for row in items}
        if d["apply"] and d.get("expected")!=expected:
            queue_fail("STALE_BULK_REVIEW","Catalog changed. Review again.")
        from .views import delete_safely
        rows=[]
        for row in items:
            rows.append({"id":row.pk,"name":row.name,"changed":True})
            delete_safely(row)
        response=result(request,b,"bulk_service_delete",d["apply"],rows)
        response.data["expected"]=expected
        return response


class ArchiveInput(StrictSerializer):
    ids=serializers.ListField(child=serializers.IntegerField(min_value=1),min_length=1,max_length=100)
    archived=serializers.BooleanField()
    apply=serializers.BooleanField(default=False)
    expected=serializers.DictField(child=serializers.CharField(allow_null=True),required=False)

class CounterArchive(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        d=parse(ArchiveInput,request)
        b,a=lock(request,"counters",action="delete" if d["archived"] else "edit")
        if a.role_code=="STAFF": raise PermissionDenied("Staff cannot archive or restore counters.")
        counters=list(Counter.objects.filter(business=b,branch__business=b,pk__in=d["ids"]).order_by("pk"))
        if len(counters)!=len(d["ids"]): raise ValidationError("Unknown or duplicate counter selection.")
        for c in counters: require_branch(a,c.branch_id)
        expected={str(c.pk):c.archived_at.isoformat() if c.archived_at else None for c in counters}
        if d["apply"] and d.get("expected")!=expected:
            queue_fail("STALE_BULK_REVIEW","Archive state changed. Review again.")
        before=serviceable_waiting_offerings(b.pk)
        rows=[]
        for c in counters:
            old=bool(c.archived_at)
            if old!=d["archived"]:
                if d["archived"]:
                    assert_deactivation_allowed(c)
                    c.archived_at=timezone.now();c.is_active=False;c.is_open=False
                else:
                    c.archived_at=None
                c.save(update_fields=["archived_at","is_active","is_open"])
            rows.append({"id":c.pk,"before":old,"archived":bool(c.archived_at),"changed":old!=bool(c.archived_at)})
        ensure_waiting_customers_protected(b.pk,before)
        response=result(request,b,"counter_archive",d["apply"],rows)
        response.data["expected"]=expected
        return response
