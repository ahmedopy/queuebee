"""Persistent configuration APIs, isolated from existing admission and queue behavior.

The stored values are not yet operational enforcement. All writes serialize on
Business, use a revision check, and append audit records in the same transaction.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.permissions import (WorkspaceAccess, resolve_access, require_owner,
                                  require_permission, require_branch, require_business_wide_scope)
from .models import Business, Branch, BusinessConfiguration, BranchConfiguration, ConfigurationAudit
from .configuration_serializers import (POLICY_KEYS, BusinessConfigurationInput,
                                        BranchConfigurationInput, SynchronizationInput)


class StaleConfiguration(APIException):
    status_code = 409
    default_code = "STALE_CONFIGURATION"
    default_detail = "Configuration changed. Reload and review before retrying."


def snapshot(business_id):
    config = BusinessConfiguration.objects.filter(business_id=business_id).first()
    return (config.revision, config.values) if config else (0, {})


def policy(values):
    return {k: v for k, v in values.items() if k in POLICY_KEYS}


def enforcement_capabilities():
    from django.conf import settings
    from queues.customer_identity import configured as otp
    from queues.remote_admission import verifier_configured
    from queues.payments import available, gateway_enabled, enabled
    from queues.providers import configured
    return {"admission_schedule":True,"capacity":True,"call_timeout":True,
        "closing_review":True,"managed_journeys":settings.QUEUEBEE_ENABLE_MANAGED_JOURNEYS,
        "phone_verification":otp(),"remote_location":verifier_configured(),
        "visit_payment":available(),"manual_payment":enabled(),"online_checkout":gateway_enabled(),"external_notifications":configured("notification"),
        "appointments":settings.QUEUEBEE_ENABLE_MANAGED_JOURNEYS and otp()}

def branch_payload(branch, revision, defaults):
    config = BranchConfiguration.objects.filter(branch=branch).first()
    overrides = config.overrides if config else {}
    return {"branch_id": branch.pk, "revision": revision, "defaults": policy(defaults),
            "overrides": overrides, "effective": {**policy(defaults), **overrides}, "enforcement_active": False, "enforcement_capabilities": enforcement_capabilities()}


def changes(before, after, **scope):
    return [{**scope, "key": key, "before": before.get(key), "after": after.get(key),
             "before_present": key in before, "after_present": key in after}
            for key in sorted(set(before) | set(after))
            if key not in before or key not in after or before[key] != after[key]]


def lock_config(request, expected, authorize):
    access = resolve_access(request)
    business = get_object_or_404(Business.objects.select_for_update(), pk=access.business_id)
    # Recheck authorization after taking the business mutation lock.
    access = resolve_access(request, business.pk)
    authorize(access)
    revision, values = snapshot(business.pk)
    if revision != expected:
        raise StaleConfiguration()
    return business, access, revision, values


def commit(business, actor, revision, values, operation, delta):
    if not delta:
        return revision
    revision += 1
    BusinessConfiguration.objects.update_or_create(business=business, defaults={"values": values, "revision": revision})
    ConfigurationAudit.objects.create(business=business, actor=actor, revision=revision, operation=operation, changes=delta)
    return revision


def owner(access):
    require_owner(access)
    require_business_wide_scope(access)


def branch_access(access, branch_id, action):
    require_permission(access, "branches", action)
    require_branch(access, branch_id)


class ConfigurationView(APIView):
    permission_classes = [WorkspaceAccess]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        patch_cache_control(response, private=True, no_store=True)
        return response


class BusinessConfigurationView(ConfigurationView):
    def get(self, request):
        access = resolve_access(request)
        owner(access)
        revision, values = snapshot(access.business_id)
        return Response({"revision": revision, "values": values, "enforcement_active": False, "enforcement_capabilities": enforcement_capabilities()})

    @transaction.atomic
    def patch(self, request):
        owner(resolve_access(request))
        serializer = BusinessConfigurationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        business, access, revision, before = lock_config(request, data['revision'], owner)
        after = {**before, **data['values']}
        delta = changes(before, after, scope="business")
        # Include effective branch impacts, while preserving explicit overrides.
        defaults = policy(before)
        proposed = policy(after)
        if defaults != proposed:
            overrides_by_branch = {row.branch_id: row.overrides for row in BranchConfiguration.objects.filter(branch__business=business)}
            for branch_id in Branch.objects.filter(business=business).values_list('pk', flat=True):
                overrides = overrides_by_branch.get(branch_id, {})
                delta.extend(changes({**defaults, **overrides}, {**proposed, **overrides}, scope="effective_branch", branch_id=branch_id))
        revision = commit(business, request.user, revision, after, "business_defaults", delta)
        return Response({"revision": revision, "values": after, "enforcement_active": False, "enforcement_capabilities": enforcement_capabilities()})


class BranchConfigurationView(ConfigurationView):
    @transaction.atomic
    def get(self, request, branch_id):
        access = resolve_access(request)
        branch_access(access, branch_id, "view")
        get_object_or_404(Business.objects.select_for_update(), pk=access.business_id)
        access = resolve_access(request, access.business_id)
        branch_access(access, branch_id, "view")
        branch = get_object_or_404(Branch, pk=branch_id, business_id=access.business_id)
        revision, defaults = snapshot(access.business_id)
        return Response(branch_payload(branch, revision, defaults))

    @transaction.atomic
    def patch(self, request, branch_id):
        authorize = lambda access: branch_access(access, branch_id, "edit")
        authorize(resolve_access(request))
        serializer = BranchConfigurationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        business, access, revision, defaults = lock_config(request, data['revision'], authorize)
        branch = get_object_or_404(Branch, pk=branch_id, business=business)
        before = branch_payload(branch, revision, defaults)['overrides']
        after = {**before, **data['values']}
        for key in data['reset']:
            after.pop(key, None)
        delta = changes(before, after, scope="branch_override", branch_id=branch.pk)
        if delta:
            BranchConfiguration.objects.update_or_create(branch=branch, defaults={"overrides": after})
        if delta:
            delta.extend(changes({**policy(defaults), **before}, {**policy(defaults), **after}, scope="effective_branch", branch_id=branch.pk))
        revision = commit(business, request.user, revision, defaults, "branch_override", delta)
        return Response(branch_payload(branch, revision, defaults))


class ConfigurationSyncView(ConfigurationView):
    @transaction.atomic
    def post(self, request):
        owner(resolve_access(request))
        serializer = SynchronizationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        business, access, revision, defaults = lock_config(request, data['revision'], owner)
        branches = list(Branch.objects.filter(business=business, pk__in=data['branch_ids']).order_by('pk'))
        if len(branches) != len(data['branch_ids']):
            raise ValidationError("One or more branches are unavailable in this business.")
        review, delta = [], []
        for branch in branches:
            before = branch_payload(branch, revision, defaults)['overrides']
            after = dict(before)
            for key, value in sorted(data['values'].items()):
                current = before.get(key, defaults.get(key))
                status = "skipped_override" if key in before else "unchanged" if current == value else "eligible"
                review.append({"branch_id": branch.pk, "key": key, "before": current, "after": value if status == "eligible" else current, "status": status})
                if status == "eligible":
                    after[key] = value
            if data['apply'] and before != after:
                BranchConfiguration.objects.update_or_create(branch=branch, defaults={"overrides": after})
                delta.extend(changes(before, after, scope="branch_override", branch_id=branch.pk))
        if data['apply']:
            revision = commit(business, request.user, revision, defaults, "selected_branch_sync", delta)
        return Response({"revision": revision, "applied": data['apply'], "rows": review, "changed_count": len(delta), "enforcement_active": False, "enforcement_capabilities": enforcement_capabilities()})


class ConfigurationAuditView(ConfigurationView):
    def get(self, request):
        access = resolve_access(request)
        owner(access)
        rows = ConfigurationAudit.objects.filter(business_id=access.business_id)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([{"revision": row.revision, "actor_id": row.actor_id, "operation": row.operation, "changes": row.changes, "created_at": row.created_at} for row in page])
