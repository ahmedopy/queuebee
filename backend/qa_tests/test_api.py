"""QueueBee multi-tenant API contract and functional regression tests.

Tests issue actual requests through Django's URL resolver + middleware + DRF views,
and assert HTTP outcomes AND database mutations. No user/dev database is used:
Django TestCase runs on an isolated, disposable test database.

Derived from the current QueueBee 12-model/34-route contract. Tests deliberately
expose missing branch-aware queue endpoints and stale single-branch code.
"""
import json
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions
from businesses.models import (
    Branch, BranchService, Business, Counter, CounterService,
    SaaSPlan, Service, Subscription,
)
from queues.models import Ticket, TicketEvent

PREFIX = "/api/v1/"
PASSWORD = "QueueBee@2026!Testing91"
NEW_PASSWORD = "QueueBee@2026!Testing92"
TEST_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "queuebee-isolated-api-tests",
    }
}


class APIHelpers:
    def fresh_client(self, *, user=None, business=None):
        client = Client(enforce_csrf_checks=True)
        if user is not None:
            client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
            session = client.session
            session["business_id"] = business.pk
            session.save()
        return client

    def as_owner(self):
        self.client = self.fresh_client(user=self.owner, business=self.business)
        return self.client

    def as_owner_two(self):
        self.client = self.fresh_client(user=self.owner_two, business=self.business_two)
        return self.client

    def as_staff(self):
        self.client = self.fresh_client(user=self.staff, business=self.business)
        return self.client

    def csrf(self, client=None):
        client = client or self.client
        if "csrftoken" not in client.cookies:
            result = client.get(PREFIX + "auth/csrf/")
            self.expect(result, 200)
        return client.cookies["csrftoken"].value

    def api(self, method, path, payload=None, *, client=None, csrf=True):
        client = client or self.client
        kwargs = {}
        if csrf and method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
            kwargs["HTTP_X_CSRFTOKEN"] = self.csrf(client)
        if method.upper() in ("POST", "PUT", "PATCH"):
            kwargs["data"] = json.dumps(payload if payload is not None else {})
            kwargs["content_type"] = "application/json"
        return getattr(client, method.lower())(PREFIX + path.lstrip("/"), **kwargs)

    def expect(self, response, code):
        expected = code if isinstance(code, (tuple, list, set)) else (code,)
        self.assertIn(
            response.status_code, expected,
            f"Expected {expected}; got HTTP {response.status_code} at "
            f"{response.request.get('PATH_INFO', '<unknown>')}\n"
            f"Response: {response.content[:1200].decode('utf-8', errors='replace')}",
        )
        return response

    def json_data(self, response):
        try:
            return response.json()
        except ValueError:
            self.fail(f"Response was not JSON: {response.content[:800]!r}")

    def rows(self, response):
        content = self.json_data(response)
        return content.get("results", []) if isinstance(content, dict) else content

    def new_ticket(self, *, branch=None, offering=None, counter=None, state=Ticket.Status.WAITING, browser=None, number=None):
        branch = branch or self.branch
        offering = offering or self.offering
        number = number or (Ticket.objects.filter(branch_service=offering).count() + 1)
        return Ticket.objects.create(
            business=branch.business,
            branch=branch,
            service=offering.service,
            branch_service=offering,
            queue_date=timezone.localdate(),
            number=number,
            prefix_snapshot=offering.token_prefix,
            request_id=uuid.uuid4(),
            browser_session_id=browser or uuid.uuid4(),
            status=state,
            counter=counter,
            called_at=timezone.now() if state in (Ticket.Status.CALLED, Ticket.Status.SERVING) else None,
            started_at=timezone.now() if state == Ticket.Status.SERVING else None,
        )


