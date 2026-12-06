
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase

from businesses.models import (
    Branch,
    SaaSPlan,
)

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

from .permissions import (
    RBACDenied,
    action_for_method,
    resolve_access,
    effective_access_payload,
    has_permission,
    require_permission,
    require_owner,
    require_branch,
    require_branch_scope,
    require_business_wide_scope,
    require_queue_day_control,
    can_access_branch,
    scoped_queryset,
)


class RBACPermissionTests(TestCase):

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

        cls.user = User.objects.create_user(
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

    def get_role(self, code):

        return BusinessRole.objects.get(
            business=self.business,
            code=code,
        )

    def create_member(
        self,
        code="STAFF",
        all_branches=False,
        branches=(),
    ):

        member = Membership.objects.create(
            user=self.user,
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

    def request(
        self,
        user=None,
        business=None,
        requested_business=None,
    ):

        business = business or self.business

        query_params = {}

        if requested_business is not None:
            query_params["business"] = str(
                requested_business
            )

        return SimpleNamespace(
            user=user or self.user,
            session={
                "business_id": business.pk,
            },
            query_params=query_params,
        )

    def access(self):

        return resolve_access(
            self.request()
        )

    def visible_branch_ids(self, access):

        return set(
            scoped_queryset(
                Branch.objects.all(),
                access,
                business_path="business_id",
                branch_path="pk",
            ).values_list("pk", flat=True)
        )

    # -----------------------------------------------------
    # HTTP action mapping and owner access
    # -----------------------------------------------------

    def test_http_method_action_mapping(self):

        cases = {
            "GET": "view",
            "HEAD": "view",
            "POST": "edit",
            "PUT": "edit",
            "PATCH": "edit",
            "DELETE": "delete",
        }

        for method, action in cases.items():

            with self.subTest(method=method):

                self.assertEqual(
                    action_for_method(method),
                    action,
                )

        with self.assertRaises(RBACDenied):
            action_for_method("UNKNOWN")

    def test_owner_has_full_business_access(self):

        access = resolve_access(
            self.request(user=self.owner)
        )

        self.assertTrue(access.is_owner)
        self.assertTrue(access.all_branches)
        self.assertIsNone(access.branch_ids)

        self.assertEqual(
            access.permissions,
            default_permissions("OWNER"),
        )

        self.assertEqual(
            self.visible_branch_ids(access),
            {
                self.north.pk,
                self.south.pk,
                self.east.pk,
            },
        )

        self.assertFalse(
            can_access_branch(
                access,
                self.foreign_branch.pk,
            )
        )

    # -----------------------------------------------------
    # Branch scope
    # -----------------------------------------------------

    def test_unassigned_non_owner_roles_have_no_scope(self):

        member = self.create_member()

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

                access = self.access()

                self.assertFalse(access.all_branches)
                self.assertEqual(access.branch_ids, ())

                self.assertEqual(
                    self.visible_branch_ids(access),
                    set(),
                )

                with self.assertRaises(RBACDenied):
                    require_branch_scope(access)

                with self.assertRaises(RBACDenied):
                    require_branch(
                        access,
                        self.north.pk,
                    )

    def test_single_branch_scope(self):

        self.create_member(
            branches=(self.north,)
        )

        access = self.access()

        self.assertEqual(
            access.branch_ids,
            (self.north.pk,),
        )

        self.assertEqual(
            self.visible_branch_ids(access),
            {self.north.pk},
        )

        require_branch(
            access,
            self.north.pk,
        )

        with self.assertRaises(RBACDenied):
            require_branch(
                access,
                self.south.pk,
            )

    def test_multiple_branch_scope(self):

        self.create_member(
            code="SUPERVISOR",
            branches=(
                self.north,
                self.south,
            ),
        )

        access = self.access()

        self.assertEqual(
            set(access.branch_ids),
            {
                self.north.pk,
                self.south.pk,
            },
        )

        self.assertEqual(
            self.visible_branch_ids(access),
            {
                self.north.pk,
                self.south.pk,
            },
        )

        with self.assertRaises(RBACDenied):
            require_branch(
                access,
                self.east.pk,
            )

    def test_all_non_owner_roles_support_all_branches(self):

        member = self.create_member(
            all_branches=True
        )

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

                access = self.access()

                self.assertTrue(access.all_branches)
                self.assertIsNone(access.branch_ids)

                self.assertEqual(
                    self.visible_branch_ids(access),
                    {
                        self.north.pk,
                        self.south.pk,
                        self.east.pk,
                    },
                )

                self.assertFalse(
                    can_access_branch(
                        access,
                        self.foreign_branch.pk,
                    )
                )

    def test_explicit_all_branches_includes_future_branches(self):

        self.create_member(
            all_branches=True
        )

        future = Branch.objects.create(
            business=self.business,
            name="Future",
            slug="future",
        )

        self.assertTrue(
            can_access_branch(
                self.access(),
                future.pk,
            )
        )

    def test_selected_scope_excludes_future_branches(self):

        self.create_member(
            branches=(self.north,)
        )

        future = Branch.objects.create(
            business=self.business,
            name="Future",
            slug="future",
        )

        self.assertFalse(
            can_access_branch(
                self.access(),
                future.pk,
            )
        )

    def test_removing_assignments_revokes_access(self):

        member = self.create_member(
            branches=(self.north,)
        )

        self.assertTrue(
            can_access_branch(
                self.access(),
                self.north.pk,
            )
        )

        # Simulate revocation, deliberately leaving the
        # old legacy branch field to ensure it cannot
        # restore access.
        MembershipBranch.objects.filter(
            membership=member
        ).delete()

        access = self.access()

        self.assertEqual(
            access.branch_ids,
            (),
        )

        self.assertFalse(
            can_access_branch(
                access,
                self.north.pk,
            )
        )

        with self.assertRaises(RBACDenied):
            require_branch_scope(access)

    def test_business_wide_operation_requires_explicit_scope(self):

        member = self.create_member(
            code="MANAGER",
            branches=(self.north,),
        )

        with self.assertRaises(RBACDenied):
            require_business_wide_scope(
                self.access()
            )

        MembershipBranch.objects.filter(
            membership=member
        ).delete()

        member.branch = None
        member.all_branches = True
        member.save()

        require_business_wide_scope(
            self.access()
        )

    # -----------------------------------------------------
    # Page and action permissions
    # -----------------------------------------------------

    def test_view_only_role_cannot_edit_or_delete(self):

        role = self.custom_role

        permissions = empty_permissions()

        permissions["services"]["view"] = True

        role.permissions = permissions
        role.save()

        self.create_member(
            code="SUPERVISOR",
            all_branches=True,
        )

        access = self.access()

        require_permission(
            access,
            "services",
            "view",
        )

        for action in ("edit", "delete"):

            with self.subTest(action=action):

                with self.assertRaises(RBACDenied) as ctx:

                    require_permission(
                        access,
                        "services",
                        action,
                    )

                self.assertEqual(
                    ctx.exception.status_code,
                    403,
                )

                self.assertEqual(
                    ctx.exception.detail["code"],
                    "PERMISSION_DENIED",
                )

    def test_delete_permission_does_not_grant_edit(self):

        role = self.custom_role

        permissions = empty_permissions()

        permissions["services"] = {
            "view": True,
            "edit": False,
            "delete": True,
        }

        role.permissions = permissions
        role.save()

        self.create_member(
            code="SUPERVISOR",
            all_branches=True,
        )

        access = self.access()

        require_permission(
            access,
            "services",
            "delete",
        )

        with self.assertRaises(RBACDenied):

            require_permission(
                access,
                "services",
                "edit",
            )

    def test_unknown_page_or_action_denied(self):

        access = resolve_access(
            self.request(user=self.owner)
        )

        self.assertFalse(
            has_permission(
                access,
                "unknown_page",
                "view",
            )
        )

        self.assertFalse(
            has_permission(
                access,
                "services",
                "unknown_action",
            )
        )

    def test_role_permission_changes_apply_on_next_request(self):

        self.create_member(
            code="MANAGER",
            branches=(self.north,),
        )

        self.assertTrue(
            has_permission(
                self.access(),
                "services",
                "edit",
            )
        )

        role = self.get_role("MANAGER")

        role.permissions["services"]["edit"] = False
        role.save()

        self.assertFalse(
            has_permission(
                self.access(),
                "services",
                "edit",
            )
        )

    def test_owner_only_operations_cannot_be_delegated(self):

        role = self.custom_role

        role.permissions = default_permissions(
            "OWNER"
        )

        role.save()

        self.create_member(
            code="SUPERVISOR",
            all_branches=True,
        )

        access = self.access()

        self.assertFalse(access.is_owner)

        for page in ("team", "plan", "setup"):

            self.assertTrue(
                has_permission(
                    access,
                    page,
                    "view",
                )
            )

            for action in ("edit", "delete"):

                self.assertFalse(
                    has_permission(
                        access,
                        page,
                        action,
                    )
                )

        with self.assertRaises(RBACDenied):
            require_owner(access)

    def test_preset_staff_queue_day_restriction(self):

        self.create_member(
            all_branches=True,
        )

        with self.assertRaises(RBACDenied):
            require_queue_day_control(
                self.access()
            )

    def test_custom_operational_role_can_manage_queue_day(self):

        self.create_member(
            code="SUPERVISOR",
            branches=(self.north,),
        )

        access = self.access()

        self.assertEqual(
            access.membership.role,
            "STAFF",
        )

        self.assertEqual(
            access.role_code,
            "SUPERVISOR",
        )

        require_queue_day_control(access)

    # -----------------------------------------------------
    # Tenant and authentication security
    # -----------------------------------------------------

    def test_foreign_business_request_denied(self):

        self.create_member()

        with self.assertRaises(RBACDenied) as ctx:

            resolve_access(
                self.request(
                    requested_business=(
                        self.other_business.pk
                    )
                )
            )

        self.assertEqual(
            ctx.exception.detail["code"],
            "TENANT_FORBIDDEN",
        )

    def test_missing_membership_denied(self):

        with self.assertRaises(RBACDenied):

            resolve_access(
                self.request(
                    business=self.other_business,
                )
            )

    def test_inactive_membership_denied(self):

        member = self.create_member()

        member.is_active = False
        member.save()

        with self.assertRaises(RBACDenied):
            self.access()

    def test_temporary_password_user_denied(self):

        self.create_member()

        self.user.must_change_password = True

        with self.assertRaises(RBACDenied) as ctx:
            self.access()

        self.assertEqual(
            ctx.exception.detail["code"],
            "PASSWORD_CHANGE_REQUIRED",
        )

    def test_missing_role_configuration_fails_closed(self):

        Membership.objects.create(
            user=self.user,
            business=self.business,
            role="MANAGER",
            all_branches=True,
            role_config=None,
        )

        access = self.access()

        self.assertEqual(
            access.permissions,
            empty_permissions(),
        )

        self.assertFalse(access.all_branches)
        self.assertEqual(access.branch_ids, ())

    def test_corrupted_cross_tenant_role_denied(self):

        member = self.create_member()

        foreign_role = BusinessRole.objects.get(
            business=self.other_business,
            code="MANAGER",
        )

        # Intentionally bypass model validation
        # inside the isolated test database.
        Membership.objects.filter(
            pk=member.pk
        ).update(
            role_config_id=foreign_role.pk
        )

        with self.assertRaises(RBACDenied):
            self.access()

    def test_corrupted_foreign_branch_excluded(self):

        member = self.create_member(
            branches=(self.north,)
        )

        # Simulate an invalid database assignment.
        MembershipBranch.objects.bulk_create([
            MembershipBranch(
                membership=member,
                branch=self.foreign_branch,
            ),
        ])

        access = self.access()

        self.assertEqual(
            access.branch_ids,
            (self.north.pk,),
        )

        self.assertFalse(
            can_access_branch(
                access,
                self.foreign_branch.pk,
            )
        )

    def test_corrupted_permission_matrix_denied(self):

        member = self.create_member()

        BusinessRole.objects.filter(
            pk=member.role_config_id
        ).update(
            permissions={
                "queue": {
                    "view": "true",
                    "edit": True,
                }
            }
        )

        with self.assertRaises(RBACDenied) as ctx:
            self.access()

        self.assertEqual(
            ctx.exception.detail["code"],
            "INVALID_ROLE_CONFIGURATION",
        )

    def test_forged_owner_membership_denied(self):

        member = self.create_member()

        Membership.objects.filter(
            pk=member.pk
        ).update(
            role="OWNER",
            role_config_id=None,
        )

        with self.assertRaises(RBACDenied):
            self.access()

    def test_effective_access_payload_scope_contract(self):

        member = self.create_member()

        payload = effective_access_payload(
            self.access()
        )

        self.assertFalse(
            payload["all_branches"]
        )

        self.assertEqual(
            payload["branch_ids"],
            [],
        )

        member.all_branches = True
        member.save()

        payload = effective_access_payload(
            self.access()
        )

        self.assertTrue(
            payload["all_branches"]
        )

        self.assertIsNone(
            payload["branch_ids"]
        )

    def test_same_user_has_independent_tenant_permissions(self):

        self.create_member(
            code="MANAGER",
            branches=(self.north,),
        )

        foreign_role = BusinessRole.objects.get(
            business=self.other_business,
            code="STAFF",
        )

        foreign_member = Membership.objects.create(
            user=self.user,
            business=self.other_business,
            role="STAFF",
            role_config=foreign_role,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=foreign_member,
            branch=self.foreign_branch,
        )

        access_a = self.access()

        access_b = resolve_access(
            self.request(
                business=self.other_business,
            )
        )

        self.assertEqual(
            access_a.role_code,
            "MANAGER",
        )

        self.assertEqual(
            access_b.role_code,
            "STAFF",
        )

        self.assertTrue(
            has_permission(
                access_a,
                "services",
                "edit",
            )
        )

        self.assertFalse(
            has_permission(
                access_b,
                "services",
                "edit",
            )
        )

        self.assertEqual(
            self.visible_branch_ids(access_a),
            {self.north.pk},
        )

        self.assertEqual(
            self.visible_branch_ids(access_b),
            {self.foreign_branch.pk},
        )

    def test_conflicting_explicit_business_denied(self):

        self.create_member()

        request = self.request(
            requested_business=self.other_business.pk,
        )

        with self.assertRaises(RBACDenied):

            resolve_access(
                request,
                business_id=self.business.pk,
            )

    def test_anonymous_and_inactive_user_denied(self):

        from django.contrib.auth.models import AnonymousUser

        self.create_member()

        request = self.request()

        request.user = AnonymousUser()

        with self.assertRaises(RBACDenied):
            resolve_access(request)

        self.user.is_active = False

        with self.assertRaises(RBACDenied):
            self.access()