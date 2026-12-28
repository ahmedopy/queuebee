"""
- The active business comes from the logged-in Django session, not a client ID.
- Staff may view resources in their assigned branch and open/close its counters.
- Business-wide configuration belongs to OWNER/business-wide MANAGER.
- Branch creation and subscription changes belong to OWNER.
- Deleting referenced records is rejected; no ticket history is discarded.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import Membership
from accounts.permissions import (
    WorkspaceAccess,
    resolve_access,
    require_owner,
    require_branch,
    require_business_wide_scope,
    normalize_branch_id,
)
from django.db.models import F
from .resource_access import ResourceScopeMixin
from queues.models import Ticket
from queues.services import fail as queue_fail

from .models import (
    Business, Branch, Service, BranchService, Counter, CounterService,
    SaaSPlan, Subscription,
)
from .serializers import (
    BusinessCreateSerializer, BusinessSerializer, BranchSerializer,
    ServiceSerializer, BranchServiceSerializer, CounterSerializer,
    CounterServiceSerializer, SaaSPlanSerializer,
)
from .services import build_business, active_plan, require_active_subscription, usage as active_usage
from .commitment_guards import assert_deactivation_allowed
from django.utils.cache import patch_cache_control

from accounts.permissions import (
    BusinessDiscoveryAccess,
    RBACDenied,
    resolve_member_access,
)


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This record is in use or exceeds the current plan limits."
    default_code = "CONFLICT"


def save_validated(serializer, **kwargs):
    """Translate model-level validation and unique constraints into API errors."""
    try:
        return serializer.save(**kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail) from exc
    except IntegrityError as exc:
        raise Conflict("Duplicate or conflicting record.") from exc


def delete_safely(instance):
    """Never silently cascade-delete an existing configuration or ticket history."""
    try:
        instance.delete()
    except ProtectedError as exc:
        raise Conflict("Cannot delete this record while related data exists. Deactivate it instead.") from exc


def subscription_info(business):
    sub = get_object_or_404(
        Subscription.objects.select_related("plan"), business=business
    )
    from .entitlements import feature_map
    return {
        "features": feature_map(sub.plan),
        "business_id": business.id,
        "subscription_id": sub.id,
        "status": sub.status,
        "plan_code": sub.plan.code,
        "plan_name": sub.plan.name,
        "limits": {
            "branches": sub.plan.max_branches,
            "counters": sub.plan.max_counters,
            "members": sub.plan.max_members,
        },
        "usage": active_usage(business),
    }


def check_quota(business, resource):
    """Caller holds a Business transaction lock; SQLite locks less strongly than PostgreSQL."""
    plan = require_active_subscription(business).plan
    limits = {
        "branches": plan.max_branches,
        "counters": plan.max_counters,
    }
    if resource == "branches" and Branch.objects.filter(business=business,is_active=True).exists():
        from .entitlements import require_feature
        require_feature(business,"multi_branch")
    if active_usage(business)[resource] >= limits[resource]:
        raise Conflict(f"Active {resource} limit reached for the current plan.")





BusinessScopeMixin = ResourceScopeMixin


# ---------- Businesses and plans ----------

class BusinessListCreate(generics.ListCreateAPIView):
    permission_classes = [WorkspaceAccess]

    def get_serializer_class(self):
        return BusinessCreateSerializer if self.request.method == "POST" else BusinessSerializer

    def list(self, request, *args, **kwargs):

        members = (
            Membership.objects.filter(
                user=request.user,
                is_active=True,
            )
            .select_related(
                "business",
                "role_config",
            )
            .order_by("id")
        )

        results = []

        for member in members:

            try:

                access = resolve_member_access(member)

            except RBACDenied:

                continue

            business = member.business

            row = {
                "id": business.pk,
                "name": business.name,
                "slug": business.slug,

                # Preserve legacy field.
                "role": member.role,

                # New authoritative role information.
                "role_code": access.role_code,
                "role_name": access.role_name,
            }

            if access.is_owner:

                row["business_code"] = (
                    business.business_code
                )

            results.append(row)

        response = Response(results)

        patch_cache_control(
            response,
            private=True,
            no_store=True,
        )

        return response

    def create(self, request, *args, **kwargs):
        require_owner(resolve_access(request))
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            business = build_business(request.user, **serializer.validated_data)
        request.session["business_id"] = business.id
        return Response({
            "id": business.id, "name": business.name, "slug": business.slug,
            "business_code": business.business_code,
            "plan_code": business.subscription.plan.code,
        }, status=status.HTTP_201_CREATED)
        
    def get_permissions(self):

        if self.request.method in ("GET", "HEAD"):
            return [BusinessDiscoveryAccess()]

        return super().get_permissions()        


class PlanList(generics.ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = SaaSPlanSerializer
    pagination_class = None

    def get_queryset(self):
        return SaaSPlan.objects.filter(is_active=True).order_by("id")


class SubscriptionDetail(BusinessScopeMixin, generics.GenericAPIView):
    permission_page = "plan"

    def get(self, request):
        business, member = self.workspace()
        return Response(subscription_info(business))


class ChangePlan(BusinessScopeMixin, generics.GenericAPIView):
    permission_page = "plan"

    def post(self, request):
        business, member = self.workspace()
        require_owner(member)
        submitted_id = request.data.get("business_id", request.data.get("business"))
        if submitted_id is None or str(submitted_id) != str(business.id):
            raise ValidationError({"business_id": "Use the current business ID."})
        code = request.data.get("plan_code")
        if not code:
            raise ValidationError({"plan_code": "This field is required."})

        with transaction.atomic():
            business = Business.objects.select_for_update().get(pk=business.pk)
            sub = get_object_or_404(
                Subscription.objects.select_for_update().select_related("plan"),
                business=business,
            )
            if sub.status != Subscription.Status.ACTIVE:
                raise PermissionDenied("Subscription is not active.")
            new_plan = active_plan(code)
            used = active_usage(business)
            if (used["branches"] > new_plan.max_branches or
                    used["counters"] > new_plan.max_counters or
                    used["members"] > new_plan.max_members):
                raise Conflict("Current usage exceeds the selected plan limits.")
            previous=sub.plan.code
            sub.plan = new_plan
            sub.save(update_fields=["plan"])
            if previous != new_plan.code:
                from .models import SetupAudit
                SetupAudit.objects.create(business=business,actor=request.user,operation="plan_change",
                    changes={"before":previous,"after":new_plan.code})

        return Response(subscription_info(business))


# ---------- Branches ----------

class BranchListCreate(BusinessScopeMixin, generics.ListCreateAPIView):
    permission_page = "branches"
    lookup_kind = "branch"

    serializer_class = BranchSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = Branch.objects.filter(business=business).order_by("id")
        return self.restrict_branch(qs, member, "id")

    def perform_create(self, serializer):
        business, member = self.workspace()
        require_business_wide_scope(member)
        with transaction.atomic():
            business = Business.objects.select_for_update().get(pk=business.pk)
            if serializer.validated_data.get("is_active", True):
                check_quota(business, "branches")
            save_validated(serializer, business=business)


class BranchDetail(BusinessScopeMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_page = "branches"
    lookup_kind = "branch"

    serializer_class = BranchSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = Branch.objects.filter(business=business)
        return self.restrict_branch(qs, member, "id")

    def perform_update(self, serializer):
        branch = serializer.instance
        business, member = self.workspace()
        require_branch(member, branch.pk)
        data = serializer.validated_data
        new_active = data.get("is_active", branch.is_active)
        if not new_active and branch.is_active:
            if Ticket.objects.filter(branch=branch, status__in=Ticket.ACTIVE_STATUSES).exists():
                raise Conflict("Finish the active queue before deactivating this branch.")
        if data.get("slug", branch.slug) != branch.slug and Ticket.objects.filter(branch=branch).exists():
            raise ValidationError({"slug": "Cannot change a branch URL after issuing tickets."})

        with transaction.atomic():
            business = Business.objects.select_for_update().get(pk=business.pk)
            branch = Branch.objects.select_for_update().get(pk=branch.pk, business=business)
            serializer.instance = branch
            new_active = data.get("is_active", branch.is_active)
            from .models import BranchLifecycle
            if new_active and BranchLifecycle.objects.filter(branch=branch, state="ARCHIVED").exists():
                raise Conflict("Archived branches cannot be reactivated.")
            if not new_active and branch.is_active:
                assert_deactivation_allowed(branch)
            if data.get("slug", branch.slug) != branch.slug and Ticket.objects.filter(branch=branch).exists():
                raise ValidationError({"slug": "Cannot change a branch URL after issuing tickets."})
            if new_active and not branch.is_active:
                check_quota(business, "branches")
            save_validated(serializer)
            if not new_active:
                Counter.objects.filter(branch=branch, is_open=True).update(is_open=False)

    def perform_destroy(self, instance):
        _, member = self.workspace()
        require_branch(member, instance.pk)
        delete_safely(instance)


# ---------- Business-wide service catalog ----------

class ServiceListCreate(BusinessScopeMixin, generics.ListCreateAPIView):
    permission_page = "services"

    serializer_class = ServiceSerializer

    def get_queryset(self):
        business, access = self.workspace()
        qs = Service.objects.filter(
            business=business,
        ).order_by("id")
        return self.restrict_catalog(qs, access)

    def perform_create(self, serializer):
        business, member = self.workspace()
        require_business_wide_scope(member)
        require_active_subscription(business)
        save_validated(serializer, business=business)


class ServiceDetail(BusinessScopeMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_page = "services"

    serializer_class = ServiceSerializer

    def get_queryset(self):
        business, access = self.workspace()
        qs = Service.objects.filter(
            business=business,
        )
        return self.restrict_catalog(qs, access)

    def perform_update(self, serializer):
        business, member = self.workspace()
        require_business_wide_scope(member)
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            serializer.instance = Service.objects.select_for_update().get(pk=serializer.instance.pk, business=business)
            if serializer.instance.is_active and serializer.validated_data.get("is_active") is False:
                assert_deactivation_allowed(serializer.instance)
            save_validated(serializer)

    def perform_destroy(self, instance):
        _, member = self.workspace()
        require_business_wide_scope(member)
        delete_safely(instance)


# ---------- Which services each branch offers ----------

class BranchServiceListCreate(BusinessScopeMixin, generics.ListCreateAPIView):
    permission_page = "services"

    serializer_class = BranchServiceSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = BranchService.objects.filter(branch__business=business, service__business=business).select_related(
            "branch", "service"
        ).order_by("id")
        return self.restrict_branch(qs, member, "branch_id")

    def perform_create(self, serializer):
        business, member = self.workspace()
        branch = serializer.validated_data["branch"]
        require_branch(member, branch.id)
        if branch.business_id != business.id:
            raise PermissionDenied("Branch belongs to another business.")
        require_active_subscription(business)
        save_validated(serializer)


class BranchServiceDetail(BusinessScopeMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_page = "services"

    serializer_class = BranchServiceSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = BranchService.objects.filter(branch__business=business, service__business=business)
        return self.restrict_branch(qs, member, "branch_id")

    def perform_update(self, serializer):
        business, member = self.workspace()
        require_branch(member, serializer.instance.branch_id)
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            serializer.instance = BranchService.objects.select_for_update().get(pk=serializer.instance.pk, branch__business=business)
            if serializer.instance.is_active and serializer.validated_data.get("is_active") is False:
                assert_deactivation_allowed(serializer.instance)
            save_validated(serializer)

    def perform_destroy(self, instance):
        _, member = self.workspace()
        require_branch(member, instance.branch_id)
        delete_safely(instance)


# ---------- Branch counters ----------

class CounterListCreate(BusinessScopeMixin, generics.ListCreateAPIView):
    permission_page = "counters"
    lookup_kind = "counter"

    serializer_class = CounterSerializer

    def get_queryset(self):
        business, access = self.workspace()

        qs = Counter.objects.filter(
            business=business,
        ).order_by("branch_id", "number")

        qs = self.restrict_branch(
            qs, access, "branch_id"
        )

        branch_id = self.request.query_params.get(
            "branch"
        )

        if branch_id is not None:
            qs = qs.filter(
                branch_id=normalize_branch_id(branch_id)
            )

        return qs

    def perform_create(self, serializer):
        business, member = self.workspace()
        if member.role_code=="STAFF":
            raise PermissionDenied("Staff may operate counters but cannot create them.")
        branch = serializer.validated_data["branch"]
        require_branch(member, branch.id)
        if branch.business_id != business.id:
            raise PermissionDenied("Branch belongs to another business.")
        if not branch.is_active:
            raise ValidationError({"branch": "Cannot create a counter in an inactive branch."})
        if serializer.validated_data.get("is_open") and not serializer.validated_data.get("is_active", True):
            raise ValidationError({"is_open": "An inactive counter cannot be open."})
        with transaction.atomic():
            business = Business.objects.select_for_update().get(pk=business.pk)
            if serializer.validated_data.get("is_active", True):
                check_quota(business, "counters")
            save_validated(serializer, business=business)


from .queue_protection import ProtectedCounterConfigurationMixin


class CounterDetail(ProtectedCounterConfigurationMixin, BusinessScopeMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_page = "counters"

    serializer_class = CounterSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = Counter.objects.filter(business=business)
        return self.restrict_branch(qs, member, "branch_id")


    def perform_update(self, serializer):
        counter = serializer.instance
        business, member = self.workspace()
        data = serializer.validated_data
        if member.role_code=="STAFF" and set(data)-{"is_open"}:
            raise PermissionDenied("Staff may only open or close counters.")

        require_branch(member, counter.branch_id)

        with transaction.atomic():
            business = Business.objects.select_for_update().get(
                pk=business.pk
            )

            # Read the latest counter state inside the transaction.
            counter = get_object_or_404(
                Counter.objects.select_for_update(),
                pk=counter.pk,
                business=business
            )

            serializer.instance = counter

            new_active = data.get(
                "is_active",
                counter.is_active
            )

            new_open = data.get(
                "is_open",
                counter.is_open if new_active else False
            )

            is_closing = (
                counter.is_open and not new_open
            )

            is_deactivating = (
                counter.is_active and not new_active
            )

            if is_deactivating:
                assert_deactivation_allowed(counter)

            # Prevent both closing and deactivating
            # a counter with an occupied ticket.
            if is_closing or is_deactivating:
                occupied = Ticket.objects.filter(
                    counter=counter,
                    status__in=Ticket.COUNTER_OCCUPIED_STATUSES
                ).exists()

                if occupied:
                    queue_fail(
                        "COUNTER_BUSY",
                        "A busy counter cannot be closed or deactivated."
                    )

            # An inactive counter or branch cannot be open.
            if new_open and (
                not new_active or not counter.branch.is_active
            ):
                raise ValidationError({
                    "is_open":
                        "The counter and its branch must be active."
                })

            # Deactivating an idle counter also closes it.
            if not new_active:
                data["is_open"] = False

            # Preserve subscription quota enforcement.
            if new_active and not counter.is_active:
                check_quota(business, "counters")

            save_validated(serializer)


    def perform_destroy(self, instance):
        _, member = self.workspace()
        if member.role_code=="STAFF":
            raise PermissionDenied("Staff cannot delete counters.")
        require_branch(member, instance.branch_id)
        delete_safely(instance)


# ---------- Which services a particular counter can serve ----------

class CounterServiceListCreate(BusinessScopeMixin, generics.ListCreateAPIView):
    permission_page = "services"

    serializer_class = CounterServiceSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = CounterService.objects.filter(counter__business=business, branch_service__branch__business=business, branch_service__service__business=business, branch_service__branch_id=F('counter__branch_id')).order_by("id")
        return self.restrict_branch(qs, member, "counter__branch_id")

    def perform_create(self, serializer):
        business, member = self.workspace()
        counter = serializer.validated_data["counter"]
        require_branch(member, counter.branch_id)
        if counter.business_id != business.id:
            raise PermissionDenied("Counter belongs to another business.")
        require_active_subscription(business)
        save_validated(serializer)


def ensure_mapping_remains_available(instance):
    """Avoid orphaning queued customers by removing the final eligible mapping."""
    if not instance.is_active:
        return
    alternatives = CounterService.objects.filter(
        branch_service_id=instance.branch_service_id, is_active=True
    ).exclude(pk=instance.pk).exists()
    if not alternatives and Ticket.objects.filter(
        branch_service_id=instance.branch_service_id,
        status__in=Ticket.ACTIVE_STATUSES,
    ).exists():
        raise Conflict("Cannot remove the last eligible counter while tickets are active.")


class CounterServiceDetail(ProtectedCounterConfigurationMixin, BusinessScopeMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_page = "services"

    serializer_class = CounterServiceSerializer

    def get_queryset(self):
        business, member = self.workspace()
        qs = CounterService.objects.filter(counter__business=business, branch_service__branch__business=business, branch_service__service__business=business, branch_service__branch_id=F('counter__branch_id'))
        return self.restrict_branch(qs, member, "counter__branch_id")

    def perform_update(self, serializer):
        _, member = self.workspace()
        require_branch(member, serializer.instance.counter.branch_id)
        if serializer.validated_data.get("is_active") is False:
            ensure_mapping_remains_available(serializer.instance)
        save_validated(serializer)

    def perform_destroy(self, instance):
        _, member = self.workspace()
        require_branch(member, instance.counter.branch_id)
        ensure_mapping_remains_available(instance)
        delete_safely(instance)
