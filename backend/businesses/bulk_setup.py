"""Bounded CSV import, branch clone and atomic bulk mapping updates.
Review performs the same writes in a rolled-back savepoint; apply revalidates.
No passwords are accepted in CSV and no existing staff roles are silently replaced.
"""
import csv
import io
import re
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from .configuration_serializers import StrictSerializer
from .configuration_views import ConfigurationView
from .setup_views import lock, audit, parse
from .models import (Branch, BranchLifecycle, BranchConfiguration, Service, BranchService, Counter, CounterService,
                     BranchServiceProfile, OfferingPolicy, CounterProfile, OperationalResource, StaffShift)
from .views import check_quota, Conflict
from .serializers import BranchSerializer, ServiceSerializer, BranchServiceSerializer, CounterSerializer, CounterServiceSerializer
from .queue_protection import serviceable_waiting_offerings, ensure_waiting_customers_protected
from accounts.models import Membership
from accounts.permissions import require_branch
from rest_framework.exceptions import PermissionDenied
from accounts.services import update_team_member
from queues.models import Ticket

COLUMNS = {"Branches":("name","slug","address"),"Services":("name","slug","description"),
           "BranchServices":("branch_slug","service_slug","token_prefix"),"Counters":("branch_slug","number","label"),
           "CounterServices":("branch_slug","counter_number","service_slug"),"Staff":("email","branch_slug","role")}

class ImportInput(StrictSerializer):
    sheets = serializers.DictField(child=serializers.CharField(max_length=256000,trim_whitespace=False))
    apply = serializers.BooleanField(default=False)

class CloneInput(StrictSerializer):
    name = serializers.CharField(max_length=100)
    slug = serializers.SlugField(max_length=80)
    address = serializers.CharField(max_length=200,allow_blank=True,required=False,default="")
    copy_offerings = serializers.BooleanField(default=True)
    copy_counters = serializers.BooleanField(default=True)
    copy_policies = serializers.BooleanField(default=True)
    apply = serializers.BooleanField(default=False)

class MappingItem(StrictSerializer):
    counter_id = serializers.IntegerField(min_value=1)
    offering_id = serializers.IntegerField(min_value=1)
    is_active = serializers.BooleanField()

class MappingBatch(StrictSerializer):
    changes = MappingItem(many=True,allow_empty=False,max_length=100)
    apply = serializers.BooleanField(default=False)
    expected = serializers.DictField(child=serializers.BooleanField(allow_null=True),required=False)

class CounterItem(StrictSerializer):
    counter_id = serializers.IntegerField(min_value=1)
    is_open = serializers.BooleanField()

class CounterBatch(StrictSerializer):
    changes = CounterItem(many=True,allow_empty=False,max_length=100)
    apply = serializers.BooleanField(default=False)
    expected = serializers.DictField(child=serializers.BooleanField(),required=False)

def invalid(message):
    raise ValidationError(message)

def create(cls,data,**kwargs):
    s=cls(data=data)
    s.is_valid(raise_exception=True)
    return s.save(**kwargs)

def read_csv(sheets):
    if not sheets or set(sheets)-set(COLUMNS):
        invalid("Choose supported CSV entities.")
    if sum(len(s.encode("utf-8")) for s in sheets.values())>256000:
        invalid("Combined CSV size exceeds 256 KB.")
    result={}
    total=0
    for kind,columns in COLUMNS.items():
        if kind not in sheets:continue
        try:
            reader=csv.reader(io.StringIO(sheets[kind].lstrip("\ufeff")),strict=True)
            header=next(reader,[])
            header=[x.strip().lower() for x in header]
            if len(header)!=len(columns) or set(header)!=set(columns):
                invalid({"entity":kind,"detail":"Invalid columns; use "+", ".join(columns)})
            rows=[]
            for cells in reader:
                if not any(x.strip() for x in cells):continue
                total+=1
                if total>500:invalid("At most 500 combined rows.")
                if len(cells)!=len(header):invalid({"entity":kind,"row":reader.line_num,"detail":"Invalid field count."})
                rows.append((reader.line_num,dict(zip(header,[x.strip() for x in cells]))))
            result[kind]=rows
        except csv.Error as exc:
            invalid({"entity":kind,"detail":"Invalid CSV syntax."})
    if not total:invalid("No records provided.")
    return result

def branch(b,slug):
    row=Branch.objects.filter(business=b,slug=slug,is_active=True).first()
    if row is None:invalid("Unknown or inactive branch.")
    return row

def service(b,slug):
    row=Service.objects.filter(business=b,slug=slug,is_active=True).first()
    if row is None:invalid("Unknown or inactive service.")
    return row

def offering(b,br,slug):
    row=BranchService.objects.filter(branch=br,service=service(b,slug),is_active=True).first()
    if row is None:invalid("Unknown or inactive branch offering.")
    return row

