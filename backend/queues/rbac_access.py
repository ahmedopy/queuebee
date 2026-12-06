from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control

from rest_framework.authentication import SessionAuthentication

from accounts.permissions import (
    WorkspaceAccess,
    RBACDenied,
    resolve_access,
    require_permission,
    require_branch_scope,
    require_branch,
    normalize_branch_id,
    scoped_queryset,
)

from businesses.models import Branch
from .models import Ticket, QueueDay


class PrivateQueueMixin:

    authentication_classes = [SessionAuthentication]
    permission_classes = [WorkspaceAccess]

    def finalize_response(self, request, response, *args, **kwargs):

        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        patch_cache_control(
            response,
            private=True,
            no_store=True,
        )

        return response


def get_queue_scope(
    request,
    page="queue",
    action="view",
):

    access = resolve_access(request)

    require_permission(access, page, action)

    # Empty non-owner branch scope always fails.
    require_branch_scope(access)

    requested_branch = request.query_params.get("branch")

    if requested_branch is not None:

        branch_id = normalize_branch_id(requested_branch)

        get_object_or_404(
            Branch.objects.filter(
                business_id=access.business_id,
            ),
            pk=branch_id,
        )

        require_branch(access, branch_id)

        return access, branch_id

    # Preserve old single-branch response behavior.
    if (
        access.branch_ids is not None
        and len(access.branch_ids) == 1
    ):
        return access, access.branch_ids[0]

    # None here means no additional branch filter,
    # NOT unrestricted branch authorization.
    return access, None


def require_target_branch(
    access,
    requested_branch_id,
    target_branch_id,
):

    require_branch(
        access,
        target_branch_id,
    )

    if (
        requested_branch_id is not None
        and requested_branch_id != target_branch_id
    ):
        raise RBACDenied(
            "The target belongs to a different branch.",
            code="BRANCH_SCOPE_DENIED",
        )


def scoped_ticket_queryset(access, branch_id=None):

    queryset = Ticket.objects.filter(
        service__business_id=access.business_id,
        branch_service__branch_id=F("branch_id"),
        branch_service__service_id=F("service_id"),
    ).filter(
        Q(counter__isnull=True)
        | Q(
            counter__business_id=access.business_id,
            counter__branch_id=F("branch_id"),
        )
    )

    queryset = scoped_queryset(
        queryset,
        access,
        business_path="business_id",
        branch_path="branch_id",
    )

    if branch_id is not None:
        queryset = queryset.filter(branch_id=branch_id)

    return queryset


def scoped_day_queryset(access, branch_id=None):

    queryset = QueueDay.objects.filter(
        branch_service__service__business_id=access.business_id,
    )

    queryset = scoped_queryset(
        queryset,
        access,
        business_path="branch_service__branch__business_id",
        branch_path="branch_service__branch_id",
    )

    if branch_id is not None:

        queryset = queryset.filter(
            branch_service__branch_id=branch_id,
        )

    return queryset