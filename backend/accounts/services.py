
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    validate_password,
)

from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from rest_framework.exceptions import (
    APIException,
    ValidationError,
)

from businesses.models import Business, Branch
from businesses.services import require_active_subscription

from .models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from .permissions import RBACDenied
from .rbac_services import seed_system_roles


# =========================================================
# Standard conflict responses
# =========================================================

class MemberLimit(APIException):

    status_code = 409

    default_code = "MEMBER_LIMIT"

    default_detail = "Active member limit reached."

    def __init__(self):

        super().__init__(
            detail={
                "code": self.default_code,
                "detail": self.default_detail,
                "fields": {},
            },
            code=self.default_code,
        )


class EmailExists(APIException):

    status_code = 409

    default_code = "EMAIL_EXISTS"

    default_detail = "Email is already registered."

    def __init__(self):

        super().__init__(
            detail={
                "code": self.default_code,
                "detail": self.default_detail,
                "fields": {
                    "email": [
                        self.default_detail
                    ],
                },
            },
            code=self.default_code,
        )


# =========================================================
# Transactional owner and tenant verification
# =========================================================

def locked_owner_business(owner, business_id):

    if (
        not owner.is_authenticated
        or not owner.is_active
        or owner.must_change_password
    ):
        raise RBACDenied(
            "An active owner account is required."
        )

    business = get_object_or_404(
        Business.objects.select_for_update(),
        pk=business_id,
    )

    valid_owner = Membership.objects.filter(
        business=business,
        user=owner,
        is_active=True,
        role=Membership.Role.OWNER,
    ).exists()

    if (
        not valid_owner
        or business.owner_id != owner.pk
    ):
        raise RBACDenied(
            "Only the business owner "
            "can manage team accounts."
        )

    return business


def check_member_quota(business):

    subscription = require_active_subscription(
        business
    )

    active_members = Membership.objects.filter(
        business=business,
        is_active=True,
    ).count()

    if active_members >= subscription.plan.max_members:
        raise MemberLimit()


# =========================================================
# Resolve authoritative role assignment
# =========================================================

def resolve_role_assignment(
    business,
    data,
    member=None,
):

    role_id = data.get("role_id")
    role_code = data.get("role")

    if role_code == "OWNER":
        raise RBACDenied(
            "OWNER cannot be assigned through team APIs."
        )

    if role_id is not None:

        role = (
            BusinessRole.objects
            .select_for_update()
            .filter(
                business=business,
                pk=role_id,
            )
            .first()
        )

        if role is None:
            raise ValidationError({
                "role_id": (
                    "Choose a valid role from "
                    "this business."
                )
            })

    elif role_code is not None:

        if role_code not in ("MANAGER", "STAFF"):
            raise ValidationError({
                "role": (
                    "A valid role_id is required "
                    "for custom roles."
                )
            })

        # Covers newly registered businesses and
        # legacy businesses created outside signup.
        seed_system_roles(business)

        role = BusinessRole.objects.select_for_update().get(
            business=business,
            code=role_code,
            is_system=True,
        )

    elif (
        member is not None
        and "role_id" not in data
    ):
        # A branch-only or status-only update must not
        # implicitly replace the member's assigned role.
        role = member.role_config

        if role is None:
            return member.role, None

    else:

        raise ValidationError({
            "role_id": "Select a valid role."
        })

    if (
        role.business_id != business.pk
        or role.code == "OWNER"
    ):
        raise RBACDenied(
            "Invalid role assignment."
        )

    # Preserve the legacy role field while keeping the
    # actual custom role authoritative via role_config.
    legacy_role = (
        role.code
        if role.code in ("MANAGER", "STAFF")
        else Membership.Role.STAFF
    )

    return legacy_role, role


# =========================================================
# Resolve explicit branch scope
# =========================================================

def resolve_branch_assignment(
    business,
    data,
    member=None,
):

    scope_fields = {
        "branch",
        "all_branches",
        "branch_ids",
    }

    scope_changed = (
        member is None
        or bool(scope_fields.intersection(data))
    )

    if not scope_changed:

        # Preserve existing explicit scope.
        # Never reconstruct access from a stale
        # legacy branch field.
        all_branches = member.all_branches is True

        ids = []

        if not all_branches:

            ids = list(
                member.allowed_branches.filter(
                    business=business,
                )
                .order_by("pk")
                .values_list("pk", flat=True)
            )

        return all_branches, ids, False

    modern_scope = (
        "all_branches" in data
        or "branch_ids" in data
    )

    if "branch" in data and modern_scope:

        raise ValidationError({
            "branch": (
                "Use either legacy branch or "
                "all_branches/branch_ids."
            )
        })

    if "branch" in data:

        # Legacy null means UNASSIGNED, never all.
        all_branches = False

        ids = (
            [data["branch"]]
            if data["branch"] is not None
            else []
        )

    else:

        # All-branch access requires an explicit
        # Boolean True.
        all_branches = (
            data.get("all_branches") is True
        )

        ids = list(data.get("branch_ids", []))

    if all_branches and ids:

        raise ValidationError({
            "branch_ids": (
                "Explicit branch IDs cannot be combined "
                "with all-branch access."
            )
        })

    if len(ids) != len(set(ids)):

        raise ValidationError({
            "branch_ids": "Duplicate branches are not allowed."
        })

    if ids:

        valid_ids = set(
            Branch.objects.filter(
                business=business,
                pk__in=ids,
                is_active=True,
            ).values_list("pk", flat=True)
        )

        if valid_ids != set(ids):

            field = (
                "branch"
                if "branch" in data
                else "branch_ids"
            )

            raise ValidationError({
                field: (
                    "Choose active branches belonging "
                    "to this business."
                )
            })

    return all_branches, sorted(ids), True