def counter(b,br,num):
    if not re.fullmatch(r"[0-9]{1,9}",str(num)):invalid("Invalid counter number.")
    row=Counter.objects.filter(business=b,branch=br,number=int(num),is_active=True).first()
    if row is None:invalid("Unknown or inactive counter.")
    return row

def unique_slug(model,b,slug):
    if not isinstance(slug,str) or not re.fullmatch(r"[a-z0-9-]{1,80}",slug):invalid("Invalid slug.")
    if model.objects.filter(business=b,slug__iexact=slug).exists():invalid("Slug already exists.")

def import_row(request,b,kind,row):
    if kind=="Branches":
        unique_slug(Branch,b,row["slug"]);check_quota(b,"branches")
        obj=create(BranchSerializer,row,business=b)
        BranchLifecycle.objects.create(branch=obj,state="DRAFT")
    elif kind=="Services":
        unique_slug(Service,b,row["slug"])
        obj=create(ServiceSerializer,row,business=b)
    elif kind=="BranchServices":
        br=branch(b,row["branch_slug"]);s=service(b,row["service_slug"])
        obj=create(BranchServiceSerializer,{"branch":br.pk,"service":s.pk,"token_prefix":row["token_prefix"]})
    elif kind=="Counters":
        br=branch(b,row["branch_slug"]);check_quota(b,"counters")
        obj=create(CounterSerializer,{"branch":br.pk,"number":row["number"],"label":row["label"],"is_open":False},business=b)
    elif kind=="CounterServices":
        br=branch(b,row["branch_slug"]);c=counter(b,br,row["counter_number"]);o=offering(b,br,row["service_slug"])
        obj=create(CounterServiceSerializer,{"counter":c.pk,"branch_service":o.pk})
    else:
        br=branch(b,row["branch_slug"])
        obj=Membership.objects.filter(business=b,user__email__iexact=row["email"],is_active=True,user__is_active=True).first()
        if obj is None or obj.role=="OWNER" or obj.all_branches or obj.role_config is None or obj.role_config.code!=row["role"] or row["role"] not in ("MANAGER","STAFF"):
            invalid("Staff CSV only adds a branch to an existing active scoped member with the same system role. Create accounts in Team first.")
        ids=set(obj.allowed_branches.filter(business=b).values_list("pk",flat=True))
        if br.pk in ids:invalid("Member already assigned to this branch.")
        obj=update_team_member(owner=request.user,business_id=b.pk,member_id=obj.pk,all_branches=False,branch_ids=sorted(ids|{br.pk}))
    return obj

def result(request,b,operation,apply,rows):
    if apply:
        audit(request,b,operation,{"rows":rows})
    else:
        transaction.set_rollback(True)
    return Response({"applied":apply,"rows":rows,"count":len(rows)})

class ImportView(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"branches",owner=True)
        from .entitlements import require_feature
        require_feature(b,"bulk_import")
        d=parse(ImportInput,request)
        return execute_import(request,b,read_csv(d["sheets"]),d["apply"])

def execute_import(request,b,sheets,apply):
        rows=[]
        for kind,items in sheets.items():
            for number,row in items:
                try:
                    with transaction.atomic():
                        obj=import_row(request,b,kind,row)
                except (ValidationError,DjangoValidationError,IntegrityError,Conflict) as exc:
                    detail=getattr(exc,"detail",None) or getattr(exc,"messages",None) or "Conflicting record."
                    raise ValidationError({"entity":kind,"row":number,"detail":detail}) from exc
                rows.append({"entity":kind,"row":number,"status":"applied" if apply else "eligible",
                             **({"id":obj.pk} if apply else {})})
        return result(request,b,"csv_import",apply,rows)

