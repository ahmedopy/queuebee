"""Historical analytics scoped by existing report permissions, no speculative predictions."""
from datetime import date,timedelta
import csv,io
from django.db.models import Avg,Count,DurationField,ExpressionWrapper,F,Q
from django.db.models.functions import ExtractHour
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from .rbac_access import PrivateQueueMixin,get_queue_scope,scoped_ticket_queryset
from .models import Ticket,JourneyReview
from .services import today_dhaka

def query(request):
    access,branch=get_queue_scope(request,page="reports")
    try:
        end=date.fromisoformat(request.query_params.get("end",str(today_dhaka())))
        start=date.fromisoformat(request.query_params.get("start",str(end-timedelta(days=6))))
    except ValueError:
        raise ValidationError("Use YYYY-MM-DD dates.")
    if start>end or (end-start).days>365 or end>today_dhaka():
        raise ValidationError("Select a historical range of at most 366 days.")
    qs=scoped_ticket_queryset(access,branch).filter(queue_date__range=(start,end))
    for name,field in (("service","service_id"),("counter","counter_id"),("staff","journey_stage__assigned_staff_id")):
        if request.query_params.get(name):
            try:
                key=int(request.query_params[name]);assert key>0
            except (ValueError,AssertionError): raise ValidationError(f"Invalid {name} filter.")
            qs=qs.filter(**{field:key})
    status=request.query_params.get("status")
    if status:
        if status not in Ticket.Status.values:
            raise ValidationError("Invalid ticket status.")
        qs=qs.filter(status=status)
    hour=request.query_params.get("hour")
    if hour not in (None,""):
        try:
            hour=int(hour)
        except ValueError:
            raise ValidationError("Invalid hour.")
        if not 0<=hour<=23:
            raise ValidationError("Invalid hour.")
        from zoneinfo import ZoneInfo
        qs=qs.annotate(report_hour=ExtractHour("created_at",tzinfo=ZoneInfo("Asia/Dhaka"))).filter(report_hour=hour)
    return qs,start,end

def count_rows(qs,*fields):
    return list(qs.values(*fields).annotate(count=Count("pk")).order_by("-count",*fields)[:500])

def seconds(value):
    return round(value.total_seconds(),1) if value is not None else None

def overview(qs,start,end):
    # Every managed visit counted once even if multiple matching service stages.
    managed=qs.filter(journey_stage__isnull=False).values("journey_stage__journey_id").distinct().count()
    # A detached historical source ticket from a transfer must not be counted as a separate visit.
    from .models import BranchTransferProposal
    transferred=BranchTransferProposal.objects.filter(state="ACCEPTED",source_ticket__isnull=False).values("source_ticket_id")
    legacy=qs.filter(journey_stage__isnull=True).exclude(pk__in=transferred).count()
    transferred_visits=BranchTransferProposal.objects.filter(state="ACCEPTED",source_ticket_id__in=qs.values("pk")).exclude(
        journey_id__in=qs.filter(journey_stage__isnull=False).values("journey_stage__journey_id")).values("journey_id").distinct().count()
    wait=qs.filter(called_at__gte=F("created_at")).aggregate(v=Avg(ExpressionWrapper(F("called_at")-F("created_at"),output_field=DurationField())))["v"]
    service=qs.filter(status="COMPLETED",completed_at__gte=F("started_at")).aggregate(v=Avg(ExpressionWrapper(F("completed_at")-F("started_at"),output_field=DurationField())))["v"]
    ratings=JourneyReview.objects.filter(stage__ticket_id__in=qs.values("pk"),stage__ticket__status="COMPLETED").aggregate(average=Avg("rating"),count=Count("pk"))
    from zoneinfo import ZoneInfo
    hours=list(qs.annotate(hour=ExtractHour("created_at",tzinfo=ZoneInfo("Asia/Dhaka"))).values("hour").annotate(count=Count("pk")).order_by("hour"))
    total=qs.count()
    peak=max(hours,key=lambda x:x["count"]) if hours else None
    no_show=qs.filter(status="NO_SHOW").count()
    observations=[]
    if peak:
        observations.append({"kind":"OBSERVED_PEAK","hour":peak["hour"],"count":peak["count"],
            "message":"Review staffing around the observed busiest hour."})
    if no_show:
        observations.append({"kind":"NO_SHOW","count":no_show,"sample_size":total,
            "message":"Review call reminders and arrival policies for the observed no-shows."})
    return {"start":str(start),"end":str(end),"timezone":"Asia/Dhaka","service_stages":total,
        "customer_visits":managed+legacy+transferred_visits,"managed_visits":managed+transferred_visits,
        "by_status":count_rows(qs,"status"),"by_day":count_rows(qs,"queue_date"),
        "by_branch":count_rows(qs,"branch_id","branch__name"),"by_service":count_rows(qs,"service_id","service__name"),
        "by_counter":count_rows(qs,"counter_id","counter__label"),
        "by_staff":count_rows(qs,"journey_stage__assigned_staff_id","journey_stage__assigned_staff__user__first_name"),
        "by_hour":hours,"average_wait_seconds":seconds(wait),"average_service_seconds":seconds(service),
        "satisfaction":{"count":ratings["count"],"average":round(ratings["average"],2) if ratings["average"] is not None else None},
        "utilization":None,"utilization_reason":"Historical working-time coverage is incomplete.",
        "peak_hour":peak,"observations":observations}