class SeededWorkspace(APIHelpers):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.starter = SaaSPlan.objects.create(
            code="STARTER", name="Starter", max_branches=1, max_counters=2, max_members=3,
        )
        cls.business_plan = SaaSPlan.objects.create(
            code="BUSINESS", name="Business", max_branches=3, max_counters=10, max_members=15,
        )
        cls.enterprise = SaaSPlan.objects.create(
            code="ENTERPRISE", name="Enterprise", max_branches=10, max_counters=50, max_members=100,
        )
        cls.owner = User.objects.create_user(email="owner-a@queuebee.test", password=PASSWORD)
        cls.owner_two = User.objects.create_user(email="owner-b@queuebee.test", password=PASSWORD)
        cls.staff = User.objects.create_user(email="staff-a@queuebee.test", password=PASSWORD)
        cls.manager = User.objects.create_user(email="manager-a@queuebee.test", password=PASSWORD)
        cls.business = Business.objects.create(name="QA A", slug="qa-business-a", owner=cls.owner)
        cls.business_two = Business.objects.create(name="QA B", slug="qa-business-b", owner=cls.owner_two)
        Subscription.objects.create(business=cls.business, plan=cls.business_plan, status="ACTIVE")
        Subscription.objects.create(business=cls.business_two, plan=cls.starter, status="ACTIVE")
        # Seed the authoritative v9 system roles.
        for business in (cls.business, cls.business_two):

            for code, name in (
                ("MANAGER", "Manager"),
                ("STAFF", "Staff"),
            ):

                BusinessRole.objects.get_or_create(
                    business=business,
                    code=code,
                    defaults={
                        "name": name,
                        "is_system": True,
                        "permissions": default_permissions(code),
                    },
                )

        Membership.objects.create(
            user=cls.owner,
            business=cls.business,
            role="OWNER",
            all_branches=True,
        )

        Membership.objects.create(
            user=cls.owner_two,
            business=cls.business_two,
            role="OWNER",
            all_branches=True,
        )
        cls.branch = Branch.objects.create(business=cls.business, name="North", slug="north")
        cls.branch_other = Branch.objects.create(business=cls.business, name="South", slug="south")
        cls.foreign_branch = Branch.objects.create(business=cls.business_two, name="East", slug="east")
        # Configure actual roles and explicit branch scope.
        for user, code in (
            (cls.staff, "STAFF"),
            (cls.manager, "MANAGER"),
        ):

            role_config = BusinessRole.objects.get(
                business=cls.business,
                code=code,
            )

            member = Membership.objects.create(
                user=user,
                business=cls.business,
                role=code,
                role_config=role_config,
                branch=cls.branch,
                all_branches=False,
            )

            MembershipBranch.objects.create(
                membership=member,
                branch=cls.branch,
            )
        cls.service = Service.objects.create(business=cls.business, name="Haircut", slug="haircut")
        cls.service_two = Service.objects.create(business=cls.business_two, name="Deposit", slug="deposit")
        cls.offering = BranchService.objects.create(
            branch=cls.branch, service=cls.service, token_prefix="H",
        )
        cls.offering_other = BranchService.objects.create(
            branch=cls.branch_other, service=cls.service, token_prefix="S",
        )
        cls.foreign_offering = BranchService.objects.create(
            branch=cls.foreign_branch, service=cls.service_two, token_prefix="D",
        )
        cls.counter = Counter.objects.create(
            business=cls.business, branch=cls.branch, number=1, label="Desk 1", is_open=True,
        )
        cls.counter_other = Counter.objects.create(
            business=cls.business, branch=cls.branch_other, number=1, label="Desk 1", is_open=True,
        )
        cls.foreign_counter = Counter.objects.create(
            business=cls.business_two, branch=cls.foreign_branch, number=1, label="Desk 1", is_open=True,
        )
        CounterService.objects.create(counter=cls.counter, branch_service=cls.offering)
        CounterService.objects.create(counter=cls.counter_other, branch_service=cls.offering_other)
        CounterService.objects.create(counter=cls.foreign_counter, branch_service=cls.foreign_offering)


    def setUp(self):
        from django.core.cache import cache

        # Reset throttle counters between isolated tests.
        cache.clear()

        self.as_owner()