class CloneView(ConfigurationView):
    @transaction.atomic
    def post(self,request,branch_id):
        b,a=lock(request,"branches",branch_id=branch_id,owner=True)
        from .entitlements import require_feature
        require_feature(b,"branch_clone")
        d=parse(CloneInput,request)
        source=Branch.objects.get(pk=branch_id,business=b)
        unique_slug(Branch,b,d["slug"]);check_quota(b,"branches")
        target=create(BranchSerializer,{"name":d["name"],"slug":d["slug"],"address":d["address"]},business=b)
        BranchLifecycle.objects.create(branch=target,state="DRAFT")
        if d["copy_policies"]:
            config=BranchConfiguration.objects.filter(branch=source).first()
            if config:BranchConfiguration.objects.create(branch=target,overrides=config.overrides)
            lifecycle=BranchLifecycle.objects.filter(branch=source).first()
            if lifecycle:BranchLifecycle.objects.filter(branch=target).update(holidays=lifecycle.holidays)
        copies={}
        if d["copy_offerings"]:
            for o in BranchService.objects.filter(branch=source,service__business=b).order_by("pk"):
                new=BranchService.objects.create(branch=target,service=o.service,token_prefix=o.token_prefix,is_active=o.is_active)
                copies[o.pk]=new
                if d["copy_policies"]:
                    profile=BranchServiceProfile.objects.filter(branch_service=o).first()
                    if profile:BranchServiceProfile.objects.create(branch_service=new,price=profile.price,duration_minutes=profile.duration_minutes)
                    policy=OfferingPolicy.objects.filter(offering=o).first()
                    if policy:OfferingPolicy.objects.create(offering=new,overrides=policy.overrides)
        counter_count=0
        if d["copy_counters"]:
            for c in Counter.objects.filter(branch=source,business=b).order_by("pk"):
                if c.is_active:check_quota(b,"counters")
                new=Counter.objects.create(business=b,branch=target,number=c.number,label=c.label,is_active=c.is_active,is_open=False)
                counter_count+=1
                for m in CounterService.objects.filter(counter=c,branch_service_id__in=copies):
                    CounterService.objects.create(counter=new,branch_service=copies[m.branch_service_id],is_active=m.is_active)
        rows=[{"branch_slug":target.slug,"state":"DRAFT","offerings":len(copies),"counters":counter_count,
               **({"id":target.pk} if d["apply"] else {})}]
        return result(request,b,"branch_clone",d["apply"],rows)

class BulkMappingView(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"services")
        d=parse(MappingBatch,request);rows=[];seen=set();expected={};paused_offerings=set()
        before=serviceable_waiting_offerings(b.pk)
        for item in d["changes"]:
            key=(item["counter_id"],item["offering_id"])
            if key in seen:invalid("Duplicate mapping in batch.")
            seen.add(key)
            c=Counter.objects.filter(pk=key[0],business=b).first()
            o=BranchService.objects.filter(pk=key[1],branch__business=b,service__business=b).first()
            if not c or not o or c.branch_id!=o.branch_id:invalid("Invalid counter or offering.")
            require_branch(a,c.branch_id)
            active=item["is_active"]
            if active and not(c.is_active and not c.archived_at and c.branch.is_active and o.is_active and o.service.is_active):
                invalid("Only active counter/service relationships can be assigned.")
            mapping=CounterService.objects.filter(counter=c,branch_service=o).first()
            state=mapping.is_active if mapping else None
            review_key=f"{c.pk}:{o.pk}"
            expected[review_key]=state
            if d["apply"] and d.get("expected") is not None and (review_key not in d["expected"] or d["expected"][review_key]!=state):
                from queues.services import fail
                fail("STALE_BULK_REVIEW","Counter mapping changed. Review again.")
            if mapping is None and not active:invalid("Cannot pause a missing mapping.")
            if mapping is None:CounterService.objects.create(counter=c,branch_service=o,is_active=True)
            elif mapping.is_active!=active:
                if not active:paused_offerings.add(o.pk)
                mapping.is_active=active;mapping.save(update_fields=["is_active"])
            rows.append({"counter_id":c.pk,"offering_id":o.pk,"is_active":active})
        for offering_id in paused_offerings:
            if (not CounterService.objects.filter(branch_service_id=offering_id,is_active=True).exists()
                and Ticket.objects.filter(branch_service_id=offering_id,status__in=Ticket.ACTIVE_STATUSES).exists()):
                from queues.services import fail
                fail("ACTIVE_TICKETS","Cannot pause the final mapping while tickets are active.")
        ensure_waiting_customers_protected(b.pk,before)
        response=result(request,b,"bulk_mapping",d["apply"],rows)
        response.data["expected"]=expected
        return response

class BulkCounterView(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,a=lock(request,"counters")
        if a.role_code=="STAFF":
            raise PermissionDenied("Staff cannot bulk configure counters.")
        d=parse(CounterBatch,request);rows=[];seen=set()
        expected={}
        for item in d["changes"]:
            pk=item["counter_id"]
            if pk in seen:invalid("Duplicate counter in batch.")
            seen.add(pk)
            c=Counter.objects.filter(pk=pk,business=b).first()
            if not c:invalid("Unknown counter.")
            require_branch(a,c.branch_id)
            expected[str(pk)]=c.is_open
            if d["apply"] and d.get("expected") is not None and d["expected"].get(str(pk))!=c.is_open:
                from queues.services import fail
                fail("STALE_BULK_REVIEW","Counter state changed. Review again.")
            if item["is_open"] and not(c.is_active and c.branch.is_active):invalid("Counter and branch must be active.")
            if not item["is_open"] and Ticket.objects.filter(counter=c,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists():
                raise Conflict("Busy counter cannot be closed.")
            old=c.is_open
            c.is_open=item["is_open"];c.save(update_fields=["is_open"])
            rows.append({"id":pk,"counter_id":pk,"before":old,"is_open":c.is_open,"changed":old!=c.is_open})
        response=result(request,b,"bulk_counter",d["apply"],rows)
        response.data["expected"]=expected
        return response
