"""Explicit plan feature permissions; commercial tier allocations are not inferred."""
from rest_framework.exceptions import PermissionDenied
from .models import PLAN_FEATURES, PlanFeaturePolicy
from .services import require_active_subscription


def feature_map(plan):
    policy=PlanFeaturePolicy.objects.filter(plan=plan).first()
    allowed=set(policy.allowed) if policy else set(PLAN_FEATURES)
    return {key:key in allowed for key in PLAN_FEATURES}


def require_feature(business,key):
    plan=require_active_subscription(business).plan
    if not feature_map(plan).get(key,False):
        raise PermissionDenied(f"The current subscription does not include {key}.",
            code="PLAN_FEATURE_DISABLED")
