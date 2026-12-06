
from django.contrib.auth import get_user_model
from django.test import TestCase

from rest_framework.test import APIClient

from businesses.models import Branch, SaaSPlan
from businesses.services import build_business

from .models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from .rbac_defaults import (
    default_permissions,
    empty_permissions,
)


class RBACMembershipAPITests(TestCase):

    URL = "/api/v1/memberships/"
    EFFECTIVE = "/api/v1/permissions/effective/"

    TEMP_PASSWORD = "X7!mR4#vK9@pT2"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="owner@members.test",
            password="G6!rY2#nC8@wM4",
        )

        cls.other_owner = User.objects.create_user(
            email="other@members.test",
            password="K9#uE4@bR6!xA3",
        )

        cls.plan = SaaSPlan.objects.create(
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

        cls.east = Branch.objects.create(
            business=cls.business,
            name="East",
            slug="east",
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

        cls.owner_member = Membership.objects.get(
            business=cls.business,
            user=cls.owner,
        )

    def setUp(self):

        self.owner_client = self.client_for(
            self.owner,
            self.business,
        )

    def client_for(
        self,
        user,
        business,
        enforce_csrf=False,
    ):

        client = APIClient(
            enforce_csrf_checks=enforce_csrf,
        )

        client.force_login(user)

        session = client.session
        session["business_id"] = business.pk
        session.save()

        return client

    def get_role(self, code, business=None):

        return BusinessRole.objects.get(
            business=business or self.business,
            code=code,
        )

    def member_url(self, member):

        member_id = getattr(
            member, "pk", member
        )

        return f"{self.URL}{member_id}/"

    def payload(
        self,
        code="STAFF",
        email="new@members.test",
        all_branches=False,
        branch_ids=None,
    ):

        role = self.get_role(code)

        return {
            "email": email,
            "temporary_password": self.TEMP_PASSWORD,
            "role": code,
            "role_id": role.pk,
            "all_branches": all_branches,
            "branch_ids": (
                branch_ids
                if branch_ids is not None
                else []
            ),
        }

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    def create_member(self, **kwargs):

        response = self.owner_client.post(
            self.URL,
            self.payload(**kwargs),
            format="json",
        )

        self.assert_status(response, 201)

        return Membership.objects.get(
            pk=response.data["id"],
        )

    def member_client(self, member):

        # Most tests concern workspace authorization,
        # not the mandatory first-login password form.
        member.user.must_change_password = False

        member.user.save(
            update_fields=["must_change_password"],
        )

        return self.client_for(
            member.user,
            member.business,
        )

    def assert_scope(
        self,
        member,
        all_branches,
        branch_ids,
    ):

        member.refresh_from_db()

        self.assertEqual(
            member.all_branches,
            all_branches,
        )

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk", flat=True
                )
            ),
            set(branch_ids),
        )

        expected_legacy_branch = (
            branch_ids[0]
            if (
                not all_branches
                and len(branch_ids) == 1
            )
            else None
        )

        self.assertEqual(
            member.branch_id,
            expected_legacy_branch,
        )

    # -----------------------------------------------------
    # Creation and assignment
    # -----------------------------------------------------

    def test_create_custom_role_member_with_multiple_branches(self):

        response = self.owner_client.post(
            self.URL,
            self.payload(
                code="SUPERVISOR",
                branch_ids=[
                    self.north.pk,
                    self.south.pk,
                ],
            ),
            format="json",
        )

        self.assert_status(response, 201)

        data = response.data

        self.assertEqual(data["role"], "STAFF")
        self.assertEqual(data["role_code"], "SUPERVISOR")
        self.assertEqual(data["role_name"], "Supervisor")

        self.assertEqual(
            data["role_id"],
            self.custom_role.pk,
        )

        self.assertEqual(
            data["business"],
            self.business.pk,
        )

        self.assertIsNone(data["branch"])

        self.assertEqual(
            set(data["branch_ids"]),
            {self.north.pk, self.south.pk},
        )

        member = Membership.objects.get(
            pk=data["id"],
        )

        self.assertTrue(
            member.user.must_change_password
        )

        self.assertTrue(
            member.user.check_password(
                self.TEMP_PASSWORD
            )
        )

        self.assertNotEqual(
            member.user.password,
            self.TEMP_PASSWORD,
        )

        self.assert_scope(
            member,
            False,
            [self.north.pk, self.south.pk],
        )

        self.assertNotIn(
            "temporary_password",
            data,
        )

    def test_every_role_supports_unassigned_and_all_branches(self):

        for code in (
            "MANAGER",
            "STAFF",
            "SUPERVISOR",
        ):

            with self.subTest(role=code):

                unassigned = self.create_member(
                    code=code,
                    email=f"{code.lower()}-empty@members.test",
                )

                self.assert_scope(
                    unassigned,
                    False,
                    [],
                )

                assigned = self.create_member(
                    code=code,
                    email=f"{code.lower()}-all@members.test",
                    all_branches=True,
                )

                self.assert_scope(
                    assigned,
                    True,
                    [],
                )

                response = self.member_client(
                    unassigned
                ).get(self.EFFECTIVE)

                self.assert_status(response, 200)

                self.assertFalse(
                    response.data["all_branches"]
                )

                self.assertEqual(
                    response.data["branch_ids"],
                    [],
                )

                response = self.member_client(
                    assigned
                ).get(self.EFFECTIVE)

                self.assert_status(response, 200)

                self.assertTrue(
                    response.data["all_branches"]
                )

                self.assertIsNone(
                    response.data["branch_ids"]
                )

    def test_legacy_single_branch_and_null_assignment(self):

        for code in ("MANAGER", "STAFF"):

            with self.subTest(role=code):

                response = self.owner_client.post(
                    self.URL,
                    {
                        "email": f"{code.lower()}@legacy.test",
                        "temporary_password": self.TEMP_PASSWORD,
                        "role": code,
                        "branch": self.north.pk,
                    },
                    format="json",
                )

                self.assert_status(response, 201)

                member = Membership.objects.get(
                    pk=response.data["id"],
                )

                self.assert_scope(
                    member,
                    False,
                    [self.north.pk],
                )

                response = self.owner_client.patch(
                    self.member_url(member),
                    {"branch": None},
                    format="json",
                )

                self.assert_status(response, 200)

                self.assert_scope(
                    member,
                    False,
                    [],
                )

    # -----------------------------------------------------
    # Scope and role changes
    # -----------------------------------------------------

    def test_update_branch_scope_without_recreating_account(self):

        member = self.create_member(
            branch_ids=[self.north.pk],
        )

        original_user_id = member.user_id

        original_role_id = member.role_config_id

        cases = (
            (
                {
                    "all_branches": False,
                    "branch_ids": [
                        self.north.pk,
                        self.south.pk,
                    ],
                },
                False,
                [self.north.pk, self.south.pk],
            ),
            (
                {
                    "all_branches": True,
                    "branch_ids": [],
                },
                True,
                [],
            ),
            (
                {
                    "all_branches": False,
                    "branch_ids": [],
                },
                False,
                [],
            ),
            (
                {
                    "all_branches": False,
                    "branch_ids": [self.east.pk],
                },
                False,
                [self.east.pk],
            ),
        )

        for payload, all_branches, branch_ids in cases:

            with self.subTest(payload=payload):

                response = self.owner_client.patch(
                    self.member_url(member),
                    payload,
                    format="json",
                )

                self.assert_status(response, 200)

                self.assert_scope(
                    member,
                    all_branches,
                    branch_ids,
                )

                self.assertEqual(
                    member.user_id,
                    original_user_id,
                )

                self.assertEqual(
                    member.role_config_id,
                    original_role_id,
                )

    def test_role_change_preserves_existing_branch_assignments(self):

        member = self.create_member(
            branch_ids=[
                self.north.pk,
                self.south.pk,
            ],
        )

        response = self.owner_client.patch(
            self.member_url(member),
            {
                "role_id": self.custom_role.pk,
                "role": "SUPERVISOR",
            },
            format="json",
        )

        self.assert_status(response, 200)

        self.assert_scope(
            member,
            False,
            [self.north.pk, self.south.pk],
        )

        self.assertEqual(
            member.role_config_id,
            self.custom_role.pk,
        )

        self.assertEqual(
            member.role_code,
            "SUPERVISOR",
        )

    def test_assignment_changes_apply_without_relogin(self):

        member = self.create_member(
            code="MANAGER",
            branch_ids=[self.north.pk],
        )

        client = self.member_client(member)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["branch_ids"],
            [self.north.pk],
        )

        response = self.owner_client.patch(
            self.member_url(member),
            {
                "role_id": self.custom_role.pk,
                "all_branches": False,
                "branch_ids": [self.south.pk],
            },
            format="json",
        )

        self.assert_status(response, 200)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["role_code"],
            "SUPERVISOR",
        )

        self.assertEqual(
            response.data["branch_ids"],
            [self.south.pk],
        )

        response = self.owner_client.patch(
            self.member_url(member),
            {
                "all_branches": False,
                "branch_ids": [],
            },
            format="json",
        )

        self.assert_status(response, 200)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["branch_ids"],
            [],
        )

    # -----------------------------------------------------
    # Tenant isolation and invalid assignments
    # -----------------------------------------------------

    def test_cross_tenant_role_and_branch_creation_rejected(self):

        User = get_user_model()

        initial_users = User.objects.count()

        initial_members = Membership.objects.count()

        initial_assignments = MembershipBranch.objects.count()

        foreign_role = self.get_role(
            "MANAGER",
            business=self.other_business,
        )

        payloads = (
            {
                **self.payload(),
                "role_id": foreign_role.pk,
            },
            self.payload(
                branch_ids=[
                    self.north.pk,
                    self.foreign_branch.pk,
                ],
            ),
        )

        for payload in payloads:

            response = self.owner_client.post(
                self.URL,
                payload,
                format="json",
            )

            self.assert_status(response, 400)

        self.assertEqual(
            User.objects.count(),
            initial_users,
        )

        self.assertEqual(
            Membership.objects.count(),
            initial_members,
        )

        self.assertEqual(
            MembershipBranch.objects.count(),
            initial_assignments,
        )

    def test_invalid_patch_preserves_original_assignments(self):

        member = self.create_member(
            branch_ids=[self.north.pk],
        )

        original_role_id = member.role_config_id

        foreign_role = self.get_role(
            "STAFF",
            business=self.other_business,
        )

        payloads = (
            {
                "role_id": foreign_role.pk,
                "branch_ids": [self.south.pk],
            },
            {
                "role_id": self.custom_role.pk,
                "branch_ids": [
                    self.south.pk,
                    self.foreign_branch.pk,
                ],
            },
        )

        for payload in payloads:

            response = self.owner_client.patch(
                self.member_url(member),
                payload,
                format="json",
            )

            self.assert_status(response, 400)

            self.assert_scope(
                member,
                False,
                [self.north.pk],
            )

            self.assertEqual(
                member.role_config_id,
                original_role_id,
            )

    def test_invalid_scope_and_forged_fields_rejected(self):

        initial_members = Membership.objects.count()

        self.east.is_active = False

        self.east.save(
            update_fields=["is_active"],
        )

        payloads = (
            self.payload(
                branch_ids=[
                    self.north.pk,
                    self.north.pk,
                ],
            ),
            self.payload(
                all_branches=True,
                branch_ids=[self.north.pk],
            ),
            self.payload(
                branch_ids=[self.east.pk],
            ),
            self.payload(
                branch_ids=[999999999],
            ),
            {
                **self.payload(),
                "all_branches": "true",
            },
            {
                **self.payload(),
                "branch": self.north.pk,
            },
            {
                **self.payload(),
                "business": self.other_business.pk,
            },
            {
                **self.payload(),
                "user": self.other_owner.pk,
            },
            {
                **self.payload(),
                "role": "OWNER",
            },
            {
                **self.payload(),
                "role_id": None,
                "role": "SUPERVISOR",
            },
        )

        for payload in payloads:

            with self.subTest(payload=payload):

                response = self.owner_client.post(
                    self.URL,
                    payload,
                    format="json",
                )

                self.assert_status(response, 400)

        self.assertEqual(
            Membership.objects.count(),
            initial_members,
        )

    def test_foreign_membership_cannot_be_modified(self):

        other_member = Membership.objects.get(
            business=self.other_business,
            user=self.other_owner,
        )

        response = self.owner_client.patch(
            self.member_url(other_member),
            {"is_active": False},
            format="json",
        )

        self.assert_status(response, 404)

        response = self.owner_client.delete(
            self.member_url(other_member),
        )

        self.assert_status(response, 404)

        response = self.owner_client.get(
            self.URL,
            {"business": self.other_business.pk},
        )

        self.assert_status(response, 403)

        other_member.refresh_from_db()

        self.assertTrue(other_member.is_active)

    # -----------------------------------------------------
    # Protected owner and delegated team permissions
    # -----------------------------------------------------

    def test_owner_membership_cannot_be_downgraded_or_removed(self):

        for payload in (
            {"role": "STAFF"},
            {"role_id": self.custom_role.pk},
            {"is_active": False},
            {"all_branches": False},
            {"branch_ids": [self.north.pk]},
        ):

            response = self.owner_client.patch(
                self.member_url(self.owner_member),
                payload,
                format="json",
            )

            self.assert_status(response, 403)

        response = self.owner_client.delete(
            self.member_url(self.owner_member),
        )

        self.assert_status(response, 403)

        self.owner_member.refresh_from_db()

        self.assertEqual(
            self.owner_member.role,
            "OWNER",
        )

        self.assertTrue(
            self.owner_member.is_active
        )

        self.assertTrue(
            self.owner_member.all_branches
        )

    def test_non_owner_cannot_manage_members_even_with_team_flags(self):

        self.custom_role.permissions = (
            default_permissions("OWNER")
        )

        self.custom_role.save()

        member = self.create_member(
            code="SUPERVISOR",
            all_branches=True,
        )

        client = self.member_client(member)

        response = client.get(self.URL)

        self.assert_status(response, 200)

        self.assertTrue(
            all(
                row["business"] == self.business.pk
                for row in response.data
            )
        )

        initial_count = Membership.objects.count()

        responses = (
            client.post(
                self.URL,
                self.payload(
                    email="forged@members.test"
                ),
                format="json",
            ),
            client.patch(
                self.member_url(member),
                {"role": "MANAGER"},
                format="json",
            ),
            client.patch(
                self.member_url(member),
                {"all_branches": False},
                format="json",
            ),
            client.delete(
                self.member_url(member),
            ),
        )

        for response in responses:

            self.assert_status(response, 403)

        member.refresh_from_db()

        self.assertTrue(member.is_active)

        self.assertEqual(
            member.role_config_id,
            self.custom_role.pk,
        )

        self.assertEqual(
            Membership.objects.count(),
            initial_count,
        )

    def test_team_list_requires_view_permission(self):

        member = self.create_member(
            branch_ids=[self.north.pk],
        )

        client = self.member_client(member)

        response = client.get(self.URL)

        self.assert_status(response, 403)

        role = self.get_role("STAFF")

        role.permissions["team"]["view"] = True

        role.save()

        response = client.get(self.URL)

        self.assert_status(response, 200)

        self.assertEqual(
            {
                row["business"]
                for row in response.data
            },
            {self.business.pk},
        )

        role.permissions["team"]["view"] = False

        role.save()

        response = client.get(self.URL)

        self.assert_status(response, 403)

    # -----------------------------------------------------
    # Subscription, lifecycle and account security
    # -----------------------------------------------------

    def test_member_quota_on_creation_and_reactivation(self):

        self.plan.max_members = 2

        self.plan.save(
            update_fields=["max_members"],
        )

        first = self.create_member(
            email="first@members.test",
        )

        response = self.owner_client.post(
            self.URL,
            self.payload(
                email="blocked@members.test",
            ),
            format="json",
        )

        self.assert_status(response, 409)

        self.assertEqual(
            response.data["code"],
            "MEMBER_LIMIT",
        )

        response = self.owner_client.delete(
            self.member_url(first),
        )

        self.assert_status(response, 204)

        self.create_member(
            email="second@members.test",
        )

        response = self.owner_client.patch(
            self.member_url(first),
            {"is_active": True},
            format="json",
        )

        self.assert_status(response, 409)

        self.assertEqual(
            response.data["code"],
            "MEMBER_LIMIT",
        )

        first.refresh_from_db()

        self.assertFalse(first.is_active)

    def test_deactivation_preserves_account_and_revokes_access(self):

        member = self.create_member(
            code="SUPERVISOR",
            branch_ids=[
                self.north.pk,
                self.south.pk,
            ],
        )

        client = self.member_client(member)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        user_id = member.user_id

        response = self.owner_client.delete(
            self.member_url(member),
        )

        self.assert_status(response, 204)

        member.refresh_from_db()

        self.assertFalse(member.is_active)

        self.assertTrue(
            get_user_model().objects.filter(
                pk=user_id,
            ).exists()
        )

        self.assert_scope(
            member,
            False,
            [self.north.pk, self.south.pk],
        )

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 403)

        response = self.owner_client.patch(
            self.member_url(member),
            {"is_active": True},
            format="json",
        )

        self.assert_status(response, 200)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

    def test_duplicate_email_and_weak_password_rejected(self):

        User = get_user_model()

        self.create_member(
            email="existing@members.test",
        )

        initial_users = User.objects.count()

        response = self.owner_client.post(
            self.URL,
            self.payload(
                email="EXISTING@members.test",
            ),
            format="json",
        )

        self.assert_status(response, 409)

        self.assertEqual(
            response.data["code"],
            "EMAIL_EXISTS",
        )

        response = self.owner_client.post(
            self.URL,
            {
                **self.payload(
                    email="weak@members.test"
                ),
                "temporary_password": "12345678",
            },
            format="json",
        )

        self.assert_status(response, 400)

        self.assertEqual(
            User.objects.count(),
            initial_users,
        )

    def test_created_account_requires_first_login_password_change(self):

        member = self.create_member(
            branch_ids=[self.north.pk],
        )

        client = APIClient()

        response = client.post(
            "/api/v1/auth/login/",
            {
                "email": member.user.email,
                "password": self.TEMP_PASSWORD,
                "business_code": self.business.business_code,
            },
            format="json",
        )

        self.assert_status(response, 200)

        self.assertTrue(
            response.data["must_change_password"]
        )

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 403)

        response = client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": self.TEMP_PASSWORD,
                "new_password": "N8@zF3!qL6#hW5",
            },
            format="json",
        )

        self.assert_status(response, 200)

        response = client.get(self.EFFECTIVE)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["branch_ids"],
            [self.north.pk],
        )

    def test_membership_mutations_require_csrf(self):

        client = self.client_for(
            self.owner,
            self.business,
            enforce_csrf=True,
        )

        response = client.get(
            "/api/v1/auth/csrf/"
        )

        self.assert_status(response, 200)

        initial_count = Membership.objects.count()

        response = client.post(
            self.URL,
            self.payload(),
            format="json",
        )

        self.assert_status(response, 403)

        self.assertEqual(
            Membership.objects.count(),
            initial_count,
        )

        token = client.cookies["csrftoken"].value

        response = client.post(
            self.URL,
            self.payload(),
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assert_status(response, 201)

        member_id = response.data["id"]

        response = client.patch(
            self.member_url(member_id),
            {"is_active": False},
            format="json",
        )

        self.assert_status(response, 403)

        response = client.delete(
            self.member_url(member_id),
        )

        self.assert_status(response, 403)

        self.assertTrue(
            Membership.objects.get(
                pk=member_id,
            ).is_active
        )
