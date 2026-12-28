"""Closing review identifies commitments; never silently cancels or transfers them."""
from zoneinfo import ZoneInfo
from django.utils import timezone
from businesses.models import BranchLifecycle
from .journey_domain import policy_for
from .models import CustomerJourney, Appointment

def closing_review(branch,qs):
    _,policy=policy_for(branch)
    if policy.get("closing")!="review": return {"required":False}
    now=timezone.localtime(timezone.now(),ZoneInfo(policy.get("timezone") or "Asia/Dhaka"))
    schedule=policy.get("schedule")
    row=next((r for r in schedule or [] if r["day"]==now.strftime("%A")),None)
    holidays=BranchLifecycle.objects.filter(branch=branch).values_list("holidays",flat=True).first() or []
    closed=(str(now.date()) in holidays or (bool(schedule) and (not row or not row["open"] or now.strftime("%H:%M")>row["to"])))
    if not closed: return {"required":False}
    pending=qs.filter(status__in=["WAITING","CALLED","HOLD","SERVING"]).count()
    blocked=CustomerJourney.objects.filter(branch=branch,state="BLOCKED").count()
    reserved=Appointment.objects.filter(branch=branch,state="RESERVED",starts_at__date=now.date()).count()
    return {"required":bool(pending or blocked or reserved),"tickets":pending,"blocked_journeys":blocked,"appointments":reserved}