@override_settings(CACHES=TEST_CACHE)
class CoreAuthTests(SeededWorkspace, TestCase):
    def test_01_csrf_cookie(self):
        guest = self.fresh_client()
        r = self.expect(self.api("GET", "auth/csrf/", client=guest), 200)
        self.assertIn("csrftoken", guest.cookies)
        self.assertIn("detail", self.json_data(r))

    def test_02_register_business_persists_four_models_and_session(self):
        guest = self.fresh_client()
        before = get_user_model().objects.count()
        r = self.expect(self.api("POST", "auth/register-business/", {
            "email": "signup-new@queuebee.test", "password": PASSWORD,
            "business_name": "Sign Up", "business_slug": "signup-qa", "plan_code": "STARTER",
        }, client=guest), 201)
        data = self.json_data(r)
        self.assertIn("business_code", data["business"])
        self.assertEqual(get_user_model().objects.count(), before + 1)
        created = Business.objects.get(slug="signup-qa")
        self.assertTrue(Membership.objects.filter(business=created, role="OWNER").exists())
        self.assertEqual(created.subscription.plan.code, "STARTER")
        self.expect(self.api("GET", "auth/me/", client=guest), 200)

    def test_03_register_requires_csrf(self):
        guest = self.fresh_client()
        r = self.api("POST", "auth/register-business/", {
            "email": "badcsrf@queuebee.test", "password": PASSWORD,
            "business_name": "Bad CSRF", "business_slug": "badcsrf", "plan_code": "STARTER",
        }, client=guest, csrf=False)
        self.expect(r, 403)
        self.assertFalse(Business.objects.filter(slug="badcsrf").exists())

    def test_04_login_and_me(self):
        guest = self.fresh_client()
        r = self.expect(self.api("POST", "auth/login/", {
            "business_code": self.business.business_code,
            "email": self.owner.email, "password": PASSWORD,
        }, client=guest), 200)
        self.assertEqual(self.json_data(r)["business_id"], self.business.pk)
        data = self.json_data(self.expect(self.api("GET", "auth/me/", client=guest), 200))
        self.assertEqual(data["email"], self.owner.email)
        self.assertEqual(data["business_id"], self.business.pk)

    def test_05_wrong_business_code_fails_login(self):
        guest = self.fresh_client()
        r = self.api("POST", "auth/login/", {
            "business_code": self.business_two.business_code,
            "email": self.owner.email, "password": PASSWORD,
        }, client=guest)
        self.expect(r, 401)
        self.assertNotIn("business_id", guest.session)

    def test_06_me_requires_login(self):
        guest = self.fresh_client()
        self.expect(self.api("GET", "auth/me/", client=guest), (401, 403))

    def test_07_change_password_preserves_session(self):
        r = self.expect(self.api("POST", "auth/change-password/", {
            "current_password": PASSWORD, "new_password": NEW_PASSWORD,
        }), 200)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertFalse(self.owner.must_change_password)
        self.expect(self.api("GET", "auth/me/"), 200)

    def test_08_invalid_current_password_rejected(self):
        r = self.api("POST", "auth/change-password/", {
            "current_password": "wrong", "new_password": NEW_PASSWORD,
        })
        self.expect(r, 400)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))

    def test_09_logout_revokes_session(self):
        self.expect(self.api("POST", "auth/logout/"), 200)
        self.expect(self.api("GET", "auth/me/"), (401, 403))


