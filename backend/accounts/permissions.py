
from dataclasses import dataclass
from typing import Optional, Tuple

from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)

from rest_framework.exceptions import (
    PermissionDenied,
    ValidationError,
)

from rest_framework.permissions import BasePermission

from .models import Membership, MembershipBranch

from .rbac_defaults import (
    PAGE_KEYS,
    ACTION_KEYS,
    default_permissions,
    empty_permissions,
    validate_permission_matrix,
)


# =========================================================
# 1. Standard authorization error
# =========================================================

class RBACDenied(PermissionDenied):

    def __init__(
        self,
        message,
        code="PERMISSION_DENIED",
    ):
        super().__init__(
            detail={
                "code": code,
                "detail": message,
                "fields": {},
            },
            code=code,
        )


# =========================================================
# 2. Existing authentication and tenant checks
# =========================================================

def authorized_membership(
    request,
    business_id,
    roles=None,
):
    """
    Preserve the existing session-based tenant boundary.

    A query parameter or request body never grants
    access to another business.
    """

    if (
        not request.user.is_authenticated
        or not request.user.is_active
    ):
        raise RBACDenied(
            "Authentication required.",
            code="AUTHENTICATION_REQUIRED",
        )

    if request.user.must_change_password:
        raise RBACDenied(
            "Change your temporary password "
            "before accessing the workspace.",
            code="PASSWORD_CHANGE_REQUIRED",
        )

    session_business = request.session.get(
        "business_id"
    )

    if (
        session_business is None
        or business_id is None
        or str(session_business) != str(business_id)
    ):
        raise RBACDenied(
            "Business context does not match "
            "the active login.",
            code="TENANT_FORBIDDEN",
        )

    member = (
        Membership.objects
        .select_related("business", "role_config")
        .filter(
            user=request.user,
            business_id=business_id,
            is_active=True,
        )
        .first()
    )

    if member is None:
        raise RBACDenied(
            "Not authorized for this business.",
            code="TENANT_FORBIDDEN",
        )

    # Prevent a malformed OWNER membership from
    # becoming a platform-level or tenant-level bypass.
    if (
        member.role == Membership.Role.OWNER
        and member.business.owner_id != member.user_id
    ):
        raise RBACDenied(
            "Invalid business ownership.",
            code="TENANT_FORBIDDEN",
        )

    # Backward compatibility for APIs not yet
    # migrated to the dynamic permission engine.
    if (
        roles is not None
        and member.role not in roles
    ):
        raise RBACDenied(
            "Not authorized for this business."
        )

    return member


class WorkspaceAccess(BasePermission):

    def has_permission(self, request, view):

        return bool(
            request.user.is_authenticated
            and request.user.is_active
            and not request.user.must_change_password
            and request.session.get("business_id")
        )


# =========================================================
# 3. Method-to-action mapping
# =========================================================

HTTP_ACTIONS = {
    "GET": "view",
    "HEAD": "view",
    "POST": "edit",
    "PUT": "edit",
    "PATCH": "edit",
    "DELETE": "delete",
}


def action_for_method(method):

    action = HTTP_ACTIONS.get(
        str(method).upper()
    )

    if action is None:
        raise RBACDenied(
            "Unsupported permission action."
        )

    return action


# =========================================================
# 4. Protected OWNER identity
# =========================================================

def is_business_owner(member):

    return (
        member.role == Membership.Role.OWNER
        and member.business.owner_id == member.user_id
    )


# =========================================================
# 5. Immutable request-level access policy
# =========================================================

@dataclass(frozen=True)
class AccessPolicy:

    membership: Membership

    business_id: int

    role_id: Optional[int]

    role_code: str

    role_name: str

    permissions: dict

    all_branches: bool

    # None means explicit business-wide scope.
    # Empty tuple means no branch access.
    branch_ids: Optional[Tuple[int, ...]]

    is_owner: bool


# =========================================================
# 6. Resolve authorized branch scope
# =========================================================

