
from django.db import transaction
from django.utils.text import slugify

from .models import BusinessRole
from .rbac_defaults import (
    default_permissions,
    SYSTEM_ROLE_CODES,
)


@transaction.atomic
def seed_system_roles(business):

    roles = {}

    for code, name in (
        ("MANAGER", "Manager"),
        ("STAFF", "Staff"),
    ):
        role, _ = BusinessRole.objects.get_or_create(
            business=business,
            code=code,
            defaults={
                "name": name,
                "permissions": default_permissions(code),
                "is_system": True,
            },
        )

        roles[code] = role

    return roles


def generate_role_code(business_id, name):
    """
    Generate an immutable code unique to the business.

    Caller must hold the Business transaction lock.
    """

    base = slugify(name).replace("-", "_").upper()

    base = base.strip("_") or "ROLE"

    max_length = BusinessRole._meta.get_field(
        "code"
    ).max_length

    base = base[:max_length]

    reserved = {
        "OWNER",
        *SYSTEM_ROLE_CODES,
    }

    candidate = base
    sequence = 2

    while (
        candidate in reserved
        or BusinessRole.objects.filter(
            business_id=business_id,
            code=candidate,
        ).exists()
    ):
        suffix = f"_{sequence}"

        candidate = (
            base[:max_length - len(suffix)]
            + suffix
        )

        sequence += 1

    return candidate