@override_settings(CACHES=TEST_CACHE)
class BusinessesTests(SeededWorkspace, TestCase):
    def test_01_business_list_only_memberships(self):
        rows = self.rows(self.expect(self.api("GET", "businesses/"), 200))
        ids = {r["id"] for r in rows}
        self.assertIn(self.business.pk, ids)
        self.assertNotIn(self.business_two.pk, ids)

    def test_02_business_create(self):
        r = self.expect(self.api("POST", "businesses/", {
            "name": "Another QA", "slug": "another-qa", "plan_code": "STARTER",
        }), 201)
        created = Business.objects.get(slug="another-qa")
        self.assertEqual(self.json_data(r)["id"], created.pk)
        self.assertTrue(Subscription.objects.filter(business=created).exists())

    def test_03_plans_list(self):
        rows = self.rows(self.expect(self.api("GET", "plans/"), 200))
        self.assertEqual({r["code"] for r in rows}, {"STARTER", "BUSINESS", "ENTERPRISE"})

    def test_04_subscription_details(self):
        info = self.json_data(self.expect(self.api("GET", "subscription/"), 200))
        self.assertEqual(info["plan_code"], "BUSINESS")
        self.assertEqual(info["usage"]["branches"], 2)

    def test_05_upgrade_subscription(self):
        self.as_owner_two()
        result = self.api("POST", "subscription/change-plan/", {
            "business_id": self.business_two.pk, "plan_code": "BUSINESS",
        })
        self.expect(result, 200)
        self.business_two.subscription.refresh_from_db()
        self.assertEqual(self.business_two.subscription.plan.code, "BUSINESS")

    def test_06_downgrade_over_quota_rejected(self):
        r = self.api("POST", "subscription/change-plan/", {
            "business_id": self.business.pk, "plan_code": "STARTER",
        })
        self.expect(r, 409)
        self.business.subscription.refresh_from_db()
        self.assertEqual(self.business.subscription.plan.code, "BUSINESS")

    def test_07_branch_list_scoped(self):
        rows = self.rows(self.expect(self.api("GET", f"branches/?business={self.business.pk}"), 200))
        ids = {r["id"] for r in rows}
        self.assertIn(self.branch.pk, ids)
        self.assertNotIn(self.foreign_branch.pk, ids)

    def test_08_branch_create_persists(self):
        r = self.api("POST", "branches/", {"name": "West", "slug": "west", "address": "Main Road"})
        self.expect(r, 201)
        created = Branch.objects.get(business=self.business, slug="west")
        self.assertEqual(self.json_data(r)["id"], created.pk)

    def test_09_branch_retrieve(self):
        r = self.expect(self.api("GET", f"branches/{self.branch.pk}/"), 200)
        self.assertEqual(self.json_data(r)["name"], "North")

    def test_10_branch_put(self):
        r = self.api("PUT", f"branches/{self.branch.pk}/", {
            "name": "North Plus", "slug": "north", "address": "Zone 1", "is_active": True,
        })
        self.expect(r, 200)
        self.branch.refresh_from_db()
        self.assertEqual(self.branch.name, "North Plus")

    def test_11_branch_patch(self):
        r = self.api("PATCH", f"branches/{self.branch.pk}/", {"address": "New Address"})
        self.expect(r, 200)
        self.branch.refresh_from_db()
        self.assertEqual(self.branch.address, "New Address")

    def test_12_branch_delete_unused(self):
        unused = Branch.objects.create(business=self.business, name="Unused", slug="unused", is_active=False)
        self.expect(self.api("DELETE", f"branches/{unused.pk}/"), 204)
        self.assertFalse(Branch.objects.filter(pk=unused.pk).exists())

    def test_13_branch_quota_rejected(self):
        self.as_owner_two()
        r = self.api("POST", "branches/", {"name": "Extra", "slug": "extra"})
        self.expect(r, 409)
        self.assertFalse(Branch.objects.filter(business=self.business_two, slug="extra").exists())

    def test_14_business_param_cannot_switch_tenant(self):
        r = self.api("GET", f"branches/?business={self.business_two.pk}")
        self.expect(r, 403)

    def test_15_other_business_detail_not_exposed(self):
        r = self.api("GET", f"branches/{self.foreign_branch.pk}/")
        self.expect(r, (403, 404))

    def test_16_service_list(self):
        rows = self.rows(self.expect(self.api("GET", "services/"), 200))
        self.assertIn(self.service.pk, {r["id"] for r in rows})

    def test_17_service_create_and_read(self):
        r = self.expect(self.api("POST", "services/", {
            "name": "Spa", "slug": "spa", "description": "Quiet room",
        }), 201)
        created = Service.objects.get(business=self.business, slug="spa")
        self.expect(self.api("GET", f"services/{created.pk}/"), 200)

    def test_18_service_put_patch_delete(self):
        item = Service.objects.create(business=self.business, name="Nails", slug="nails")
        self.expect(self.api("PUT", f"services/{item.pk}/", {
            "name": "Nails Plus", "slug": "nails", "description": "Full service", "is_active": True,
        }), 200)
        self.expect(self.api("PATCH", f"services/{item.pk}/", {"description": "Updated"}), 200)
        item.refresh_from_db()
        self.assertEqual(item.description, "Updated")
        self.expect(self.api("DELETE", f"services/{item.pk}/"), 204)
        self.assertFalse(Service.objects.filter(pk=item.pk).exists())

    def test_19_branchservice_list(self):
        rows = self.rows(self.expect(self.api("GET", "branch-services/"), 200))
        self.assertIn(self.offering.pk, {r["id"] for r in rows})

    def test_20_branchservice_create_retrieve_update_delete(self):
        service = Service.objects.create(business=self.business, name="Facial", slug="facial")
        r = self.expect(self.api("POST", "branch-services/", {
            "branch": self.branch.pk, "service": service.pk, "token_prefix": "F",
        }), 201)
        offering = BranchService.objects.get(branch=self.branch, service=service)
        self.expect(self.api("GET", f"branch-services/{offering.pk}/"), 200)
        self.expect(self.api("PUT", f"branch-services/{offering.pk}/", {
            "branch": self.branch.pk, "service": service.pk, "token_prefix": "F", "is_active": True,
        }), 200)
        self.expect(self.api("PATCH", f"branch-services/{offering.pk}/", {"is_active": False}), 200)
        offering.refresh_from_db()
        self.assertFalse(offering.is_active)
        self.expect(self.api("DELETE", f"branch-services/{offering.pk}/"), 204)
        self.assertFalse(BranchService.objects.filter(pk=offering.pk).exists())

    def test_21_cross_business_branchservice_rejected(self):
        r = self.api("POST", "branch-services/", {
            "branch": self.branch.pk, "service": self.service_two.pk, "token_prefix": "X",
        })
        self.expect(r, (400, 403))
        self.assertFalse(BranchService.objects.filter(branch=self.branch, service=self.service_two).exists())

    def test_22_counter_list(self):
        rows = self.rows(self.expect(self.api("GET", "counters/"), 200))
        self.assertIn(self.counter.pk, {r["id"] for r in rows})

    def test_23_counter_create_retrieve_update_delete(self):
        r = self.expect(self.api("POST", "counters/", {
            "branch": self.branch.pk, "number": 2, "label": "Desk Two", "is_open": False,
        }), 201)
        obj = Counter.objects.get(branch=self.branch, number=2)
        self.expect(self.api("GET", f"counters/{obj.pk}/"), 200)
        self.expect(self.api("PUT", f"counters/{obj.pk}/", {
            "branch": self.branch.pk, "number": 2, "label": "Desk Two Updated",
            "is_active": True, "is_open": False,
        }), 200)
        self.expect(self.api("PATCH", f"counters/{obj.pk}/", {"label": "Final Desk"}), 200)
        obj.refresh_from_db()
        self.assertEqual(obj.label, "Final Desk")
        self.expect(self.api("DELETE", f"counters/{obj.pk}/"), 204)
        self.assertFalse(Counter.objects.filter(pk=obj.pk).exists())

    def test_24_counter_quota_rejected(self):
        self.as_owner_two()
        self.expect(self.api("POST", "counters/", {
            "branch": self.foreign_branch.pk, "number": 2, "label": "Two",
        }), 201)
        self.expect(self.api("POST", "counters/", {
            "branch": self.foreign_branch.pk, "number": 3, "label": "Three",
        }), 409)
        self.assertFalse(Counter.objects.filter(branch=self.foreign_branch, number=3).exists())

    def test_25_counterservice_list(self):
        rows = self.rows(self.expect(self.api("GET", "counter-services/"), 200))
        self.assertTrue(rows)

    def test_26_counterservice_create_retrieve_update_delete(self):
        extra = Counter.objects.create(business=self.business, branch=self.branch, number=2, label="Extra")
        r = self.expect(self.api("POST", "counter-services/", {
            "counter": extra.pk, "branch_service": self.offering.pk,
        }), 201)
        mapping = CounterService.objects.get(counter=extra, branch_service=self.offering)
        self.expect(self.api("GET", f"counter-services/{mapping.pk}/"), 200)
        self.expect(self.api("PUT", f"counter-services/{mapping.pk}/", {
            "counter": extra.pk, "branch_service": self.offering.pk, "is_active": True,
        }), 200)
        self.expect(self.api("PATCH", f"counter-services/{mapping.pk}/", {"is_active": False}), 200)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)
        self.expect(self.api("DELETE", f"counter-services/{mapping.pk}/"), 204)
        self.assertFalse(CounterService.objects.filter(pk=mapping.pk).exists())

    def test_27_crossbranch_counterservice_rejected(self):
        r = self.api("POST", "counter-services/", {
            "counter": self.counter.pk, "branch_service": self.offering_other.pk,
        })
        self.expect(r, (400, 403))
        self.assertFalse(CounterService.objects.filter(counter=self.counter, branch_service=self.offering_other).exists())

    def test_28_staff_branch_visibility(self):
        self.as_staff()
        rows = self.rows(self.expect(self.api("GET", "branches/"), 200))
        self.assertEqual({r["id"] for r in rows}, {self.branch.pk})

    def test_29_staff_cannot_create_branch(self):
        self.as_staff()
        r = self.api("POST", "branches/", {"name": "Denied", "slug": "denied"})
        self.expect(r, 403)
        self.assertFalse(Branch.objects.filter(business=self.business, slug="denied").exists())

    def test_30_staff_counter_edit_respects_assigned_scope(self):

        self.as_staff()

        # Staff can close an assigned counter.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter.pk}/",
                {"is_open": False},
            ),
            200,
        )

        self.counter.refresh_from_db()
        self.assertFalse(self.counter.is_open)

        # counters.edit permits configuration changes.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter.pk}/",
                {"label": "Updated Desk"},
            ),
            200,
        )

        self.counter.refresh_from_db()

        self.assertEqual(
            self.counter.label,
            "Updated Desk",
        )

        # Another branch's counter cannot be operated.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter_other.pk}/",
                {"is_open": False},
            ),
            (403, 404),
        )

        # Another branch's configuration is protected.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.counter_other.pk}/",
                {"label": "Unauthorized"},
            ),
            (403, 404),
        )

        self.counter_other.refresh_from_db()

        self.assertTrue(
            self.counter_other.is_open
        )

        self.assertEqual(
            self.counter_other.label,
            "Desk 1",
        )

        # Another tenant's counter is protected.
        self.expect(
            self.api(
                "PATCH",
                f"counters/{self.foreign_counter.pk}/",
                {"label": "Unauthorized"},
            ),
            (403, 404),
        )

        self.foreign_counter.refresh_from_db()

        self.assertEqual(
            self.foreign_counter.label,
            "Desk 1",
        )


