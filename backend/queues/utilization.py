"""Observed counter utilization from complete shift transition audit coverage."""
from collections import defaultdict
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
from businesses.models import StaffShift,OperationalAudit
from django.utils import timezone

def merged(intervals):
    result=[]
    for start,end in sorted(intervals):
        if start>=end: continue
        if result and start<=result[-1][1]:
            result[-1]=(result[-1][0],max(end,result[-1][1]))
        else: result.append((start,end))
    return result

def duration(intervals):
    return sum((b-a).total_seconds() for a,b in intervals)

def observed(request,access,branch,qs,start,end):
    if any(request.query_params.get(k) for k in ("service","staff","status","hour")):
        return None,"Utilization is defined for whole counters; remove service, staff, status or hour filters.",{}
    tz=ZoneInfo("Asia/Dhaka")
    lower=datetime.combine(start,time.min,tzinfo=tz)
    upper=min(datetime.combine(end+timedelta(days=1),time.min,tzinfo=tz),timezone.now())
    shifts=StaffShift.objects.filter(counter__business_id=access.business_id,counter__branch__business_id=access.business_id,
        checked_in_at__lt=upper,checked_out_at__gt=lower,state="ENDED")
    if access.branch_ids is not None: shifts=shifts.filter(counter__branch_id__in=access.branch_ids)
    if branch is not None: shifts=shifts.filter(counter__branch_id=branch)
    if request.query_params.get("counter"): shifts=shifts.filter(counter_id=request.query_params["counter"])
    shift_rows=list(shifts.select_related("counter").order_by("pk")[:2001])
    if len(shift_rows)>2000:return None,"Narrow date range to calculate shift coverage.",{}
    windows=defaultdict(list); covered=0
    for shift in shift_rows:
        audit=list(OperationalAudit.objects.filter(branch_id=shift.counter.branch_id,
            operation__in=["SHIFT_CHECK_IN","SHIFT_BREAK","SHIFT_RESUME","SHIFT_CHECK_OUT"],after__id=shift.pk).order_by("created_at","pk"))
        if not audit or audit[0].operation!="SHIFT_CHECK_IN" or audit[-1].operation!="SHIFT_CHECK_OUT": continue
        active=shift.checked_in_at; intervals=[]; valid=True
        for row in audit[1:]:
            op=row.operation
            when=shift.checked_out_at if op=="SHIFT_CHECK_OUT" else row.created_at
            if not shift.checked_in_at<=when<=shift.checked_out_at: valid=False;break
            if op=="SHIFT_RESUME":
                if active is not None:valid=False;break
                active=when
            elif op in ("SHIFT_BREAK","SHIFT_CHECK_OUT"):
                if active is None and op=="SHIFT_BREAK":valid=False;break
                if active is not None: intervals.append((max(lower,active),min(upper,when)))
                active=None
        if not valid:continue
        covered+=1
        windows[shift.counter_id].extend(intervals)
    windows={k:merged(v) for k,v in windows.items()}
    busy=defaultdict(list)
    for cid,a,b in qs.filter(counter_id__in=windows.keys(),started_at__isnull=False,completed_at__isnull=False,
                             status="COMPLETED").values_list("counter_id","started_at","completed_at").iterator(chunk_size=500):
        for start_at,end_at in windows[cid]:
            if max(a,start_at)<min(b,end_at):busy[cid].append((max(a,start_at),min(b,end_at)))
    total=sum(duration(v) for v in windows.values())
    serving=sum(duration(merged(v)) for v in busy.values())
    meta={"covered_completed_shifts":covered,"eligible_completed_shifts":len(shift_rows),
          "observed_staffed_minutes":round(total/60,1),"completed_service_minutes":round(serving/60,1)}
    if not total:return None,"No completed shift with full working/break audit coverage.",meta
    return round(100*serving/total,1),"Observed completed service time within audited completed working shifts only; excludes uncovered shifts and breaks.",meta
