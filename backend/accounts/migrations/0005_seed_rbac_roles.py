
from django.db import migrations


PAGES = (
    "overview",
    "queue",
    "branches",
    "services",
    "counters",
    "team",
    "reports",
    "plan",
    "setup",
)

ACTIONS = ("view", "edit", "delete")


# Frozen migration defaults.
PRESETS = {
    "MANAGER": {
        "overview": ("view",),
        "queue": ("view", "edit"),
        "branches": ("view",),
        "services": ("view", "edit"),
        "counters": ("view", "edit"),
        "reports": ("view",),
    },
    "STAFF": {
        "overview": ("view",),
        "queue": ("view", "edit"),
        "counters": ("view", "edit"),
    },
}


def permissions_for(code):
    preset = PRESETS[code]

    return {
        page: {
            action: action in preset.get(page, ())
            for action in ACTIONS
        }
        for page in PAGES
    }


def seed_rbac_roles(apps, schema_editor):

    Business = apps.get_model(
        "businesses", "Business"
    )

    Branch = apps.get_model(
        "businesses", "Branch"
    )

    BusinessRole = apps.get_model(
        "accounts", "BusinessRole"
    )

    Membership = apps.get_model(
        "accounts", "Membership"
    )

    MembershipBranch = apps.get_model(
        "accounts", "MembershipBranch"
    )

    db = schema_editor.connection.alias

    branch_business = dict(
        Branch.objects.using(db).values_list(
            "id", "business_id"
        )
    )

    # Validate historical records before migration.
    for member in (
        Membership.objects.using(db).all().iterator()
    ):
        if member.role not in (
            "OWNER", "MANAGER", "STAFF"
        ):
            raise RuntimeError(
                f"Invalid legacy role: membership {member.pk}"
            )

        if member.branch_id is not None:
            if (
                branch_business.get(member.branch_id)
                != member.business_id
            ):
                raise RuntimeError(
                    "Cross-tenant branch assignment: "
                    f"membership {member.pk}"
                )

        if (
            member.role == "OWNER"
            and member.branch_id is not None
        ):
            raise RuntimeError(
                f"Invalid OWNER branch: membership {member.pk}"
            )

    seeded_roles = {}

    created_count = 0
    migrated_count = 0
    unassigned_count = 0

    # Create independent system roles for every tenant.
    for business_id in (
        Business.objects.using(db)
        .values_list("id", flat=True)
        .iterator()
    ):
        for code, name in (
            ("MANAGER", "Manager"),
            ("STAFF", "Staff"),
        ):
            role, created = (
                BusinessRole.objects.using(db)
                .get_or_create(
                    business_id=business_id,
                    code=code,
                    defaults={
                        "name": name,
                        "permissions": permissions_for(code),
                        "is_system": True,
                    },
                )
            )

            seeded_roles[
                (business_id, code)
            ] = role.pk

            if created:
                created_count += 1

    # Convert memberships without deleting records.
    for member in (
        Membership.objects.using(db).all().iterator()
    ):
        if member.role == "OWNER":

            Membership.objects.using(db).filter(
                pk=member.pk
            ).update(
                role_config_id=None,
                all_branches=True,
            )

        else:

            role_id = seeded_roles[
                (member.business_id, member.role)
            ]

            Membership.objects.using(db).filter(
                pk=member.pk
            ).update(
                role_config_id=role_id,
                all_branches=False,
            )

            if member.branch_id is not None:

                MembershipBranch.objects.using(db).get_or_create(
                    membership_id=member.pk,
                    branch_id=member.branch_id,
                )

            else:
                # Strict policy:
                # NULL does not grant all-branch access.
                unassigned_count += 1

        migrated_count += 1

    print(
        "\nQueueBee RBAC migration completed:"
        f"\n  System roles created: {created_count}"
        f"\n  Memberships migrated: {migrated_count}"
        f"\n  Unassigned non-owners: {unassigned_count}"
    )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_rbac_models"),
    ]

    operations = [
        migrations.RunPython(seed_rbac_roles),
    ]