def clean_cell(value):
    # Spreadsheet formula injection protection, including tabs and line breaks.
    if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")): return "'"+value
    return value

HEADERS=("Ticket","Date","Branch","Service","Counter","Status","Created","Called","Completed")
def rows(qs):
    for t in qs.select_related("branch","service","counter").iterator(chunk_size=500):
        yield tuple(clean_cell(x) for x in (t.display_token,str(t.queue_date),t.branch.name,t.service.name,t.counter.label if t.counter else "",
            t.status,t.created_at.isoformat(),t.called_at.isoformat() if t.called_at else "",t.completed_at.isoformat() if t.completed_at else ""))

class AdvancedReport(PrivateQueueMixin,APIView):
    def get(self,request):
        access,_=get_queue_scope(request,page="reports")
        from businesses.entitlements import require_feature
        from businesses.models import Business
        require_feature(Business.objects.get(pk=access.business_id),"advanced_analytics")
        qs,start,end=query(request)
        result=overview(qs,start,end)
        from .utilization import observed
        _,branch=get_queue_scope(request,page="reports")
        result["utilization"],result["utilization_reason"],result["utilization_coverage"]=observed(request,access,branch,qs,start,end)
        return Response(result)

class ReportRecords(PrivateQueueMixin,APIView):
    def get(self,request):
        access,_=get_queue_scope(request,page="reports")
        from businesses.entitlements import require_feature
        from businesses.models import Business
        require_feature(Business.objects.get(pk=access.business_id),"advanced_analytics")
        qs,_,_=query(request)
        try: page=int(request.query_params.get("page","1")); assert 1<=page<=10000
        except (AssertionError,ValueError): raise ValidationError("Invalid page.")
        return Response({"columns":HEADERS,"count":qs.count(),"page":page,"results":list(rows(qs.order_by("pk")[(page-1)*50:page*50]))})

class ReportExport(PrivateQueueMixin,APIView):
    def get(self,request):
        access,_=get_queue_scope(request,page="reports")
        from businesses.entitlements import require_feature
        from businesses.models import Business
        require_feature(Business.objects.get(pk=access.business_id),"export")
        qs,_,_=query(request)
        if qs.count()>10000: raise ValidationError("Export at most 10,000 records; narrow the filters.")
        fmt=request.query_params.get("file","csv")
        if fmt=="csv":
            out=io.StringIO();w=csv.writer(out);w.writerow(HEADERS);w.writerows(rows(qs.order_by("pk")))
            response=HttpResponse("\ufeff"+out.getvalue(),content_type="text/csv; charset=utf-8")
        elif fmt=="xlsx":
            from businesses.excel import workbook_bytes
            response=HttpResponse(workbook_bytes({"Tickets":[HEADERS,*rows(qs.order_by("pk"))]}),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else: raise ValidationError("Use csv or xlsx.")
        response["Content-Disposition"]=f'attachment; filename="queuebee-report.{fmt}"'
        return response
