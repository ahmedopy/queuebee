
import uuid

from datetime import timedelta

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

from queues.models import (
    Ticket,
    TicketEvent,
    QueueDay,
)

from queues.services import (
    join_queue,
    today_dhaka,
)


class RBACQueueAPITests(TestCase):

    PREFIX = "/api/v1/"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.owner = User.objects.create_user(
            email="owner@queue-rbac.test",
            password="X7!mR4#vK9@pT2",
        )

        cls.other_owner = User.objects.create_user(
            email="other@queue-rbac.test",
            password="G6!rY2#nC8@wM4",
        )

        SaaSPlan.objects.create(
            code="BUSINESS",
            name="Business",
            max_branches=6,
            max_counters=15,
            max_members=30,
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

        cls.north = cls.create_location(
            cls.business, "North"
        )

        cls.south = cls.create_location(
            cls.business, "South"
        )

        cls.east = cls.create_location(
            cls.business, "East"
        )

        cls.foreign = cls.create_location(
            cls.other_business, "Foreign"
        )

    @classmethod
    def create_location(cls, business, name):

        branch = Branch.objects.create(
            business=business,
            name=name,
            slug=name.lower(),
        )

        service = Service.objects.create(
            business=business,
            name=f"{name} Service",
            slug=f"{name.lower()}-service",
        )

        offering = BranchService.objects.create(
            branch=branch,
            service=service,
            token_prefix="A",
        )

        counter = Counter.objects.create(
            business=business,
            branch=branch,
            number=1,
            label=f"{name} Counter",
            is_open=True,
        )

        CounterService.objects.create(
            counter=counter,
            branch_service=offering,
        )

        ticket, created = join_queue(
            business=business,
            branch=branch,
            branch_service_id=offering.pk,
            browser_id=uuid.uuid4(),
            request_id=uuid.uuid4(),
        )

        day = QueueDay.objects.get(
            branch_service=offering,
            local_date=today_dhaka(),
        )

        return {
            "branch": branch,
            "service": service,
            "offering": offering,
            "counter": counter,
            "ticket": ticket,
            "day": day,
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

    def matrix(self, **grants):

        permissions = empty_permissions()

        for page, actions in grants.items():

            for action in actions:
                permissions[page][action] = True

        return permissions

    def actor(
        self,
        permissions=None,
        locations=(),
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
                name=f"Operator {identifier[:8]}",
                permissions=(
                    permissions
                    if permissions is not None
                    else empty_permissions()
                ),
            )

            legacy_role = "STAFF"

        user = get_user_model().objects.create_user(
            email=f"{identifier}@queue-rbac.test",
            password="K9#uE4@bR6!xA3",
        )

        branches = [
            location["branch"]
            for location in locations
        ]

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

    def url(self, path):

        return self.PREFIX + path.strip("/") + "/"

    def assert_status(self, response, expected):

        self.assertEqual(
            response.status_code,
            expected,
            getattr(response, "data", None),
        )

    def get(self, client, path, params=None):

        return client.get(
            self.url(path),
            params or {},
        )

    def post(self, client, path, data=None):

        return client.post(
            self.url(path),
            data or {},
            format="json",
        )

    def rows(self, response):

        self.assert_status(response, 200)

        if isinstance(response.data, dict):
            return response.data["results"]

        return response.data

    def ticket_ids(self, client, params=None):

        return {
            row["id"]
            for row in self.rows(
                self.get(client, "tickets", params)
            )
        }

    def add_ticket(self, location):

        ticket, created = join_queue(
            business=location["branch"].business,
            branch=location["branch"],
            branch_service_id=location["offering"].pk,
            browser_id=uuid.uuid4(),
            request_id=uuid.uuid4(),
        )

        self.assertTrue(created)

        return ticket

    def counter_action(self, client, location, action):

        return self.post(
            client,
            f"counters/{location['counter'].pk}/{action}",
        )

    def ticket_action(self, client, ticket, action):

        return self.post(
            client,
            f"tickets/{ticket.pk}/{action}",
        )

    def close_day(self, client, location):

        return self.post(
            client,
            f"queue-days/{location['day'].pk}/close",
        )

    # --------------------------------------------------
    # 01. No branch assignment means no queue access.
    # --------------------------------------------------

    def test_all_unassigned_non_owner_roles_are_denied(self):

        for code in ("MANAGER", "STAFF", "CUSTOM"):

            with self.subTest(role=code):

                client, member = self.actor(
                    default_permissions("OWNER"),
                    code=code,
                )

                for path in (
                    "tickets",
                    "queue/summary",
                    "queue-days",
                    "reports/overview",
                ):

                    response = self.get(client, path)

                    self.assert_status(response, 403)

                for action in (
                    "call-next", "open", "close"
                ):

                    response = self.counter_action(
                        client,
                        self.north,
                        action,
                    )

                    self.assert_status(response, 403)

                response = self.post(
                    client,
                    "queue-days",
                    {
                        "branch_service_id":
                            self.north["offering"].pk,
                    },
                )

                self.assert_status(response, 403)

                self.assert_status(
                    self.close_day(client, self.north),
                    403,
                )

                self.assert_status(
                    self.ticket_action(
                        client,
                        self.north["ticket"],
                        "start",
                    ),
                    403,
                )

        self.north["ticket"].refresh_from_db()

        self.assertEqual(
            self.north["ticket"].status,
            Ticket.Status.WAITING,
        )

    # --------------------------------------------------
    # 02. Multiple branches: lists and aggregates.
    # --------------------------------------------------

    def test_multiple_branch_ticket_summary_and_report_scope(self):

        client, member = self.actor(
            self.matrix(
                queue=("view",),
                reports=("view",),
            ),
            locations=(self.north, self.south),
        )

        self.assertEqual(
            self.ticket_ids(client),
            {
                self.north["ticket"].pk,
                self.south["ticket"].pk,
            },
        )

        summary = self.get(
            client, "queue/summary"
        )

        self.assert_status(summary, 200)

        self.assertEqual(
            summary.data["waiting"], 2
        )

        report = self.get(
            client, "reports/overview"
        )

        self.assert_status(report, 200)

        self.assertEqual(report.data["total"], 2)

        self.assertEqual(
            {
                row["service_id"]
                for row in report.data["service_counts"]
            },
            {
                self.north["service"].pk,
                self.south["service"].pk,
            },
        )

        days = self.rows(
            self.get(client, "queue-days")
        )

        self.assertEqual(
            {row["id"] for row in days},
            {
                self.north["day"].pk,
                self.south["day"].pk,
            },
        )

        report = self.get(
            client,
            "reports/overview",
            {"branch": self.south["branch"].pk},
        )

        self.assert_status(report, 200)

        self.assertEqual(report.data["total"], 1)

    # --------------------------------------------------
    # 03. All branches includes future branches.
    # --------------------------------------------------

    def test_explicit_all_branches_is_tenant_limited(self):

        client, member = self.actor(
            self.matrix(
                queue=("view",),
                reports=("view",),
            ),
            all_branches=True,
            code="STAFF",
        )

        future = self.create_location(
            self.business,
            "Future",
        )

        self.assertEqual(
            self.ticket_ids(client),
            {
                self.north["ticket"].pk,
                self.south["ticket"].pk,
                self.east["ticket"].pk,
                future["ticket"].pk,
            },
        )

        report = self.get(
            client, "reports/overview"
        )

        self.assert_status(report, 200)

        self.assertEqual(report.data["total"], 4)

        self.assertNotIn(
            self.foreign["service"].pk,
            {
                row["service_id"]
                for row in report.data["service_counts"]
            },
        )

    # --------------------------------------------------
    # 04. Forged branch, business and target IDs.
    # --------------------------------------------------

    def test_cross_branch_and_cross_tenant_requests_rejected(self):

        client, member = self.actor(
            default_permissions("OWNER"),
            locations=(self.north,),
        )

        for path in (
            "tickets",
            "queue/summary",
            "queue-days",
            "reports/overview",
        ):

            self.assert_status(
                self.get(
                    client,
                    path,
                    {"branch": self.south["branch"].pk},
                ),
                403,
            )

            self.assert_status(
                self.get(
                    client,
                    path,
                    {"branch": self.foreign["branch"].pk},
                ),
                404,
            )

            self.assert_status(
                self.get(
                    client,
                    path,
                    {"business": self.other_business.pk},
                ),
                403,
            )

        self.assert_status(
            self.counter_action(
                client, self.south, "call-next"
            ),
            403,
        )

        self.assert_status(
            self.counter_action(
                client, self.foreign, "call-next"
            ),
            404,
        )

        self.assert_status(
            self.ticket_action(
                client, self.south["ticket"], "start"
            ),
            403,
        )

        self.assert_status(
            self.close_day(client, self.south),
            403,
        )

        self.assert_status(
            self.close_day(client, self.foreign),
            404,
        )

        # Even an authorized target cannot be used
        # with a conflicting branch parameter.
        response = client.post(
            self.url(
                f"counters/{self.north['counter'].pk}/call-next"
            ) + f"?branch={self.south['branch'].pk}",
            {},
            format="json",
        )

        self.assert_status(response, 403)

    # --------------------------------------------------
    # 05. View-only cannot operate queues.
    # --------------------------------------------------

    def test_view_only_permissions_cannot_mutate(self):

        client, member = self.actor(
            self.matrix(
                queue=("view",),
                counters=("view",),
                reports=("view",),
            ),
            locations=(self.north,),
        )

        self.assertEqual(
            self.ticket_ids(client),
            {self.north["ticket"].pk},
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "call-next"
            ),
            403,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "close"
            ),
            403,
        )

        self.assert_status(
            self.ticket_action(
                client, self.north["ticket"], "start"
            ),
            403,
        )

        self.assert_status(
            self.close_day(client, self.north),
            403,
        )

    # --------------------------------------------------
    # 06. Queue edit is separate from counter edit.
    # --------------------------------------------------

    def test_queue_edit_does_not_grant_counter_configuration(self):

        client, member = self.actor(
            self.matrix(
                queue=("view", "edit"),
            ),
            locations=(self.north,),
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "close"
            ),
            403,
        )

        response = self.counter_action(
            client, self.north, "call-next"
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            Ticket.Status.CALLED,
        )

        self.assertEqual(
            response.data["counter"],
            self.north["counter"].pk,
        )

    # --------------------------------------------------
    # 07. Counter edit does not grant queue edit.
    # --------------------------------------------------

    def test_counter_edit_does_not_grant_call_next(self):

        client, member = self.actor(
            self.matrix(
                counters=("view", "edit"),
            ),
            locations=(self.north,),
        )

        self.assert_status(
            self.get(client, "tickets"),
            403,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "call-next"
            ),
            403,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "close"
            ),
            200,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "open"
            ),
            200,
        )

    # --------------------------------------------------
    # 08. Custom role full queue lifecycle.
    # --------------------------------------------------

    def test_custom_role_can_operate_assigned_branches(self):

        client, member = self.actor(
            self.matrix(
                queue=("view", "edit"),
                counters=("view", "edit"),
            ),
            locations=(self.north, self.south),
        )

        for location in (self.north, self.south):

            ticket = location["ticket"]

            response = self.counter_action(
                client, location, "call-next"
            )

            self.assert_status(response, 200)

            self.assertEqual(
                response.data["id"], ticket.pk
            )

            self.assert_status(
                self.counter_action(
                    client, location, "close"
                ),
                409,
            )

            self.assert_status(
                self.ticket_action(
                    client, ticket, "start"
                ),
                200,
            )

            self.assert_status(
                self.ticket_action(
                    client, ticket, "complete"
                ),
                200,
            )

            ticket.refresh_from_db()

            self.assertEqual(
                ticket.status,
                Ticket.Status.COMPLETED,
            )

            self.assertIsNotNone(ticket.called_at)
            self.assertIsNotNone(ticket.started_at)
            self.assertIsNotNone(ticket.completed_at)

            self.assertEqual(
                set(
                    TicketEvent.objects.filter(
                        ticket=ticket,
                        actor=member.user,
                    ).values_list(
                        "to_status",
                        flat=True,
                    )
                ),
                {
                    Ticket.Status.CALLED,
                    Ticket.Status.SERVING,
                    Ticket.Status.COMPLETED,
                },
            )

    # --------------------------------------------------
    # 09. No-show behavior preserved.
    # --------------------------------------------------

    def test_no_show_preserves_queue_transition_rules(self):

        client, member = self.actor(
            self.matrix(
                queue=("view", "edit"),
            ),
            locations=(self.north,),
        )

        ticket = self.north["ticket"]

        self.assert_status(
            self.ticket_action(
                client, ticket, "no-show"
            ),
            409,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "call-next"
            ),
            200,
        )

        self.assert_status(
            self.ticket_action(
                client, ticket, "no-show"
            ),
            200,
        )

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.NO_SHOW,
        )

    # --------------------------------------------------
    # 10. QueueDay protected role behavior.
    # --------------------------------------------------

    def test_staff_queue_day_restriction_and_custom_role_access(self):

        grants = self.matrix(
            queue=("view", "edit"),
        )

        staff, _ = self.actor(
            grants,
            all_branches=True,
            code="STAFF",
        )

        data = {
            "branch_service_id":
                self.north["offering"].pk,
        }

        self.assert_status(
            self.post(staff, "queue-days", data),
            403,
        )

        self.assert_status(
            self.close_day(staff, self.north),
            403,
        )

        custom, member = self.actor(
            grants,
            locations=(self.north,),
        )

        self.assert_status(
            self.post(custom, "queue-days", data),
            200,
        )

        self.assert_status(
            self.close_day(custom, self.north),
            200,
        )

        self.north["day"].refresh_from_db()

        self.assertEqual(
            self.north["day"].status,
            QueueDay.Status.CLOSED,
        )

        self.assertEqual(
            self.north["day"].closed_by_id,
            member.user_id,
        )

    # --------------------------------------------------
    # 11. QueueDay expiration and idempotency.
    # --------------------------------------------------

    def test_queue_day_close_preserves_serving_tickets(self):

        location = self.north

        serving = location["ticket"]
        called = self.add_ticket(location)
        waiting = self.add_ticket(location)

        second_counter = Counter.objects.create(
            business=self.business,
            branch=location["branch"],
            number=2,
            label="Second Counter",
            is_open=True,
        )

        CounterService.objects.create(
            counter=second_counter,
            branch_service=location["offering"],
        )

        client, member = self.actor(
            self.matrix(
                queue=("view", "edit"),
            ),
            locations=(location,),
        )

        self.assert_status(
            self.counter_action(
                client, location, "call-next"
            ),
            200,
        )

        self.assert_status(
            self.ticket_action(
                client, serving, "start"
            ),
            200,
        )

        self.assert_status(
            self.post(
                client,
                f"counters/{second_counter.pk}/call-next",
            ),
            200,
        )

        response = self.close_day(client, location)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["expired_count"], 2
        )

        for ticket in (called, waiting):

            ticket.refresh_from_db()

            self.assertEqual(
                ticket.status,
                Ticket.Status.EXPIRED,
            )

        serving.refresh_from_db()

        self.assertEqual(
            serving.status,
            Ticket.Status.SERVING,
        )

        events_before = TicketEvent.objects.filter(
            ticket__in=[called, waiting],
            to_status=Ticket.Status.EXPIRED,
        ).count()

        response = self.close_day(client, location)

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["expired_count"], 0
        )

        self.assertEqual(
            TicketEvent.objects.filter(
                ticket__in=[called, waiting],
                to_status=Ticket.Status.EXPIRED,
            ).count(),
            events_before,
        )

        self.assert_status(
            self.ticket_action(
                client, serving, "complete"
            ),
            200,
        )

        self.south["ticket"].refresh_from_db()

        self.assertEqual(
            self.south["ticket"].status,
            Ticket.Status.WAITING,
        )

    # --------------------------------------------------
    # 12. Date filter compatibility.
    # --------------------------------------------------

    def test_ticket_date_and_local_date_filter_validation(self):

        client = self.owner_client

        today = today_dhaka()
        yesterday = today - timedelta(days=1)

        Ticket.objects.filter(
            pk=self.north["ticket"].pk
        ).update(
            queue_date=yesterday
        )

        for key in ("date", "local_date"):

            self.assertEqual(
                self.ticket_ids(
                    client,
                    {key: str(yesterday)},
                ),
                {self.north["ticket"].pk},
            )

            self.assert_status(
                self.get(
                    client,
                    "tickets",
                    {key: "invalid-date"},
                ),
                400,
            )

        self.assert_status(
            self.get(
                client,
                "tickets",
                {
                    "date": str(today),
                    "local_date": str(yesterday),
                },
            ),
            400,
        )

        self.assert_status(
            self.get(
                client,
                "reports/overview",
                {"date": "invalid-date"},
            ),
            400,
        )

        self.assert_status(
            self.get(
                client,
                "tickets",
                {"branch": "invalid-branch"},
            ),
            400,
        )

    # --------------------------------------------------
    # 13. Prior-day SERVING tickets remain actionable.
    # --------------------------------------------------

    def test_prior_day_serving_ticket_can_complete(self):

        client, member = self.actor(
            self.matrix(
                queue=("view", "edit"),
            ),
            locations=(self.north,),
        )

        ticket = self.north["ticket"]

        self.assert_status(
            self.counter_action(
                client, self.north, "call-next"
            ),
            200,
        )

        self.assert_status(
            self.ticket_action(
                client, ticket, "start"
            ),
            200,
        )

        yesterday = today_dhaka() - timedelta(days=1)

        Ticket.objects.filter(
            pk=ticket.pk,
        ).update(
            queue_date=yesterday,
        )

        self.assertNotIn(
            ticket.pk,
            self.ticket_ids(
                client,
                {"local_date": str(today_dhaka())},
            ),
        )

        self.assertIn(
            ticket.pk,
            self.ticket_ids(
                client,
                {"status": "SERVING"},
            ),
        )

        self.assert_status(
            self.ticket_action(
                client, ticket, "complete"
            ),
            200,
        )

    # --------------------------------------------------
    # 14. Immediate permission and scope revocation.
    # --------------------------------------------------

    def test_role_and_scope_revocation_without_relogin(self):

        grants = self.matrix(
            queue=("view", "edit"),
            reports=("view",),
        )

        client, member = self.actor(
            grants,
            locations=(self.north,),
        )

        self.assert_status(
            self.get(client, "tickets"),
            200,
        )

        role_url = self.url(
            f"roles/{member.role_config_id}"
        )

        response = self.owner_client.patch(
            role_url,
            {"permissions": empty_permissions()},
            format="json",
        )

        self.assert_status(response, 200)

        self.assert_status(
            self.get(client, "tickets"),
            403,
        )

        self.assert_status(
            self.get(client, "reports/overview"),
            403,
        )

        response = self.owner_client.patch(
            role_url,
            {"permissions": grants},
            format="json",
        )

        self.assert_status(response, 200)

        response = self.owner_client.patch(
            self.url(f"memberships/{member.pk}"),
            {
                "all_branches": False,
                "branch_ids": [],
            },
            format="json",
        )

        self.assert_status(response, 200)

        self.assert_status(
            self.get(client, "tickets"),
            403,
        )

        self.assert_status(
            self.get(client, "reports/overview"),
            403,
        )

        self.assert_status(
            self.counter_action(
                client, self.north, "call-next"
            ),
            403,
        )

    # --------------------------------------------------
    # 15. Corrupted nested tenant relationships.
    # --------------------------------------------------

    def test_inconsistent_ticket_relationship_cannot_leak(self):

        ticket = self.add_ticket(self.north)

        # Intentionally bypass validation in test DB.
        Ticket.objects.filter(
            pk=ticket.pk
        ).update(
            service_id=self.foreign["service"].pk,
            created_at=(
                timezone.now() - timedelta(days=1)
            ),
        )

        self.assertNotIn(
            ticket.pk,
            self.ticket_ids(self.owner_client),
        )

        report = self.get(
            self.owner_client,
            "reports/overview",
        )

        self.assert_status(report, 200)

        self.assertNotIn(
            self.foreign["service"].pk,
            {
                row["service_id"]
                for row in report.data["service_counts"]
            },
        )

        response = self.counter_action(
            self.owner_client,
            self.north,
            "call-next",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["id"],
            self.north["ticket"].pk,
        )

        ticket.refresh_from_db()

        self.assertEqual(
            ticket.status,
            Ticket.Status.WAITING,
        )

    # --------------------------------------------------
    # 16. Public customer flow remains independent.
    # --------------------------------------------------

    def test_public_join_track_cancel_and_display(self):

        client = APIClient()

        prefix = (
            f"public/{self.business.slug}/"
            f"{self.north['branch'].slug}"
        )

        self.assert_status(
            self.get(client, f"{prefix}/services"),
            200,
        )

        response = self.post(
            client,
            f"{prefix}/join",
            {
                "branch_service_id":
                    self.north["offering"].pk,
                "request_id": str(uuid.uuid4()),
            },
        )

        self.assert_status(response, 201)

        token = response.data["tracking_token"]

        # Public response shape remains unchanged.
        self.assertNotIn(
            "local_date", response.data
        )

        self.assert_status(
            self.get(
                client, f"public/tickets/{token}"
            ),
            200,
        )

        self.assert_status(
            self.get(client, f"{prefix}/display"),
            200,
        )

        other_browser = APIClient()

        self.assert_status(
            self.post(
                other_browser,
                f"public/tickets/{token}/cancel",
            ),
            403,
        )

        response = self.post(
            client,
            f"public/tickets/{token}/cancel",
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.data["status"],
            Ticket.Status.CANCELLED,
        )

    # --------------------------------------------------
    # 17. Actual session authentication and CSRF.
    # --------------------------------------------------

    def test_queue_mutations_require_csrf(self):

        client = self.client_for(
            self.owner,
            self.business,
            enforce_csrf=True,
        )

        self.assert_status(
            self.get(client, "auth/csrf"),
            200,
        )

        path = self.url(
            f"counters/{self.north['counter'].pk}/call-next"
        )

        response = client.post(
            path,
            {},
            format="json",
        )

        self.assert_status(response, 403)

        self.north["ticket"].refresh_from_db()

        self.assertEqual(
            self.north["ticket"].status,
            Ticket.Status.WAITING,
        )

        csrf = client.cookies["csrftoken"].value

        response = client.post(
            path,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assert_status(response, 200)
