"""QueueBee Chunk 12B: tenant, branch, and role security regression tests.

Place at: backend/qa_tests/test_security_roles.py
Run:      python manage.py test qa_tests.test_security_roles --verbosity 2

These tests use Django's disposable test database and the existing
qa_tests.test_api.SeededWorkspace fixture.  No production code changes.

Scope: explicit authorization and disclosure checks. They are not a
penetration test and do not prove every possible authorization rule.
"""
import json

from django.core.cache import cache
from django.test import TestCase, override_settings

from accounts.models import Membership
from businesses.models import Branch, Service
from queues.models import Ticket, TicketEvent
from queues.services import today_dhaka
from qa_tests.test_api import SeededWorkspace, TEST_CACHE


@override_settings(CACHES=TEST_CACHE)
class RoleAndTenantSecurityTests(SeededWorkspace, TestCase):
    def setUp(self):
        # Clear rate-limit state before force_login; clearing after could
        # invalidate sessions if a cache-backed session engine is used.
        cache.clear()
        super().setUp()

    def test_01_staff_cannot_promote_themselves_to_owner(self):
        member = Membership.objects.get(user=self.staff, business=self.business)
        self.as_staff()

        self.expect(self.api("PATCH", f"memberships/{member.pk}/", {
            "role": "OWNER", "is_active": True,
        }), 403)
        member.refresh_from_db()
        self.assertEqual(member.role, Membership.Role.STAFF)
        self.assertTrue(member.is_active)

    def test_02_branch_manager_cannot_create_global_configuration(self):
        self.client = self.fresh_client(user=self.manager, business=self.business)
        before_branches = Branch.objects.filter(business=self.business).count()
        before_services = Service.objects.filter(business=self.business).count()

        self.expect(self.api("POST", "branches/", {
            "name": "Unauthorized North 2", "slug": "unauthorized-north-2",
        }), 403)
        self.expect(self.api("POST", "services/", {
            "name": "Unauthorized Service", "slug": "unauthorized-service",
        }), 403)

        self.assertEqual(Branch.objects.filter(business=self.business).count(), before_branches)
        self.assertEqual(Service.objects.filter(business=self.business).count(), before_services)

    def test_03_staff_cannot_change_subscription_plan(self):
        previous_plan_id = self.business.subscription.plan_id
        self.as_staff()
        self.expect(self.api("POST", "subscription/change-plan/", {
            "business_id": self.business.pk,
            "plan_code": "ENTERPRISE",
        }), 403)
        self.business.subscription.refresh_from_db()
        self.assertEqual(self.business.subscription.plan_id, previous_plan_id)

    def test_04_other_business_owner_cannot_modify_our_configuration_or_counter(self):
        self.as_owner_two()
        original_name = self.branch.name
        original_service_name = self.service.name
        self.counter.refresh_from_db()
        initial_open = self.counter.is_open

        self.expect(self.api("PATCH", f"branches/{self.branch.pk}/", {
            "name": "Tampered Branch",
        }), (403, 404))
        self.expect(self.api("PATCH", f"services/{self.service.pk}/", {
            "name": "Tampered Service",
        }), (403, 404))
        self.expect(self.api("POST", f"counters/{self.counter.pk}/close/"), (403, 404))

        self.branch.refresh_from_db()
        self.service.refresh_from_db()
        self.counter.refresh_from_db()
        self.assertEqual(self.branch.name, original_name)
        self.assertEqual(self.service.name, original_service_name)
        self.assertEqual(self.counter.is_open, initial_open)

    def test_05_branch_manager_cannot_act_on_another_branch_ticket_or_counter(self):
        ticket = self.new_ticket(
            branch=self.branch_other,
            offering=self.offering_other,
            counter=self.counter_other,
            state=Ticket.Status.CALLED,
        )
        events_before = TicketEvent.objects.filter(ticket=ticket).count()
        self.client = self.fresh_client(user=self.manager, business=self.business)

        self.expect(self.api("POST", f"tickets/{ticket.pk}/start/"), (403, 404))
        self.expect(self.api("POST", f"counters/{self.counter_other.pk}/close/"), (403, 404))

        ticket.refresh_from_db()
        self.counter_other.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CALLED)
        self.assertTrue(self.counter_other.is_open)
        self.assertEqual(TicketEvent.objects.filter(ticket=ticket).count(), events_before)

    def test_06_revoked_membership_immediately_loses_workspace_access(self):
        ticket = self.new_ticket()
        self.as_staff()  # Session established before revocation.
        member = Membership.objects.get(user=self.staff, business=self.business)
        member.is_active = False
        member.save(update_fields=["is_active"])

        self.expect(self.api("GET", "branches/"), 403)
        self.expect(self.api("GET", "tickets/"), 403)
        self.expect(self.api("POST", f"counters/{self.counter.pk}/call-next/"), 403)

        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING)
        self.assertFalse(ticket.events.filter(to_status=Ticket.Status.CALLED).exists())

    def test_07_business_query_parameter_cannot_switch_staff_workspace(self):
        self.as_staff()
        other_id = self.business_two.pk
        other_branch = self.foreign_branch.pk

        paths = (
            f"branches/?business={other_id}",
            f"tickets/?business={other_id}&branch={other_branch}",
            f"queue/summary/?business={other_id}&branch={other_branch}",
            f"reports/overview/?business={other_id}&branch={other_branch}",
        )
        for path in paths:
            with self.subTest(path=path):
                self.expect(self.api("GET", path), (403, 404))

    def test_08_public_tv_display_does_not_mix_branches_or_businesses(self):
        north_called = self.new_ticket(
            branch=self.branch, offering=self.offering,
            counter=self.counter, state=Ticket.Status.CALLED,
        )
        north_waiting = self.new_ticket(branch=self.branch, offering=self.offering)
        south_called = self.new_ticket(
            branch=self.branch_other, offering=self.offering_other,
            counter=self.counter_other, state=Ticket.Status.CALLED,
        )
        south_waiting = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        foreign_waiting = self.new_ticket(branch=self.foreign_branch, offering=self.foreign_offering)
        Ticket.objects.filter(pk__in=[
            north_called.pk, north_waiting.pk,
            south_called.pk, south_waiting.pk, foreign_waiting.pk,
        ]).update(queue_date=today_dhaka())

        guest = self.fresh_client()
        north_response = self.expect(self.api(
            "GET", f"public/{self.business.slug}/{self.branch.slug}/display/",
            client=guest,
        ), 200)
        body = self.json_data(north_response)
        self.assertEqual(body["branch"]["slug"], self.branch.slug)
        self.assertEqual(body["business"]["slug"], self.business.slug)
        visible = json.dumps({"now_serving": body["now_serving"], "up_next": body["up_next"]})

        for ticket in (north_called, north_waiting):
            self.assertIn(ticket.display_token, visible)
        for ticket in (south_called, south_waiting, foreign_waiting):
            self.assertNotIn(ticket.display_token, visible)