def resolve_branch_scope(member):
    """
    Return:
        None -> all branches in this business.
        tuple -> explicitly authorized branches.
        () -> no branch access.

    Never interpret a NULL legacy branch as
    unrestricted access for a non-owner.
    """

    if is_business_owner(member):
        return None

    if member.all_branches is True:
        return None

    # Read only assignments belonging to this tenant.
    # Foreign branch assignments are excluded even if
    # someone bypassed model validation.
    branch_ids = (
        MembershipBranch.objects
        .filter(
            membership_id=member.pk,
            branch__business_id=member.business_id,
        )
        .order_by("branch_id")
        .values_list("branch_id", flat=True)
    )

    return tuple(branch_ids)


# =========================================================
# 7. Resolve effective permissions
# =========================================================

def resolve_member_access(member):

    owner = is_business_owner(member)

    if (
        member.role == Membership.Role.OWNER
        and not owner
    ):
        raise RBACDenied(
            "Invalid business ownership.",
            code="TENANT_FORBIDDEN",
        )

    if owner:

        return AccessPolicy(
            membership=member,
            business_id=member.business_id,
            role_id=None,
            role_code="OWNER",
            role_name="Owner",
            permissions=default_permissions("OWNER"),
            all_branches=True,
            branch_ids=None,
            is_owner=True,
        )

    role = member.role_config

    # Fail closed if a legacy/non-owner membership
    # has no assigned role configuration.
    if role is None:

        return AccessPolicy(
            membership=member,
            business_id=member.business_id,
            role_id=None,
            role_code=member.role,
            role_name=member.get_role_display(),
            permissions=empty_permissions(),
            all_branches=False,
            branch_ids=(),
            is_owner=False,
        )

    if role.business_id != member.business_id:
        raise RBACDenied(
            "Role belongs to another business.",
            code="TENANT_FORBIDDEN",
        )

    if role.code == "OWNER":
        raise RBACDenied(
            "Invalid protected role assignment."
        )

    # Never trust malformed persisted permission JSON.
    try:
        validate_permission_matrix(role.permissions)

    except DjangoValidationError as exc:

        raise RBACDenied(
            "Invalid role permission configuration.",
            code="INVALID_ROLE_CONFIGURATION",
        ) from exc

    # Construct a fresh permission matrix.
    # Do not mutate saved role permissions.
    permissions = {
        page: {
            action: (
                role.permissions[page][action] is True
            )
            for action in ACTION_KEYS
        }
        for page in PAGE_KEYS
    }

    # Protected operations remain OWNER-only.
    # These restrictions override saved permission bits.
    for page in ("team", "plan", "setup"):
        permissions[page]["edit"] = False
        permissions[page]["delete"] = False

    scope = resolve_branch_scope(member)

    return AccessPolicy(
        membership=member,
        business_id=member.business_id,
        role_id=role.pk,
        role_code=role.code,
        role_name=role.name,
        permissions=permissions,
        all_branches=scope is None,
        branch_ids=scope,
        is_owner=False,
    )


def resolve_access(request, business_id=None):

    requested_id = request.query_params.get(
        "business"
    )

    if business_id is None:

        business_id = (
            requested_id
            if requested_id is not None
            else request.session.get("business_id")
        )

    elif (
        requested_id is not None
        and str(requested_id) != str(business_id)
    ):
        raise RBACDenied(
            "Conflicting business context.",
            code="TENANT_FORBIDDEN",
        )

    member = authorized_membership(
        request,
        business_id,
    )

    return resolve_member_access(member)


# =========================================================
# 8. Effective permission checks
# =========================================================

def has_permission(
    access,
    page,
    action="view",
):

    if (
        page not in PAGE_KEYS
        or action not in ACTION_KEYS
    ):
        return False

    actions = access.permissions.get(
        page, {}
    )

    # Edit/Delete must also have View.
    return (
        actions.get("view") is True
        and actions.get(action) is True
    )


def require_permission(
    access,
    page,
    action="view",
):

    if not has_permission(
        access,
        page,
        action,
    ):
        raise RBACDenied(
            f"You do not have {action} "
            f"access to {page}."
        )

    return access


def require_owner(access):

    if not access.is_owner:
        raise RBACDenied(
            "Only the business owner "
            "can perform this operation."
        )

    return access