@override_settings(CACHES=TEST_CACHE)
class AccountsTests(SeededWorkspace, TestCase):
    def test_01_memberships_list(self):
        rows = self.rows(self.expect(self.api("GET", "memberships/"), 200))
        self.assertIn(self.staff.pk, {r["user"] for r in rows})

    def test_02_owner_provisions_staff_with_branch(self):
        r = self.expect(self.api("POST", "memberships/", {
            "email": "new-staff@queuebee.test", "temporary_password": PASSWORD,
            "role": "STAFF", "branch": self.branch.pk,
        }), 201)
        member = Membership.objects.get(user__email="new-staff@queuebee.test")
        self.assertEqual(member.branch_id, self.branch.pk)
        self.assertTrue(member.user.must_change_password)

    def test_03_owner_provisions_manager(self):
        r = self.expect(self.api("POST", "memberships/", {
            "email": "new-manager@queuebee.test", "temporary_password": PASSWORD,
            "role": "MANAGER",
        }), 201)
        member = Membership.objects.get(user__email="new-manager@queuebee.test")
        self.assertTrue(member.user.must_change_password)

    def test_04_update_team_member_role(self):
        member = Membership.objects.get(user=self.staff, business=self.business)
        r = self.api("PATCH", f"memberships/{member.pk}/", {"role": "MANAGER"})
        self.expect(r, 200)
        member.refresh_from_db()
        self.assertEqual(member.role, "MANAGER")

    def test_05_delete_team_membership_disables(self):
        member = Membership.objects.get(user=self.staff, business=self.business)
        self.expect(self.api("DELETE", f"memberships/{member.pk}/"), 204)
        member.refresh_from_db()
        self.assertFalse(member.is_active)

    def test_06_staff_cannot_create_team(self):
        self.as_staff()
        r = self.api("POST", "memberships/", {
            "email": "malicious@queuebee.test", "temporary_password": PASSWORD,
            "role": "MANAGER",
        })
        self.expect(r, 403)

    def test_07_owner_membership_is_immutable(self):
        member = Membership.objects.get(user=self.owner, business=self.business)
        self.expect(self.api("PATCH", f"memberships/{member.pk}/", {"role": "STAFF"}), 403)
        self.expect(self.api("DELETE", f"memberships/{member.pk}/"), 403)

    def test_08_member_plan_quota_rejected(self):
        self.as_owner_two()
        for i in range(2):
            self.expect(self.api("POST", "memberships/", {
                "email": f"member{i}@queuebee.test", "temporary_password": PASSWORD,
                "role": "STAFF",
            }), 201)
        self.expect(self.api("POST", "memberships/", {
            "email": "fourth@queuebee.test", "temporary_password": PASSWORD,
            "role": "STAFF",
        }), 409)
        self.assertFalse(get_user_model().objects.filter(email="fourth@queuebee.test").exists())

    def test_09_duplicate_email_rejected(self):
        r = self.api("POST", "memberships/", {
            "email": self.owner_two.email, "temporary_password": PASSWORD,
            "role": "STAFF",
        })
        self.expect(r, (400, 409))


