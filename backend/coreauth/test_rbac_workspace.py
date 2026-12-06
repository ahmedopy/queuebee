
from django.contrib.auth import get_user_model
from django.test import TestCase

from rest_framework.test import APIClient

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions

from businesses.models import Branch, SaaSPlan
from businesses.services import build_business


class RBACWorkspaceTests(TestCase):

    SWITCH = "/api/v1/auth/switch-business/"
    ME = "/api/v1/auth/me/"
    BUSINESS_LIST = "/api/v1/businesses/"
    EFFECTIVE = "/api/v1/permissions/effective/"
    BRANCHES = "/api/v1/branches/"
    ROLES = "/api/v1/roles/"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.user = User.objects.create_user(
            email="owner@workspace.test",
            password="X7!mR4#vK9@pT2",
        )

        cls.other_owner = User.objects.create_user(
            email="other@workspace.test",
            password="G6!rY2#nC8@wM4",
        )

        SaaSPlan.objects.create(
            code="BUSINESS",
            name="Business",
            max_branches=5,
            max_counters=10,
            max_members=15,
        )

        cls.business_a = build_business(
            cls.user,
            name="Business A",
            slug="business-a",
            plan_code="BUSINESS",
        )

        cls.business_b = build_business(
            cls.other_owner,
            name="Business B",
            slug="business-b",
            plan_code="BUSINESS",
        )

        cls.business_c = build_business(
            cls.other_owner,
            name="Business C",
            slug="business-c",
            plan_code="BUSINESS",
        )

        cls.branch_a = Branch.objects.create(
            business=cls.business_a,
            name="Branch A",
            slug="branch-a",
        )

        cls.branch_b = Branch.objects.create(
            business=cls.business_b,
            name="Branch B",
            slug="branch-b",
        )

        cls.branch_b2 = Branch.objects.create(
            business=cls.business_b,
            name="Branch B2",
            slug="branch-b2",
        )

        cls.staff_role = BusinessRole.objects.get(
            business=cls.business_b,
            code="STAFF",
        )

        cls.membership_b = Membership.objects.create(
            user=cls.user,
            business=cls.business_b,
            role="STAFF",
            role_config=cls.staff_role,
            branch=cls.branch_b,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=cls.membership_b,
            branch=cls.branch_b,
        )

    def setUp(self):

        self.client = APIClient()
        self.client.force_login(self.user)

        session = self.client.session
        session["business_id"] = self.business_a.pk
        session.save()

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    def switch(self, business, client=None):

        client = client or self.client

        return client.post(
            self.SWITCH,
            {"business_id": business.pk},
            format="json",
        )

    def effective(self):

        response = self.client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        return response.data

    def branch_ids(self):

        response = self.client.get(self.BRANCHES)

        self.assert_status(response, 200)

        rows = (
            response.data["results"]
            if isinstance(response.data, dict)
            else response.data
        )

        return {row["id"] for row in rows}

    # 01. Same user, independent tenant roles.

    def test_owner_switches_to_staff_without_inheriting_owner_access(self):

        self.assertEqual(
            self.effective()["role_code"],
            "OWNER",
        )

        self.assertEqual(
            self.branch_ids(),
            {self.branch_a.pk},
        )

        response = self.switch(self.business_b)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["role_code"],
            "STAFF",
        )

        self.assertEqual(
            self.client.session["business_id"],
            self.business_b.pk,
        )

        self.assertFalse(
            self.effective()["all_branches"]
        )

        self.assertEqual(
            self.branch_ids(),
            {self.branch_b.pk},
        )

        self.assert_status(
            self.client.get(self.ROLES),
            403,
        )

        self.assert_status(
            self.client.get(
                self.BRANCHES,
                {"business": self.business_a.pk},
            ),
            403,
        )

        response = self.switch(self.business_a)

        self.assert_status(response, 200)

        self.assertEqual(
            self.effective()["role_code"],
            "OWNER",
        )

        self.assertEqual(
            self.branch_ids(),
            {self.branch_a.pk},
        )

    # 02. Unauthorized switch leaves session unchanged.

    def test_foreign_business_switch_rejected(self):

        response = self.switch(self.business_c)

        self.assert_status(response, 403)

        self.assertEqual(
            self.client.session["business_id"],
            self.business_a.pk,
        )

        self.assertEqual(
            self.effective()["role_code"],
            "OWNER",
        )

    # 03. Profile contains additive membership metadata.

    def test_me_preserves_profile_and_exposes_effective_memberships(self):

        response = self.client.get(self.ME)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["email"],
            self.user.email,
        )

        self.assertEqual(
            response.data["business_id"],
            self.business_a.pk,
        )

        memberships = {
            row["business"]: row
            for row in response.data["memberships"]
        }

        self.assertEqual(
            set(memberships),
            {
                self.business_a.pk,
                self.business_b.pk,
            },
        )

        owner = memberships[self.business_a.pk]

        self.assertEqual(owner["role_code"], "OWNER")
        self.assertTrue(owner["all_branches"])
        self.assertIsNone(owner["branch_ids"])

        staff = memberships[self.business_b.pk]

        self.assertEqual(
            staff["role_id"],
            self.staff_role.pk,
        )

        self.assertEqual(
            staff["branch_ids"],
            [self.branch_b.pk],
        )

        self.assertFalse(staff["all_branches"])

        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

    # 04. Custom role and multi-branch scope.

    def test_switch_resolves_actual_custom_role_and_multiple_branches(self):

        role = BusinessRole.objects.create(
            business=self.business_b,
            code="SUPERVISOR",
            name="Supervisor",
            permissions=default_permissions("MANAGER"),
        )

        self.membership_b.role_config = role
        self.membership_b.branch = None
        self.membership_b.save()

        MembershipBranch.objects.create(
            membership=self.membership_b,
            branch=self.branch_b2,
        )

        response = self.switch(self.business_b)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["role_code"],
            "SUPERVISOR",
        )

        self.assertEqual(
            set(response.data["branch_ids"]),
            {
                self.branch_b.pk,
                self.branch_b2.pk,
            },
        )

        response = self.client.get(self.ME)

        self.assert_status(response, 200)

        member = next(
            row
            for row in response.data["memberships"]
            if row["business"] == self.business_b.pk
        )

        self.assertEqual(member["role"], "STAFF")
        self.assertEqual(member["role_code"], "SUPERVISOR")
        self.assertIsNone(member["branch"])

        self.assertEqual(
            self.branch_ids(),
            {self.branch_b.pk, self.branch_b2.pk},
        )

    # 05. Revoked membership cannot switch or access.

    def test_deactivated_membership_revokes_workspace_access(self):

        self.assert_status(
            self.switch(self.business_b),
            200,
        )

        self.membership_b.is_active = False
        self.membership_b.save()

        self.assert_status(
            self.client.get(self.EFFECTIVE),
            403,
        )

        self.assert_status(
            self.client.get(self.BRANCHES),
            403,
        )

        response = self.client.get(self.ME)

        self.assert_status(response, 200)

        self.assertNotIn(
            self.business_b.pk,
            {
                row["business"]
                for row in response.data["memberships"]
            },
        )

        self.assert_status(
            self.switch(self.business_b),
            403,
        )

        self.assert_status(
            self.switch(self.business_a),
            200,
        )

    # 06. No assignment versus explicit all branches.

    def test_switch_does_not_turn_empty_scope_into_all_branches(self):

        MembershipBranch.objects.filter(
            membership=self.membership_b,
        ).delete()

        self.membership_b.branch = None
        self.membership_b.all_branches = False
        self.membership_b.save()

        response = self.switch(self.business_b)

        self.assert_status(response, 200)

        self.assertFalse(
            response.data["all_branches"]
        )

        self.assertEqual(
            response.data["branch_ids"],
            [],
        )

        self.assertEqual(self.branch_ids(), set())

        self.assert_status(
            self.client.get("/api/v1/tickets/"),
            403,
        )

        self.membership_b.all_branches = True
        self.membership_b.save()

        self.assertTrue(
            self.effective()["all_branches"]
        )

        self.assertEqual(
            self.branch_ids(),
            {self.branch_b.pk, self.branch_b2.pk},
        )

    # 07. Recover from missing active business context.

    def test_discover_and_switch_without_selected_business(self):

        session = self.client.session
        session.pop("business_id", None)
        session.save()

        response = self.client.get(self.BUSINESS_LIST)

        self.assert_status(response, 200)

        self.assertEqual(
            {row["id"] for row in response.data},
            {
                self.business_a.pk,
                self.business_b.pk,
            },
        )

        self.assert_status(
            self.switch(self.business_b),
            200,
        )

        self.assertEqual(
            self.client.session["business_id"],
            self.business_b.pk,
        )

    # 08. Temporary password requirement remains strict.

    def test_temporary_password_user_cannot_switch_workspace(self):

        self.user.must_change_password = True
        self.user.save(
            update_fields=["must_change_password"]
        )

        response = self.client.get(self.ME)

        self.assert_status(response, 200)

        self.assertTrue(
            response.data["must_change_password"]
        )

        self.assert_status(
            self.switch(self.business_b),
            403,
        )

        self.assert_status(
            self.client.get(self.BUSINESS_LIST),
            403,
        )

        self.assertEqual(
            self.client.session["business_id"],
            self.business_a.pk,
        )

    # 09. Forged payloads are rejected.

    def test_invalid_switch_payloads_preserve_session(self):

        payloads = (
            {},
            {"business_id": None},
            {"business_id": True},
            {"business_id": 0},
            {"business_id": -1},
            {"business_id": "invalid"},
            {
                "business_id": self.business_b.pk,
                "role": "OWNER",
            },
            {
                "business_id": self.business_b.pk,
                "all_branches": True,
            },
        )

        for payload in payloads:

            with self.subTest(payload=payload):

                response = self.client.post(
                    self.SWITCH,
                    payload,
                    format="json",
                )

                self.assert_status(response, 400)

                self.assertEqual(
                    self.client.session["business_id"],
                    self.business_a.pk,
                )

    # 10. Anonymous requests are denied.

    def test_anonymous_switch_rejected(self):

        anonymous = APIClient()

        self.assert_status(
            self.switch(
                self.business_b,
                client=anonymous,
            ),
            403,
        )

    # 11. Real CSRF enforcement.

    def test_business_switch_requires_csrf(self):

        client = APIClient(
            enforce_csrf_checks=True
        )

        client.force_login(self.user)

        session = client.session
        session["business_id"] = self.business_a.pk
        session.save()

        response = client.get(
            "/api/v1/auth/csrf/"
        )

        self.assert_status(response, 200)

        response = self.switch(
            self.business_b,
            client=client,
        )

        self.assert_status(response, 403)

        self.assertEqual(
            client.session["business_id"],
            self.business_a.pk,
        )

        token = client.cookies["csrftoken"].value

        response = client.post(
            self.SWITCH,
            {"business_id": self.business_b.pk},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assert_status(response, 200)

        self.assertEqual(
            client.session["business_id"],
            self.business_b.pk,
        )

    # 12. Malformed role cannot leak another tenant's data.

    def test_cross_tenant_role_configuration_fails_closed(self):

        foreign_role = BusinessRole.objects.get(
            business=self.business_c,
            code="MANAGER",
        )

        Membership.objects.filter(
            pk=self.membership_b.pk,
        ).update(
            role_config_id=foreign_role.pk,
        )

        self.assert_status(
            self.switch(self.business_b),
            403,
        )

        response = self.client.get(self.ME)

        self.assert_status(response, 200)

        self.assertNotIn(
            self.business_b.pk,
            {
                row["business"]
                for row in response.data["memberships"]
            },
        )

        self.assertEqual(
            self.client.session["business_id"],
            self.business_a.pk,
        )