# =========================================================
# 9. Branch authorization
# =========================================================

def normalize_branch_id(value):

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, str))
    ):
        raise ValidationError({
            "branch": "Invalid branch ID."
        })

    if isinstance(value, str):
        if not (
            value.isascii()
            and value.isdecimal()
            and len(value) <= 19
        ):
            raise ValidationError({
                "branch": "Invalid branch ID."
            })

    branch_id = int(value)

    if (
        branch_id <= 0
        or branch_id > 9223372036854775807
    ):
        raise ValidationError({
            "branch": "Invalid branch ID."
        })

    return branch_id


def require_branch_scope(access):
    """
    Operations requiring a branch must not run
    when the member has no authorized branches.
    """

    if access.branch_ids == ():
        raise RBACDenied(
            "No branches are assigned to your account.",
            code="BRANCH_SCOPE_DENIED",
        )

    return access


def can_access_branch(
    access,
    branch_id,
):
    from businesses.models import Branch

    branch_id = normalize_branch_id(branch_id)

    # Check tenant ownership even when all_branches=True.
    exists_in_business = Branch.objects.filter(
        pk=branch_id,
        business_id=access.business_id,
    ).exists()

    if not exists_in_business:
        return False

    if access.all_branches:
        return True

    return branch_id in (
        access.branch_ids or ()
    )


def require_branch(
    access,
    branch_id,
):

    if not can_access_branch(
        access,
        branch_id,
    ):
        raise RBACDenied(
            "You do not have access "
            "to this branch.",
            code="BRANCH_SCOPE_DENIED",
        )

    return access


def require_business_wide_scope(access):
    """
    For business-global mutations, such as updating
    a shared service catalog entry.
    """

    if not access.all_branches:
        raise RBACDenied(
            "This action requires "
            "business-wide branch access.",
            code="BRANCH_SCOPE_DENIED",
        )

    return access


# =========================================================
# 10. Tenant-safe queryset helpers
# =========================================================

def tenant_queryset(
    queryset,
    access,
    *,
    business_path,
):
    """
    Enforce the business boundary for all records.
    """

    return queryset.filter(
        **{
            business_path: access.business_id,
        }
    )


def scoped_queryset(
    queryset,
    access,
    *,
    business_path,
    branch_path,
):
    """
    Apply BOTH tenant and branch isolation.

    Examples:
        Branch:
            business_path="business_id"
            branch_path="pk"

        Counter:
            business_path="business_id"
            branch_path="branch_id"

        BranchService:
            business_path="branch__business_id"
            branch_path="branch_id"
    """

    from businesses.models import Branch

    queryset = tenant_queryset(
        queryset,
        access,
        business_path=business_path,
    )

    # Empty scope never becomes an unrestricted query.
    if access.branch_ids == ():
        return queryset.none()

    allowed = Branch.objects.filter(
        business_id=access.business_id,
    )

    if not access.all_branches:

        allowed = allowed.filter(
            pk__in=access.branch_ids or (),
        )

    return queryset.filter(
        **{
            f"{branch_path}__in": (
                allowed.values("pk")
            ),
        }
    )


# =========================================================
# 11. Protected QueueDay operations
# =========================================================

def require_queue_day_control(access):

    require_permission(
        access,
        "queue",
        "edit",
    )

    # Preserve the preset STAFF restriction.
    # Custom roles are evaluated by their real role code,
    # not the legacy Membership.role compatibility value.
    if access.role_code == "STAFF":
        raise RBACDenied(
            "Staff cannot manage queue-day lifecycle."
        )

    require_branch_scope(access)

    return access


# =========================================================
# 12. Effective permission response
# =========================================================

def effective_access_payload(access):

    return {
        "role_id": access.role_id,
        "role_code": access.role_code,
        "role_name": access.role_name,
        "permissions": access.permissions,
        "all_branches": access.all_branches,
        "branch_ids": (
            None
            if access.all_branches
            else list(access.branch_ids or ())
        ),
    }

class BusinessDiscoveryAccess(BasePermission):

    def has_permission(self, request, view):

        return bool(
            request.user.is_authenticated
            and request.user.is_active
            and not request.user.must_change_password
        )