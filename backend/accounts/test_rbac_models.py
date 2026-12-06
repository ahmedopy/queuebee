
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from businesses.models import (
    Business,
    Branch,
    SaaSPlan,
)

from businesses.services import build_business

from .models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from .rbac_defaults import default_permissions
from .rbac_services import seed_system_roles


class RBACModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="owner@rbac.test",
            password="X7!mR4#vK9@pT2",
        )

        cls.other_owner = User.objects.create_user(
            email="other@rbac.test",
            password="G6!rY2#nC8@wM4",
        )

        cls.member_user = User.objects.create_user(
            email="member@rbac.test",
            password="K9#uE4@bR6!xA3",
        )

        SaaSPlan.objects.create(
            code="BUSINESS",
            name="Business",
            max_branches=3,
            max_counters=10,
            max_members=15,
        )

        cls.business = build_business(
            cls.owner,
            name="Business A",
            slug="business-a",
            plan_code="BUSINESS",
        )

        cls.other_business = build_business(
            cls.other_owner,
            name="Business B",
            slug="business-b",
            plan_code="BUSINESS",
        )

        cls.north = Branch.objects.create(
            business=cls.business,
            name="North",
            slug="north",
        )

        cls.south = Branch.objects.create(
            business=cls.business,
            name="South",
            slug="south",
        )

        cls.foreign_branch = Branch.objects.create(
            business=cls.other_business,
            name="Foreign",
            slug="foreign",
        )

        cls.custom_role = BusinessRole.objects.create(
            business=cls.business,
            code="SUPERVISOR",
            name="Supervisor",
            permissions=default_permissions("MANAGER"),
        )

    def get_role(self, code):
        return BusinessRole.objects.get(
            business=self.business,
            code=code,
        )

    def create_member(
        self,
        code="STAFF",
        all_branches=False,
    ):
        role = self.get_role(code)

        legacy_role = (
            code
            if code in ("MANAGER", "STAFF")
            else "STAFF"
        )

        return Membership.objects.create(
            user=self.member_user,
            business=self.business,
            role=legacy_role,
            role_config=role,
            all_branches=all_branches,
        )

    def test_system_roles_seeded_for_new_business(self):

        for business in (
            self.business,
            self.other_business,
        ):
            codes = set(
                BusinessRole.objects.filter(
                    business=business,
                    is_system=True,
                ).values_list("code", flat=True)
            )

            self.assertEqual(
                codes,
                {"MANAGER", "STAFF"},
            )

    def test_owner_membership_protected(self):

        member = Membership.objects.get(
            user=self.owner,
            business=self.business,
        )

        self.assertEqual(member.role, "OWNER")
        self.assertIsNone(member.role_config_id)
        self.assertIsNone(member.branch_id)
        self.assertTrue(member.all_branches)

        member.role_config = self.custom_role

        with self.assertRaises(ValidationError):
            member.save()

    def test_permission_changes_are_tenant_specific(self):

        role_a = self.get_role("MANAGER")

        role_b = BusinessRole.objects.get(
            business=self.other_business,
            code="MANAGER",
        )

        role_a.permissions["reports"]["view"] = False
        role_a.save()

        role_b.refresh_from_db()

        self.assertFalse(
            role_a.permissions["reports"]["view"]
        )

        self.assertTrue(
            role_b.permissions["reports"]["view"]
        )

    def test_seeding_does_not_overwrite_saved_permissions(self):

        role = self.get_role("MANAGER")

        role.permissions["reports"]["view"] = False
        role.save()

        seed_system_roles(self.business)

        role.refresh_from_db()

        self.assertFalse(
            role.permissions["reports"]["view"]
        )

    def test_custom_role_supports_multiple_branches(self):

        member = self.create_member("SUPERVISOR")

        MembershipBranch.objects.create(
            membership=member,
            branch=self.north,
        )

        MembershipBranch.objects.create(
            membership=member,
            branch=self.south,
        )

        self.assertEqual(
            member.role_code,
            "SUPERVISOR",
        )

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk", flat=True
                )
            ),
            {self.north.pk, self.south.pk},
        )

        self.assertFalse(member.all_branches)

    def test_unassigned_non_owner_has_empty_scope(self):

        member = self.create_member()

        for code in (
            "MANAGER", "STAFF", "SUPERVISOR"
        ):
            with self.subTest(role=code):

                member.role_config = self.get_role(code)

                member.role = (
                    code
                    if code in ("MANAGER", "STAFF")
                    else "STAFF"
                )

                member.save()

                self.assertIsNone(member.branch_id)
                self.assertFalse(member.all_branches)

                self.assertFalse(
                    member.allowed_branches.exists()
                )

    def test_every_non_owner_role_supports_all_branches(self):

        member = self.create_member(
            all_branches=True,
        )

        for code in (
            "MANAGER", "STAFF", "SUPERVISOR"
        ):
            with self.subTest(role=code):

                member.role_config = self.get_role(code)

                member.role = (
                    code
                    if code in ("MANAGER", "STAFF")
                    else "STAFF"
                )

                member.save()

                self.assertTrue(member.all_branches)
                self.assertIsNone(member.branch_id)

    def test_cross_tenant_role_assignment_rejected(self):

        foreign_role = BusinessRole.objects.get(
            business=self.other_business,
            code="STAFF",
        )

        with self.assertRaises(ValidationError):

            Membership.objects.create(
                user=self.member_user,
                business=self.business,
                role="STAFF",
                role_config=foreign_role,
            )

    def test_cross_tenant_branch_assignment_rejected(self):

        member = self.create_member()

        with self.assertRaises(ValidationError):

            MembershipBranch.objects.create(
                membership=member,
                branch=self.foreign_branch,
            )

    def test_duplicate_branch_assignment_rejected(self):

        member = self.create_member()

        MembershipBranch.objects.create(
            membership=member,
            branch=self.north,
        )

        with self.assertRaises(ValidationError):

            MembershipBranch.objects.create(
                membership=member,
                branch=self.north,
            )

    def test_invalid_permission_matrix_rejected(self):

        permissions = default_permissions("STAFF")

        permissions["services"] = {
            "view": False,
            "edit": False,
            "delete": True,
        }

        with self.assertRaises(ValidationError):

            BusinessRole.objects.create(
                business=self.business,
                code="INVALID_ROLE",
                name="Invalid Role",
                permissions=permissions,
            )

    def test_non_boolean_permission_rejected(self):

        permissions = default_permissions("STAFF")

        permissions["queue"]["edit"] = "true"

        with self.assertRaises(ValidationError):

            BusinessRole.objects.create(
                business=self.business,
                code="INVALID_BOOLEAN",
                name="Invalid Boolean",
                permissions=permissions,
            )

    def test_owner_role_cannot_be_created(self):

        with self.assertRaises(ValidationError):

            BusinessRole.objects.create(
                business=self.business,
                code="OWNER",
                name="Owner",
                permissions=default_permissions("OWNER"),
            )

    def test_role_code_cannot_be_changed(self):

        role = self.custom_role

        role.code = "CHANGED_CODE"

        with self.assertRaises(ValidationError):
            role.save()

        role.refresh_from_db()

        self.assertEqual(
            role.code,
            "SUPERVISOR",
        )

    def test_role_cannot_be_moved_to_another_tenant(self):

        role = self.custom_role

        role.business = self.other_business

        with self.assertRaises(ValidationError):
            role.save()

    def test_all_branch_and_single_branch_conflict(self):

        member = self.create_member(
            all_branches=True
        )

        member.branch = self.north

        with self.assertRaises(ValidationError):
            member.save()
