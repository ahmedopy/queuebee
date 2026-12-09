"""Shared configuration readiness and admission policy. Legacy branches remain compatible."""
from .models import BranchLifecycle, BranchService, Counter, CounterService
from .services import require_active_subscription

def state_for(branch):
    return BranchLifecycle.objects.filter(branch=branch).values_list("state", flat=True).first() or ("OPEN" if branch.is_active else "CLOSED")

def readiness(branch):
    offerings = list(BranchService.objects.filter(branch=branch, service__business_id=branch.business_id,
        is_active=True, service__is_active=True).values_list("pk", flat=True))
    mapped = set(CounterService.objects.filter(counter__branch=branch, counter__business_id=branch.business_id,
        counter__is_active=True, is_active=True, branch_service_id__in=offerings).values_list("branch_service_id", flat=True))
    checks = {"active_branch": branch.is_active,
        "active_offerings": bool(offerings),
        "active_counters": Counter.objects.filter(branch=branch,business_id=branch.business_id,is_active=True).exists(),
        "all_offerings_mapped": bool(offerings) and set(offerings) <= mapped}
    return {"ready": all(checks.values()), "checks": checks, "unmapped_offering_ids": sorted(set(offerings)-mapped),
            "staff_resource_routing_enforced": False}

def admission_allowed(branch):
    return branch.is_active and state_for(branch) == "OPEN"


def schedule_window(branch, *, at=None, finish=None, offering=None):
    """Derived admission window; never reopens manually closed branches or mutates tickets."""
    from django.utils import timezone
    from zoneinfo import ZoneInfo
    from queues.journey_domain import policy_for
    _, base = policy_for(branch)
    _, effective = policy_for(branch, offering) if offering else (None, base)
    tz = ZoneInfo(base.get("timezone") or "Asia/Dhaka")
    local = timezone.localtime(at or timezone.now(), tz)
    end = timezone.localtime(finish, tz) if finish else None
    holidays = BranchLifecycle.objects.filter(branch=branch).values_list("holidays", flat=True).first() or []
    if str(local.date()) in holidays:
        return "BRANCH_HOLIDAY"
    if end and end.date() != local.date():
        return "OUTSIDE_ADMISSION_HOURS"
    for schedule in (base.get("schedule"), effective.get("schedule")):
        if schedule:
            row = next((x for x in schedule if x["day"] == local.strftime("%A")), None)
            if not row or not row["open"] or not row["from"] <= local.strftime("%H:%M") <= row["last"]:
                return "OUTSIDE_ADMISSION_HOURS"
            if end and end.strftime("%H:%M") > row["to"]:
                return "OUTSIDE_ADMISSION_HOURS"
    return None


def effective_admission(branch):
    state = state_for(branch)
    if not branch.is_active or state != "OPEN":
        return {"accepting":False,"reason":"BRANCH_NOT_ACCEPTING"}
    reason = schedule_window(branch)
    return {"accepting":reason is None,"reason":reason}
