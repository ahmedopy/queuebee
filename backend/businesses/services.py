from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework.exceptions import PermissionDenied, ValidationError
from accounts.models import Membership
from .models import Business, Branch, Counter, SaaSPlan, Subscription, new_business_code
from accounts.rbac_services import seed_system_roles


def active_plan(plan_code):
    try:
        return SaaSPlan.objects.get(code=plan_code, is_active=True)
    except SaaSPlan.DoesNotExist:
        raise ValidationError({"plan_code": "Selected plan is unavailable."})


def usage(business):
    return {
        "branches": Branch.objects.filter(business=business, is_active=True).count(),
        "counters": Counter.objects.filter(business=business, is_active=True).count(),
        "members": Membership.objects.filter(business=business, is_active=True).count(),
    }


def plan_details(business):
    sub = Subscription.objects.select_related("plan").get(business=business)
    return {
        "business_id": business.id, "subscription_id": sub.id,
        "status": sub.status, "plan_code": sub.plan.code, "plan_name": sub.plan.name,
        "limits": {"branches": sub.plan.max_branches, "counters": sub.plan.max_counters,
                   "members": sub.plan.max_members},
        "usage": usage(business),
    }


def require_active_subscription(business):
    try:
        sub = Subscription.objects.select_related("plan").get(business=business)
    except Subscription.DoesNotExist:
        raise ValidationError({"subscription": "Business has no current subscription."})
    if sub.status != Subscription.Status.ACTIVE or not sub.plan.is_active:
        raise PermissionDenied("Business subscription is not active.")
    return sub



def build_business(user, *, name, slug, plan_code):
    """Called inside owner signup or new-business transaction."""

    plan = active_plan(plan_code)

    if Business.objects.filter(
        slug__iexact=slug
    ).exists():
        raise ValidationError({
            "slug": "This slug is already in use."
        })

    for attempt in range(8):

        try:
            with transaction.atomic():

                business = Business.objects.create(
                    name=name,
                    slug=slug,
                    owner=user,
                    business_code=new_business_code(),
                )

                Membership.objects.create(
                    user=user,
                    business=business,
                    role=Membership.Role.OWNER,
                    all_branches=True,
                )

                Subscription.objects.create(
                    business=business,
                    plan=plan,
                    status=Subscription.Status.ACTIVE,
                )

                # New v9 addition:
                # Independent roles for this business.
                seed_system_roles(business)

                return business

        except IntegrityError as exc:

            if (
                "business_code" not in str(exc)
                or attempt == 7
            ):
                raise

    raise RuntimeError(
        "Could not allocate business code"
    )


@transaction.atomic
def change_business_plan(business, new_code):
    locked = Business.objects.select_for_update().get(pk=business.pk)
    new_plan = active_plan(new_code)
    sub = Subscription.objects.select_for_update().get(business=locked)
    counts = usage(locked)
    if (counts["branches"] > new_plan.max_branches or
        counts["counters"] > new_plan.max_counters or
        counts["members"] > new_plan.max_members):
        from rest_framework.exceptions import APIException
        class OverLimit(APIException):
            status_code = 409
            default_detail = "Current active usage exceeds target plan limits."
            default_code = "PLAN_LIMIT_EXCEEDED"
        raise OverLimit()
    sub.plan = new_plan
    sub.save(update_fields=["plan"])
    return sub


def check_counter_quota_locked(business):
    """Caller must hold select_for_update() lock on Business."""
    sub = require_active_subscription(business)
    if Counter.objects.filter(business=business, is_active=True).count() >= sub.plan.max_counters:
        from rest_framework.exceptions import APIException
        class Limit(APIException):
            status_code = 409
            default_detail = "Active counter limit reached for the current plan."
            default_code = "COUNTER_LIMIT"
        raise Limit()