@override_settings(CACHES=TEST_CACHE)
class QueuesTests(SeededWorkspace, TestCase):
    def test_01_public_branch_services(self):
        guest = self.fresh_client()
        url = f"public/{self.business.slug}/{self.branch.slug}/services/"
        r = self.expect(self.api("GET", url, client=guest), 200)
        self.assertTrue(self.json_data(r))

    def test_02_public_branch_join_creates_ticket_event(self):
        guest = self.fresh_client()
        url = f"public/{self.business.slug}/{self.branch.slug}/join/"
        r = self.expect(self.api("POST", url, {
            "branch_service_id": self.offering.pk, "request_id": str(uuid.uuid4()),
        }, client=guest), 201)
        data = self.json_data(r)
        ticket = Ticket.objects.get(tracking_token=data["tracking_token"])
        self.assertEqual(ticket.branch_id, self.branch.pk)
        self.assertTrue(ticket.events.filter(to_status="WAITING").exists())

    def test_03_public_ticket_tracking(self):
        ticket = self.new_ticket()
        guest = self.fresh_client()
        r = self.expect(self.api("GET", f"public/tickets/{ticket.tracking_token}/", client=guest), 200)
        self.assertEqual(self.json_data(r)["status"], "WAITING")

    def test_04_public_cancel_from_original_browser(self):
        browser = uuid.uuid4()
        ticket = self.new_ticket(browser=browser)
        guest = self.fresh_client()
        session = guest.session
        session["queuebee_browser_uuid"] = str(browser)
        session.save()
        self.expect(self.api("POST", f"public/tickets/{ticket.tracking_token}/cancel/", client=guest), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "CANCELLED")
        self.assertTrue(ticket.events.filter(to_status="CANCELLED").exists())

    def test_05_public_cancel_rejects_other_browser(self):
        ticket = self.new_ticket()
        guest = self.fresh_client()
        self.expect(self.api("POST", f"public/tickets/{ticket.tracking_token}/cancel/", client=guest), 403)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "WAITING")

    def test_06_ticket_list(self):
        ticket = self.new_ticket()
        r = self.expect(self.api("GET", "tickets/"), 200)
        self.assertIn(ticket.pk, {item["id"] for item in self.rows(r)})

    def test_07_ticket_list_isolates_branches(self):
        one = self.new_ticket()
        two = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        r = self.expect(self.api("GET", f"tickets/?branch={self.branch.pk}"), 200)
        ids = {item["id"] for item in self.rows(r)}
        self.assertEqual(ids, {one.pk}, "Branch-filtered ticket API leaked another branch's ticket")

    def test_08_queue_summary_isolates_branches(self):
        self.new_ticket()
        self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        r = self.expect(self.api("GET", f"queue/summary/?branch={self.branch.pk}"), 200)
        self.assertEqual(self.json_data(r)["waiting"], 1)

    def test_09_counter_open_close(self):
        self.expect(self.api("POST", f"counters/{self.counter.pk}/close/"), 200)
        self.counter.refresh_from_db()
        self.assertFalse(self.counter.is_open)
        self.expect(self.api("POST", f"counters/{self.counter.pk}/open/"), 200)
        self.counter.refresh_from_db()
        self.assertTrue(self.counter.is_open)

    def test_10_call_next_assigns_correct_branch(self):
        ticket = self.new_ticket()
        r = self.expect(self.api("POST", f"counters/{self.counter.pk}/call-next/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "CALLED")
        self.assertEqual(ticket.counter_id, self.counter.pk)
        self.assertTrue(TicketEvent.objects.filter(ticket=ticket, to_status="CALLED").exists())

    def test_11_call_next_cannot_steal_other_branch(self):
        ticket = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        r = self.api("POST", f"counters/{self.counter.pk}/call-next/")
        self.expect(r, (400, 404, 409))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "WAITING")

    def test_12_start_called_ticket(self):
        ticket = self.new_ticket(counter=self.counter, state=Ticket.Status.CALLED)
        self.expect(self.api("POST", f"tickets/{ticket.pk}/start/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "SERVING")
        self.assertTrue(ticket.events.filter(to_status="SERVING").exists())

    def test_13_complete_serving_ticket(self):
        ticket = self.new_ticket(counter=self.counter, state=Ticket.Status.SERVING)
        self.expect(self.api("POST", f"tickets/{ticket.pk}/complete/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "COMPLETED")
        self.assertTrue(ticket.events.filter(to_status="COMPLETED").exists())

    def test_14_no_show_called_ticket(self):
        ticket = self.new_ticket(counter=self.counter, state=Ticket.Status.CALLED)
        self.expect(self.api("POST", f"tickets/{ticket.pk}/no-show/"), 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "NO_SHOW")
        self.assertTrue(ticket.events.filter(to_status="NO_SHOW").exists())

    def test_15_invalid_status_transition_rejected(self):
        ticket = self.new_ticket(counter=self.counter, state=Ticket.Status.CALLED)
        self.expect(self.api("POST", f"tickets/{ticket.pk}/complete/"), (400, 409))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "CALLED")

    def test_16_staff_cannot_call_other_branch_counter(self):
        self.as_staff()
        ticket = self.new_ticket(branch=self.branch_other, offering=self.offering_other)
        r = self.api("POST", f"counters/{self.counter_other.pk}/call-next/")
        self.expect(r, (403, 404))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "WAITING")

    def test_17_public_display_branch_endpoint(self):
        guest = self.fresh_client()
        url = f"public/{self.business.slug}/{self.branch.slug}/display/"
        self.expect(self.api("GET", url, client=guest), 200)

    def test_18_queue_days_endpoint_required_by_frontend(self):
        self.expect(self.api("GET", f"queue-days/?business={self.business.pk}"), 200)

    def test_19_reports_overview_endpoint_required_by_frontend(self):
        self.expect(self.api("GET", f"reports/overview/?business={self.business.pk}"), 200)