def legacy_branch_id(
    all_branches,
    branch_ids,
):

    if (
        not all_branches
        and len(branch_ids) == 1
    ):
        return branch_ids[0]

    return None


def replace_branch_assignments(
    member,
    branch_ids,
):
    """
    Called inside a transaction, after tenant
    and branch validation.
    """

    MembershipBranch.objects.filter(
        membership=member,
    ).delete()

    if member.all_branches:

        if branch_ids:
            raise ValidationError({
                "branch_ids": (
                    "All-branch access must not have "
                    "explicit branch assignments."
                )
            })

        return

    # Use model validation rather than unchecked
    # bulk_create for these small assignment lists.
    for branch_id in branch_ids:

        MembershipBranch.objects.create(
            membership=member,
            branch_id=branch_id,
        )


def save_membership(member, **kwargs):

    try:

        member.save(**kwargs)

    except DjangoValidationError as exc:

        detail = (
            exc.message_dict
            if hasattr(exc, "message_dict")
            else exc.messages
        )

        raise ValidationError(detail) from exc


# =========================================================
# Create a team account
# =========================================================

@transaction.atomic
def create_team_member(
    *,
    owner,
    business_id,
    email,
    temporary_password,
    **assignment,
):

    business = locked_owner_business(
        owner,
        business_id,
    )

    legacy_role, role_config = (
        resolve_role_assignment(
            business,
            assignment,
        )
    )

    all_branches, branch_ids, _ = (
        resolve_branch_assignment(
            business,
            assignment,
        )
    )

    User = get_user_model()

    normalized = email.strip().lower()

    if User.objects.filter(
        email__iexact=normalized
    ).exists():
        raise EmailExists()

    check_member_quota(business)

    temporary_user = User(
        email=normalized,
    )

    try:

        validate_password(
            temporary_password,
            user=temporary_user,
        )

    except DjangoValidationError as exc:

        raise ValidationError({
            "detail": " ".join(exc.messages)
        }) from exc

    # The nested transaction allows a uniqueness
    # conflict to be safely handled without leaving
    # the enclosing transaction broken.
    try:

        with transaction.atomic():

            user = User.objects.create_user(
                email=normalized,
                password=temporary_password,
                must_change_password=True,
            )

    except IntegrityError:

        if User.objects.filter(
            email__iexact=normalized
        ).exists():
            raise EmailExists()

        raise

    member = Membership(
        user=user,
        business=business,
        role=legacy_role,
        role_config=role_config,
        all_branches=all_branches,
        branch_id=legacy_branch_id(
            all_branches,
            branch_ids,
        ),
    )

    save_membership(member)

    replace_branch_assignments(
        member,
        branch_ids,
    )

    return member


# =========================================================
# Update role, branch scope or membership status
# =========================================================

@transaction.atomic
def update_team_member(
    *,
    owner,
    business_id,
    member_id,
    **changes,
):

    business = locked_owner_business(
        owner,
        business_id,
    )

    member = get_object_or_404(
        Membership.objects.select_for_update(),
        pk=member_id,
        business=business,
    )

    if (
        member.role == Membership.Role.OWNER
        or member.user_id == business.owner_id
    ):
        raise RBACDenied(
            "OWNER membership cannot be modified "
            "through team APIs."
        )

    new_active = changes.get(
        "is_active",
        member.is_active,
    )

    legacy_role, role_config = (
        resolve_role_assignment(
            business,
            changes,
            member=member,
        )
    )

    (
        all_branches,
        branch_ids,
        scope_changed,
    ) = resolve_branch_assignment(
        business,
        changes,
        member=member,
    )

    # Reactivating a member also consumes quota.
    if new_active and not member.is_active:
        check_member_quota(business)

    member.role = legacy_role

    member.role_config = role_config

    member.is_active = new_active

    member.all_branches = all_branches

    member.branch_id = legacy_branch_id(
        all_branches,
        branch_ids,
    )

    save_membership(
        member,
        update_fields=[
            "role",
            "role_config",
            "is_active",
            "all_branches",
            "branch",
        ],
    )

    if scope_changed:

        replace_branch_assignments(
            member,
            branch_ids,
        )

    return member


# =========================================================
# Remove access without deleting historical records
# =========================================================

@transaction.atomic
def deactivate_team_member(
    *,
    owner,
    business_id,
    member_id,
):

    business = locked_owner_business(
        owner,
        business_id,
    )

    member = get_object_or_404(
        Membership.objects.select_for_update(),
        pk=member_id,
        business=business,
    )

    if (
        member.role == Membership.Role.OWNER
        or member.user_id == business.owner_id
    ):
        raise RBACDenied(
            "OWNER membership cannot be removed."
        )

    member.is_active = False

    save_membership(
        member,
        update_fields=["is_active"],
    )

    return member
