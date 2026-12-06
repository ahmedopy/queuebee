import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import (
    default_permissions,
    empty_permissions,
)

from businesses.models import (
    Branch,
    Service,
    BranchService,
    Counter,
    CounterService,
    SaaSPlan,
)

from businesses.services import build_business

from queues.models import Ticket
from queues.services import today_dhaka


class RBACResourceAPITests(TestCase):

    PREFIX = "/api/v1/"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="owner@resources.test",
            password="X7!mR4#vK9@pT2",
        )

        cls.other_owner = User.objects.create_user(
            email="other@resources.test",
            password="G6!rY2#nC8@wM4",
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
            address="Private North address",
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

        cls.foreign = Branch.objects.create(
            business=cls.other_business,
            name="Foreign",
            slug="foreign",
        )

        cls.service = Service.objects.create(
            business=cls.business,
            name="Haircut",
            slug="haircut",
        )

        cls.foreign_service = Service.objects.create(
            business=cls.other_business,
            name="Foreign Service",
            slug="foreign-service",
        )

        cls.rows = {}

        for branch in (
            cls.north,
            cls.south,
            cls.east,
            cls.foreign,
        ):

            service = (
                cls.foreign_service
                if branch.pk == cls.foreign.pk
                else cls.service
            )

            counter = Counter.objects.create(
                business=branch.business,
                branch=branch,
                number=1,
                label=f"{branch.name} Counter",
                is_open=True,
            )

            offering = BranchService.objects.create(
                branch=branch,
                service=service,
                token_prefix="A",
            )

            mapping = CounterService.objects.create(
                counter=counter,
                branch_service=offering,
            )

            cls.rows[branch.pk] = {
                "counter": counter,
                "offering": offering,
                "mapping": mapping,
            }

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
            enforce_csrf_checks=enforce_csrf
        )

        client.force_login(user)

        session = client.session
        session["business_id"] = business.pk
        session.save()

        return client

    def permissions(self, **grants):

        matrix = empty_permissions()

        for page, actions in grants.items():

            for action in actions:

                matrix[page][action] = True

        return matrix

    def actor(
        self,
        permissions=None,
        branches=(),
        all_branches=False,
        code="CUSTOM",
    ):

        identifier = uuid.uuid4().hex

        if code in ("MANAGER", "STAFF"):

            role = BusinessRole.objects.get(
                business=self.business,
                code=code,
            )

            if permissions is not None:
                role.permissions = permissions
                role.save()

            legacy_role = code

        else:

            role = BusinessRole.objects.create(
                business=self.business,
                code=f"ROLE_{identifier.upper()}",
                name=f"Custom {identifier[:8]}",
                permissions=(
                    permissions
                    if permissions is not None
                    else empty_permissions()
                ),
            )

            legacy_role = "STAFF"

        user = get_user_model().objects.create_user(
            email=f"{identifier}@resources.test",
            password="K9#uE4@bR6!xA3",
        )

        member = Membership.objects.create(
            user=user,
            business=self.business,
            role=legacy_role,
            role_config=role,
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

        return (
            self.client_for(user, self.business),
            member,
        )

    def url(self, resource, pk=None):

        base = f"{self.PREFIX}{resource}/"

        return (
            f"{base}{pk}/"
            if pk is not None
            else base
        )

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    def list_rows(self, client, resource, params=None):

        response = client.get(
            self.url(resource),
            params or {},
        )

        self.assert_status(response, 200)

        if isinstance(response.data, dict):
            return response.data["results"]

        return response.data

    def ids(self, client, resource, params=None):

        return {
            row["id"]
            for row in self.list_rows(
                client, resource, params
            )
        }

    # 01 — Tenant isolation for OWNER.

    def test_owner_never_reads_foreign_business_resources(self):

        client = self.owner_client

        self.assertEqual(
            self.ids(client, "branches"),
            {
                self.north.pk,
                self.south.pk,
                self.east.pk,
            },
        )

        self.assertEqual(
            self.ids(client, "services"),
            {self.service.pk},
        )

        foreign_rows = self.rows[self.foreign.pk]

        foreign_objects = (
            ("branches", self.foreign.pk),
            ("services", self.foreign_service.pk),
            ("counters", foreign_rows["counter"].pk),
            ("branch-services", foreign_rows["offering"].pk),
            ("counter-services", foreign_rows["mapping"].pk),
        )

        for resource, pk in foreign_objects:

            with self.subTest(resource=resource):

                self.assertNotIn(
                    pk,
                    self.ids(client, resource),
                )

                response = client.get(
                    self.url(resource, pk)
                )

                self.assert_status(response, 404)

                response = client.delete(
                    self.url(resource, pk)
                )

                self.assert_status(response, 404)

        response = client.get(
            self.url("branches"),
            {"business": self.other_business.pk},
        )

        self.assert_status(response, 403)

    # 02 — Deny by default.

    def test_role_without_permissions_cannot_read_resources(self):

        client, member = self.actor(
            empty_permissions(),
            all_branches=True,
        )

        for resource in (
            "branches",
            "services",
            "counters",
            "branch-services",
            "counter-services",
            "subscription",
        ):

            response = client.get(
                self.url(resource)
            )

            self.assert_status(response, 403)

    # 03 — Minimal queue dependency reads.

    def test_queue_view_grants_only_minimal_lookup_reads(self):

        client, member = self.actor(
            self.permissions(
                queue=("view",),
            ),
            branches=(self.north,),
        )

        branches = self.list_rows(
            client, "branches"
        )

        self.assertEqual(
            len(branches), 1
        )

        self.assertEqual(
            set(branches[0]),
            {"id", "name", "slug", "is_active"},
        )

        response = client.get(
            self.url("branches", self.north.pk)
        )

        self.assert_status(response, 200)
        self.assertNotIn("address", response.data)

        counters = self.list_rows(
            client, "counters"
        )

        self.assertEqual(
            len(counters), 1
        )

        self.assertEqual(
            set(counters[0]),
            {
                "id", "number", "label",
                "branch", "is_active", "is_open",
            },
        )

        counter = self.rows[self.north.pk]["counter"]

        response = client.patch(
            self.url("counters", counter.pk),
            {"is_open": False},
            format="json",
        )

        self.assert_status(response, 403)

        response = client.patch(
            self.url("branches", self.north.pk),
            {"name": "Unauthorized"},
            format="json",
        )

        self.assert_status(response, 403)

    # 04 — Minimal Services page counter dependency.

    def test_services_view_grants_minimal_counter_lookup(self):

        client, member = self.actor(
            self.permissions(
                services=("view",),
            ),
            branches=(self.north,),
        )

        counters = self.list_rows(
            client, "counters"
        )

        self.assertEqual(len(counters), 1)

        self.assertEqual(
            set(counters[0]),
            {"id", "number", "label", "branch"},
        )

        response = client.get(
            self.url(
                "counters",
                counters[0]["id"],
            )
        )

        self.assert_status(response, 403)

    # 05 — Empty scope must never grant branch access.

    def test_unassigned_manager_staff_and_custom_scope_is_empty(self):

        for code in (
            "MANAGER",
            "STAFF",
            "CUSTOM",
        ):

            with self.subTest(role=code):

                client, member = self.actor(
                    default_permissions("OWNER"),
                    code=code,
                )

                for resource in (
                    "branches",
                    "services",
                    "counters",
                    "branch-services",
                    "counter-services",
                ):

                    self.assertEqual(
                        self.list_rows(client, resource),
                        [],
                    )

                response = client.get(
                    self.url(
                        "branches",
                        self.north.pk,
                    )
                )

                self.assert_status(response, 404)

                response = client.post(
                    self.url("counters"),
                    {
                        "branch": self.north.pk,
                        "number": 2,
                        "label": "Unauthorized",
                    },
                    format="json",
                )

                self.assert_status(response, 400)

    # 06 — Multiple branch assignments.

    def test_multiple_branch_scope_filters_every_resource(self):

        client, member = self.actor(
            default_permissions("OWNER"),
            branches=(
                self.north,
                self.south,
            ),
        )

        allowed = (
            self.north.pk,
            self.south.pk,
        )

        self.assertEqual(
            self.ids(client, "branches"),
            set(allowed),
        )

        for resource, key in (
            ("counters", "counter"),
            ("branch-services", "offering"),
            ("counter-services", "mapping"),
        ):

            expected = {
                self.rows[branch_id][key].pk
                for branch_id in allowed
            }

            self.assertEqual(
                self.ids(client, resource),
                expected,
            )

            unauthorized = self.rows[
                self.east.pk
            ][key]

            response = client.get(
                self.url(resource, unauthorized.pk)
            )

            self.assert_status(response, 404)

        self.assertEqual(
            self.ids(
                client,
                "counters",
                {"branch": self.east.pk},
            ),
            set(),
        )

    # 07 — Explicit all-branch assignment.

    def test_all_branch_scope_includes_future_locations_not_foreign(self):

        client, member = self.actor(
            self.permissions(
                branches=("view",),
                counters=("view",),
            ),
            all_branches=True,
        )

        future = Branch.objects.create(
            business=self.business,
            name="Future",
            slug="future",
        )

        counter = Counter.objects.create(
            business=self.business,
            branch=future,
            number=1,
            label="Future Counter",
        )

        self.assertIn(
            future.pk,
            self.ids(client, "branches"),
        )

        self.assertIn(
            counter.pk,
            self.ids(client, "counters"),
        )

        self.assertNotIn(
            self.foreign.pk,
            self.ids(client, "branches"),
        )

        self.assertNotIn(
            self.rows[self.foreign.pk]["counter"].pk,
            self.ids(client, "counters"),
        )

    # 08 — View-only permissions.

    def test_view_only_role_cannot_mutate_resources(self):

        client, member = self.actor(
            self.permissions(
                branches=("view",),
                services=("view",),
                counters=("view",),
            ),
            all_branches=True,
        )

        row = self.rows[self.north.pk]

        objects = (
            ("branches", self.north.pk),
            ("services", self.service.pk),
            ("counters", row["counter"].pk),
            ("branch-services", row["offering"].pk),
            ("counter-services", row["mapping"].pk),
        )

        for resource, pk in objects:

            with self.subTest(resource=resource):

                self.assert_status(
                    client.get(self.url(resource, pk)),
                    200,
                )

                self.assert_status(
                    client.post(
                        self.url(resource),
                        {},
                        format="json",
                    ),
                    403,
                )

                self.assert_status(
                    client.patch(
                        self.url(resource, pk),
                        {"is_active": False},
                        format="json",
                    ),
                    403,
                )

                self.assert_status(
                    client.put(
                        self.url(resource, pk),
                        {},
                        format="json",
                    ),
                    403,
                )

                self.assert_status(
                    client.delete(
                        self.url(resource, pk)
                    ),
                    403,
                )

    # 09 — Delete permission independent from Edit.

    def test_delete_only_permission_does_not_grant_edit(self):

        client, member = self.actor(
            self.permissions(
                counters=("view", "delete"),
            ),
            branches=(self.north,),
        )

        counter = Counter.objects.create(
            business=self.business,
            branch=self.north,
            number=2,
            label="Unused Counter",
        )

        self.assert_status(
            client.patch(
                self.url("counters", counter.pk),
                {"label": "Unauthorized"},
                format="json",
            ),
            403,
        )

        self.assert_status(
            client.post(
                self.url("counters"),
                {
                    "branch": self.north.pk,
                    "number": 3,
                    "label": "Unauthorized",
                },
                format="json",
            ),
            403,
        )

        self.assert_status(
            client.delete(
                self.url("counters", counter.pk)
            ),
            204,
        )

        self.assertFalse(
            Counter.objects.filter(
                pk=counter.pk
            ).exists()
        )

    # 10 — New configurable preset STAFF permission.

    def test_staff_counter_edit_is_permission_driven(self):

        client, member = self.actor(
            code="STAFF",
            branches=(self.north,),
        )

        response = client.post(
            self.url("counters"),
            {
                "branch": self.north.pk,
                "number": 2,
                "label": "New Counter",
            },
            format="json",
        )

        self.assert_status(response, 201)

        counter_id = response.data["id"]

        self.assert_status(
            client.patch(
                self.url("counters", counter_id),
                {"label": "Updated Counter"},
                format="json",
            ),
            200,
        )

        self.assert_status(
            client.delete(
                self.url("counters", counter_id)
            ),
            403,
        )

    # 11 — Branch mutation scope.

    def test_branch_edit_and_creation_scope(self):

        grants = self.permissions(
            branches=("view", "edit", "delete"),
        )

        client, member = self.actor(
            grants,
            branches=(self.north,),
        )

        self.assert_status(
            client.patch(
                self.url("branches", self.north.pk),
                {"name": "Updated North"},
                format="json",
            ),
            200,
        )

        self.assert_status(
            client.patch(
                self.url("branches", self.east.pk),
                {"name": "Unauthorized East"},
                format="json",
            ),
            404,
        )

        payload = {
            "name": "New Branch",
            "slug": "new-branch",
        }

        self.assert_status(
            client.post(
                self.url("branches"),
                payload,
                format="json",
            ),
            403,
        )

        self.plan.max_branches = 4
        self.plan.save(
            update_fields=["max_branches"]
        )

        global_client, _ = self.actor(
            grants,
            all_branches=True,
        )

        response = global_client.post(
            self.url("branches"),
            payload,
            format="json",
        )

        self.assert_status(response, 201)

        self.assert_status(
            global_client.delete(
                self.url(
                    "branches",
                    response.data["id"],
                )
            ),
            204,
        )

    # 12 — Shared catalog versus branch offerings.

    def test_shared_service_mutation_requires_all_branch_scope(self):

        grants = self.permissions(
            services=("view", "edit"),
        )

        client, member = self.actor(
            grants,
            branches=(self.north,),
        )

        self.assert_status(
            client.patch(
                self.url("services", self.service.pk),
                {"name": "Unauthorized Rename"},
                format="json",
            ),
            403,
        )

        new_service = Service.objects.create(
            business=self.business,
            name="Consultation",
            slug="consultation",
        )

        response = client.post(
            self.url("branch-services"),
            {
                "branch": self.north.pk,
                "service": new_service.pk,
                "token_prefix": "B",
            },
            format="json",
        )

        self.assert_status(response, 201)

        global_client, _ = self.actor(
            grants,
            all_branches=True,
        )

        self.assert_status(
            global_client.patch(
                self.url("services", self.service.pk),
                {"name": "Premium Haircut"},
                format="json",
            ),
            200,
        )

    # 13 — Nested relationship forgery.

    def test_cross_tenant_and_cross_branch_relationships_rejected(self):

        client, member = self.actor(
            default_permissions("OWNER"),
            all_branches=True,
        )

        initial_offerings = BranchService.objects.count()

        initial_mappings = CounterService.objects.count()

        foreign_rows = self.rows[self.foreign.pk]
        north_rows = self.rows[self.north.pk]
        south_rows = self.rows[self.south.pk]

        cases = (
            (
                "branch-services",
                {
                    "branch": self.north.pk,
                    "service": self.foreign_service.pk,
                    "token_prefix": "B",
                },
            ),
            (
                "counters",
                {
                    "branch": self.foreign.pk,
                    "number": 2,
                    "label": "Forged",
                },
            ),
            (
                "counter-services",
                {
                    "counter": north_rows["counter"].pk,
                    "branch_service": south_rows["offering"].pk,
                },
            ),
            (
                "counter-services",
                {
                    "counter": foreign_rows["counter"].pk,
                    "branch_service": north_rows["offering"].pk,
                },
            ),
            (
                "counter-services",
                {
                    "counter": north_rows["counter"].pk,
                    "branch_service": foreign_rows["offering"].pk,
                },
            ),
        )

        for resource, payload in cases:

            with self.subTest(payload=payload):

                response = client.post(
                    self.url(resource),
                    payload,
                    format="json",
                )

                self.assert_status(response, 400)

        self.assertEqual(
            BranchService.objects.count(),
            initial_offerings,
        )

        self.assertEqual(
            CounterService.objects.count(),
            initial_mappings,
        )

    # 14 — Immediate permission and scope revocation.

    def test_role_and_branch_revocation_apply_without_relogin(self):

        grants = self.permissions(
            counters=("view",),
        )

        client, member = self.actor(
            grants,
            branches=(self.north,),
        )

        self.assertEqual(
            len(self.list_rows(client, "counters")),
            1,
        )

        role_url = self.url(
            "roles",
            member.role_config_id,
        )

        response = self.owner_client.patch(
            role_url,
            {"permissions": empty_permissions()},
            format="json",
        )

        self.assert_status(response, 200)

        self.assert_status(
            client.get(self.url("counters")),
            403,
        )

        self.assert_status(
            self.owner_client.patch(
                role_url,
                {"permissions": grants},
                format="json",
            ),
            200,
        )

        response = self.owner_client.patch(
            self.url("memberships", member.pk),
            {
                "all_branches": False,
                "branch_ids": [],
            },
            format="json",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            self.list_rows(client, "counters"),
            [],
        )

    # 15 — Existing queue integrity protections.

    def test_busy_counter_and_history_protections_preserved(self):

        row = self.rows[self.north.pk]

        counter = row["counter"]
        offering = row["offering"]
        mapping = row["mapping"]

        ticket = Ticket.objects.create(
            business=self.business,
            branch=self.north,
            service=self.service,
            branch_service=offering,
            queue_date=today_dhaka(),
            number=1,
            prefix_snapshot="A",
            request_id=uuid.uuid4(),
            browser_session_id=uuid.uuid4(),
            status=Ticket.Status.CALLED,
            counter=counter,
            called_at=timezone.now(),
        )

        cases = (
            (
                "counters",
                counter.pk,
                {"is_open": False},
            ),
            (
                "counters",
                counter.pk,
                {"is_active": False},
            ),
            (
                "branches",
                self.north.pk,
                {"is_active": False},
            ),
        )

        for resource, pk, data in cases:

            response = self.owner_client.patch(
                self.url(resource, pk),
                data,
                format="json",
            )

            self.assert_status(response, 409)

        self.assert_status(
            self.owner_client.delete(
                self.url("counter-services", mapping.pk)
            ),
            409,
        )

        self.assert_status(
            self.owner_client.delete(
                self.url("counters", counter.pk)
            ),
            409,
        )

        counter.refresh_from_db()
        ticket.refresh_from_db()

        self.assertTrue(counter.is_open)
        self.assertTrue(counter.is_active)

        self.assertEqual(
            ticket.status,
            Ticket.Status.CALLED,
        )

    # 16 — Subscription read delegation.

    def test_plan_read_can_be_delegated_but_change_is_owner_only(self):

        client, member = self.actor(
            default_permissions("OWNER"),
            all_branches=True,
        )

        response = client.get(
            self.url("subscription")
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["business_id"],
            self.business.pk,
        )

        response = client.post(
            self.url("subscription/change-plan"),
            {
                "business_id": self.business.pk,
                "plan_code": "BUSINESS",
            },
            format="json",
        )

        self.assert_status(response, 403)

    # 17 — Existing subscription limits.

    def test_branch_and_counter_quotas_remain_enforced(self):

        self.plan.max_counters = 3

        self.plan.save(
            update_fields=["max_counters"]
        )

        response = self.owner_client.post(
            self.url("branches"),
            {
                "name": "Over Limit",
                "slug": "over-limit",
            },
            format="json",
        )

        self.assert_status(response, 409)

        response = self.owner_client.post(
            self.url("counters"),
            {
                "branch": self.north.pk,
                "number": 2,
                "label": "Over Limit",
            },
            format="json",
        )

        self.assert_status(response, 409)

    # 18 — Real SessionAuthentication CSRF protection.

    def test_resource_mutation_requires_csrf(self):

        client = self.client_for(
            self.owner,
            self.business,
            enforce_csrf=True,
        )

        response = client.get(
            self.url("auth/csrf")
        )

        self.assert_status(response, 200)

        payload = {
            "name": "CSRF Test",
            "slug": "csrf-test",
        }

        response = client.post(
            self.url("services"),
            payload,
            format="json",
        )

        self.assert_status(response, 403)

        token = client.cookies["csrftoken"].value

        response = client.post(
            self.url("services"),
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assert_status(response, 201)