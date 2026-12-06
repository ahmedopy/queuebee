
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


class RBACRolesAPITests(TestCase):

    ROLES_URL = "/api/v1/roles/"
    EFFECTIVE_URL = "/api/v1/permissions/effective/"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="owner@roles.test",
            password="X7!mR4#vK9@pT2",
        )

        cls.other_owner = User.objects.create_user(
            email="other@roles.test",
            password="G6!rY2#nC8@wM4",
        )

        cls.member_user = User.objects.create_user(
            email="member@roles.test",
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

    def role_url(self, role):

        role_id = getattr(role, "pk", role)

        return f"{self.ROLES_URL}{role_id}/"

    def role_payload(self, name="Receptionist"):

        return {
            "name": name,
            "permissions": default_permissions("STAFF"),
        }

    def create_member(
        self,
        code="STAFF",
        all_branches=False,
        branches=(),
    ):

        member = Membership.objects.create(
            user=self.member_user,
            business=self.business,
            role=(
                code
                if code in ("MANAGER", "STAFF")
                else "STAFF"
            ),
            role_config=self.get_role(code),
            all_branches=all_branches,
            branch=(
                branches[0]
                if len(branches) == 1
                else None
            ),
        )

        for branch in branches:

            MembershipBranch.objects.create(
                membership=member,
                branch=branch,
            )

        return member

    def member_client(self):

        return self.client_for(
            self.member_user,
            self.business,
        )

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    # -----------------------------------------------------
    # Role list and creation
    # -----------------------------------------------------

    def test_owner_lists_only_own_business_roles(self):

        response = self.owner_client.get(
            self.ROLES_URL,
            {"business": self.business.pk},
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["count"],
            3,
        )

        rows = response.data["results"]

        self.assertEqual(
            {row["code"] for row in rows},
            {"MANAGER", "STAFF", "SUPERVISOR"},
        )

        for row in rows:

            self.assertEqual(
                row["business"],
                self.business.pk,
            )

            self.assertEqual(
                len(row["permissions"]),
                9,
            )

    def test_owner_creates_custom_role(self):

        response = self.owner_client.post(
            self.ROLES_URL,
            self.role_payload("Branch Supervisor"),
            format="json",
        )

        self.assert_status(response, 201)

        self.assertEqual(
            response.data["code"],
            "BRANCH_SUPERVISOR",
        )

        self.assertFalse(
            response.data["is_system"]
        )

        role = BusinessRole.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            role.business_id,
            self.business.pk,
        )

        self.assertEqual(
            role.permissions,
            default_permissions("STAFF"),
        )

    def test_role_code_collision_is_tenant_specific(self):

        for expected in (
            "RECEPTIONIST",
            "RECEPTIONIST_2",
        ):

            response = self.owner_client.post(
                self.ROLES_URL,
                self.role_payload(),
                format="json",
            )

            self.assert_status(response, 201)

            self.assertEqual(
                response.data["code"],
                expected,
            )

        other_client = self.client_for(
            self.other_owner,
            self.other_business,
        )

        response = other_client.post(
            self.ROLES_URL,
            self.role_payload(),
            format="json",
        )

        self.assert_status(response, 201)

        self.assertEqual(
            response.data["code"],
            "RECEPTIONIST",
        )

    # -----------------------------------------------------
    # Role updates
    # -----------------------------------------------------

    def test_role_rename_preserves_immutable_code(self):

        response = self.owner_client.patch(
            self.role_url(self.custom_role),
            {"name": "Senior Supervisor"},
            format="json",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["code"],
            "SUPERVISOR",
        )

        self.custom_role.refresh_from_db()

        self.assertEqual(
            self.custom_role.name,
            "Senior Supervisor",
        )

    def test_owner_can_edit_system_role_permissions(self):

        role = self.get_role("MANAGER")

        permissions = default_permissions("MANAGER")
        permissions["reports"]["view"] = False

        response = self.owner_client.patch(
            self.role_url(role),
            {"permissions": permissions},
            format="json",
        )

        self.assert_status(response, 200)

        role.refresh_from_db()

        self.assertFalse(
            role.permissions["reports"]["view"]
        )

        self.assertTrue(role.is_system)

        foreign_role = self.get_role(
            "MANAGER",
            business=self.other_business,
        )

        self.assertTrue(
            foreign_role.permissions["reports"]["view"]
        )

    # -----------------------------------------------------
    # Role deletion
    # -----------------------------------------------------

    def test_owner_can_delete_unassigned_custom_role(self):

        role_id = self.custom_role.pk

        response = self.owner_client.delete(
            self.role_url(role_id),
        )

        self.assert_status(response, 204)

        self.assertFalse(
            BusinessRole.objects.filter(
                pk=role_id,
            ).exists()
        )

    def test_assigned_role_cannot_be_deleted(self):

        member = self.create_member(
            code="SUPERVISOR",
            branches=(self.north,),
        )

        for active in (True, False):

            with self.subTest(active=active):

                member.is_active = active
                member.save()

                response = self.owner_client.delete(
                    self.role_url(self.custom_role),
                )

                self.assert_status(response, 409)

                self.assertEqual(
                    response.data["code"],
                    "ROLE_IN_USE",
                )

        self.assertTrue(
            BusinessRole.objects.filter(
                pk=self.custom_role.pk,
            ).exists()
        )

    def test_system_roles_cannot_be_deleted(self):

        for code in ("MANAGER", "STAFF"):

            with self.subTest(role=code):

                role = self.get_role(code)

                response = self.owner_client.delete(
                    self.role_url(role),
                )

                self.assert_status(response, 409)

                self.assertEqual(
                    response.data["code"],
                    "SYSTEM_ROLE_PROTECTED",
                )

                self.assertTrue(
                    BusinessRole.objects.filter(
                        pk=role.pk,
                    ).exists()
                )

    # -----------------------------------------------------
    # Owner and tenant boundaries
    # -----------------------------------------------------

    def test_non_owner_cannot_access_role_crud(self):

        member = self.create_member(
            all_branches=True,
        )

        client = self.member_client()

        # Even full saved team permissions cannot
        # grant role-management privileges.
        self.custom_role.permissions = (
            default_permissions("OWNER")
        )

        self.custom_role.save()

        initial_count = BusinessRole.objects.count()

        for code in (
            "MANAGER",
            "STAFF",
            "SUPERVISOR",
        ):

            with self.subTest(role=code):

                member.role_config = self.get_role(code)

                member.role = (
                    code
                    if code in ("MANAGER", "STAFF")
                    else "STAFF"
                )

                member.save()

                responses = (
                    client.get(self.ROLES_URL),

                    client.post(
                        self.ROLES_URL,
                        self.role_payload(),
                        format="json",
                    ),

                    client.get(
                        self.role_url(self.custom_role),
                    ),

                    client.patch(
                        self.role_url(self.custom_role),
                        {"name": "Unauthorized"},
                        format="json",
                    ),

                    client.delete(
                        self.role_url(self.custom_role),
                    ),
                )

                for response in responses:

                    self.assert_status(response, 403)

        self.assertEqual(
            BusinessRole.objects.count(),
            initial_count,
        )

        self.custom_role.refresh_from_db()

        self.assertEqual(
            self.custom_role.name,
            "Supervisor",
        )

    def test_foreign_role_id_cannot_be_accessed(self):

        foreign_role = self.get_role(
            "MANAGER",
            business=self.other_business,
        )

        original_name = foreign_role.name

        responses = (
            self.owner_client.get(
                self.role_url(foreign_role),
            ),

            self.owner_client.patch(
                self.role_url(foreign_role),
                {"name": "Unauthorized"},
                format="json",
            ),

            self.owner_client.delete(
                self.role_url(foreign_role),
            ),
        )

        for response in responses:

            self.assert_status(response, 404)

        foreign_role.refresh_from_db()

        self.assertEqual(
            foreign_role.name,
            original_name,
        )

    def test_conflicting_business_parameter_denied(self):

        for url in (
            self.ROLES_URL,
            self.EFFECTIVE_URL,
        ):

            response = self.owner_client.get(
                url,
                {"business": self.other_business.pk},
            )

            self.assert_status(response, 403)

            self.assertEqual(
                response.data["code"],
                "TENANT_FORBIDDEN",
            )

        response = self.owner_client.patch(
            (
                self.role_url(self.custom_role)
                + f"?business={self.other_business.pk}"
            ),
            {"name": "Unauthorized"},
            format="json",
        )

        self.assert_status(response, 403)

    # -----------------------------------------------------
    # Validation and protected fields
    # -----------------------------------------------------

    def test_invalid_and_forged_role_data_rejected(self):

        initial_count = BusinessRole.objects.count()

        invalid_matrix = default_permissions("STAFF")

        invalid_matrix["services"] = {
            "view": False,
            "edit": False,
            "delete": True,
        }

        non_boolean = default_permissions("STAFF")
        non_boolean["queue"]["edit"] = "true"

        incomplete_matrix = {
            "queue": {
                "view": True,
                "edit": True,
                "delete": False,
            }
        }

        invalid_payloads = (
            {
                **self.role_payload(),
                "name": "OWNER",
            },
            {
                **self.role_payload(),
                "business": self.other_business.pk,
            },
            {
                **self.role_payload(),
                "code": "OWNER",
            },
            {
                **self.role_payload(),
                "is_system": True,
            },
            {
                **self.role_payload(),
                "permissions": invalid_matrix,
            },
            {
                **self.role_payload(),
                "permissions": non_boolean,
            },
            {
                **self.role_payload(),
                "permissions": incomplete_matrix,
            },
        )

        for payload in invalid_payloads:

            with self.subTest(payload=payload):

                response = self.owner_client.post(
                    self.ROLES_URL,
                    payload,
                    format="json",
                )

                self.assert_status(response, 400)

        response = self.owner_client.patch(
            self.role_url(self.custom_role),
            {"code": "OWNER"},
            format="json",
        )

        self.assert_status(response, 400)

        response = self.owner_client.patch(
            self.role_url(self.custom_role),
            {"name": "Owner"},
            format="json",
        )

        self.assert_status(response, 400)

        self.assertEqual(
            BusinessRole.objects.count(),
            initial_count,
        )

        self.custom_role.refresh_from_db()

        self.assertEqual(
            self.custom_role.code,
            "SUPERVISOR",
        )

    # -----------------------------------------------------
    # Effective permission integration
    # -----------------------------------------------------

    def test_owner_effective_permissions(self):

        response = self.owner_client.get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["role_code"],
            "OWNER",
        )

        self.assertIsNone(
            response.data["role_id"]
        )

        self.assertEqual(
            response.data["permissions"],
            default_permissions("OWNER"),
        )

        self.assertTrue(
            response.data["all_branches"]
        )

        self.assertIsNone(
            response.data["branch_ids"]
        )

        self.assertIn(
            "no-store",
            response["Cache-Control"],
        )

        self.assertIn(
            "private",
            response["Cache-Control"],
        )

    def test_effective_branch_scope_for_all_non_owner_roles(self):

        member = self.create_member()

        client = self.member_client()

        for code in (
            "MANAGER",
            "STAFF",
            "SUPERVISOR",
        ):

            with self.subTest(role=code):

                MembershipBranch.objects.filter(
                    membership=member,
                ).delete()

                member.role_config = self.get_role(code)

                member.role = (
                    code
                    if code in ("MANAGER", "STAFF")
                    else "STAFF"
                )

                member.branch = None
                member.all_branches = False
                member.save()

                response = client.get(
                    self.EFFECTIVE_URL,
                )

                self.assert_status(response, 200)

                self.assertFalse(
                    response.data["all_branches"]
                )

                self.assertEqual(
                    response.data["branch_ids"],
                    [],
                )

                self.assertEqual(
                    response.data["role_code"],
                    code,
                )

                MembershipBranch.objects.create(
                    membership=member,
                    branch=self.north,
                )

                response = client.get(
                    self.EFFECTIVE_URL,
                )

                self.assert_status(response, 200)

                self.assertEqual(
                    response.data["branch_ids"],
                    [self.north.pk],
                )

                MembershipBranch.objects.create(
                    membership=member,
                    branch=self.south,
                )

                response = client.get(
                    self.EFFECTIVE_URL,
                )

                self.assert_status(response, 200)

                self.assertEqual(
                    set(response.data["branch_ids"]),
                    {
                        self.north.pk,
                        self.south.pk,
                    },
                )

                MembershipBranch.objects.filter(
                    membership=member,
                ).delete()

                member.all_branches = True
                member.save()

                response = client.get(
                    self.EFFECTIVE_URL,
                )

                self.assert_status(response, 200)

                self.assertTrue(
                    response.data["all_branches"]
                )

                self.assertIsNone(
                    response.data["branch_ids"]
                )

    def test_permission_update_applies_without_relogin(self):

        member = self.create_member(
            code="MANAGER",
            branches=(self.north,),
        )

        client = self.member_client()

        response = client.get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 200)

        self.assertTrue(
            response.data["permissions"]["services"]["edit"]
        )

        role = member.role_config

        permissions = default_permissions("MANAGER")

        permissions["services"]["edit"] = False

        response = self.owner_client.patch(
            self.role_url(role),
            {"permissions": permissions},
            format="json",
        )

        self.assert_status(response, 200)

        response = client.get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 200)

        self.assertTrue(
            response.data["permissions"]["services"]["view"]
        )

        self.assertFalse(
            response.data["permissions"]["services"]["edit"]
        )

        # No logout or new login was needed.

    def test_protected_owner_operations_remain_denied(self):

        role = self.custom_role

        role.permissions = default_permissions("OWNER")
        role.save()

        self.create_member(
            code="SUPERVISOR",
            all_branches=True,
        )

        response = self.member_client().get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 200)

        for page in ("team", "plan", "setup"):

            self.assertFalse(
                response.data["permissions"][page]["edit"]
            )

            self.assertFalse(
                response.data["permissions"][page]["delete"]
            )

    # -----------------------------------------------------
    # Authentication and CSRF
    # -----------------------------------------------------

    def test_inactive_and_temporary_password_members_denied(self):

        member = self.create_member()

        client = self.member_client()

        member.is_active = False
        member.save()

        response = client.get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 403)

        member.is_active = True
        member.save()

        self.member_user.must_change_password = True

        self.member_user.save(
            update_fields=["must_change_password"]
        )

        response = client.get(
            self.EFFECTIVE_URL,
        )

        self.assert_status(response, 403)

    def test_anonymous_requests_denied(self):

        client = APIClient()

        for url in (
            self.ROLES_URL,
            self.EFFECTIVE_URL,
        ):

            response = client.get(url)

            self.assert_status(response, 403)

        response = client.post(
            self.ROLES_URL,
            self.role_payload(),
            format="json",
        )

        self.assert_status(response, 403)

    def test_role_mutation_requires_csrf(self):

        client = self.client_for(
            self.owner,
            self.business,
            enforce_csrf=True,
        )

        response = client.get(
            "/api/v1/auth/csrf/"
        )

        self.assert_status(response, 200)

        initial_count = BusinessRole.objects.count()

        # Cookie exists, but no CSRF header submitted.
        response = client.post(
            self.ROLES_URL,
            self.role_payload(),
            format="json",
        )

        self.assert_status(response, 403)

        self.assertEqual(
            BusinessRole.objects.count(),
            initial_count,
        )

        token = client.cookies["csrftoken"].value

        response = client.post(
            self.ROLES_URL,
            self.role_payload(),
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assert_status(response, 201)
