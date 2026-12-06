import os
import re

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import (
    Membership,
    MembershipBranch,
    BusinessRole,
)

from businesses.models import (
    Branch,
    BranchService,
    Counter,
    CounterService,
    Service,
)

from businesses.services import build_business
from queues.models import Ticket, TicketEvent

from browser_tests import test_real_life_acceptance as rlat


class RBACAcceptanceTests(rlat.RealLifeAcceptanceTests):

    test_complete_real_life_business_journey = None

    WAIT = 60000
    ROLE_NAME = "Queue Reviewer"
    CUSTOM_PASSWORD = "QueueBeeReviewer!2026"

    def setUp(self):
        super().setUp()

        User = get_user_model()

        self.emails["CUSTOM"] = (
            f"reviewer-{self.suffix}@queuebee.test"
        )

        self.owner_user = User.objects.create_user(
            email=self.emails["OWNER"],
            password=rlat.OWNER_PASSWORD,
        )

        other_owner = User.objects.create_user(
            email=f"other-{self.suffix}@queuebee.test",
            password=rlat.OWNER_PASSWORD,
        )

        self.business_a = build_business(
            self.owner_user,
            name="RBAC Workspace A",
            slug=self.slug,
            plan_code="BUSINESS",
        )

        self.business_b = build_business(
            other_owner,
            name="RBAC Workspace B",
            slug=f"rbac-b-{self.suffix}",
            plan_code="BUSINESS",
        )

        self.foreign_business = build_business(
            other_owner,
            name="Foreign Workspace",
            slug=f"rbac-foreign-{self.suffix}",
            plan_code="BUSINESS",
        )

        self.business_code = self.business_a.business_code

        self.north, self.north_counter = self.make_branch(
            self.business_a, "North", "Haircut", "H"
        )

        self.south, self.south_counter = self.make_branch(
            self.business_a, "South", "Billing", "B"
        )

        self.east, self.east_counter = self.make_branch(
            self.business_b, "East", "Consultation", "C"
        )

        staff_role = BusinessRole.objects.get(
            business=self.business_b,
            code="STAFF",
        )

        member = Membership.objects.create(
            user=self.owner_user,
            business=self.business_b,
            role="STAFF",
            role_config=staff_role,
            branch=self.east,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=member,
            branch=self.east,
        )

    def make_branch(self, business, name, service_name, prefix):
        branch = Branch.objects.create(
            business=business,
            name=f"{name} Branch",
            slug=name.lower(),
        )

        service = Service.objects.create(
            business=business,
            name=service_name,
            slug=service_name.lower(),
        )

        offering = BranchService.objects.create(
            branch=branch,
            service=service,
            token_prefix=prefix,
        )

        counter = Counter.objects.create(
            business=business,
            branch=branch,
            number=1,
            label=f"{name} Desk",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=counter,
            branch_service=offering,
        )

        return branch, counter

    def browser_api(
        self, page, method, path,
        expected=200, data=None,
    ):
        headers = {}

        if method != "GET":
            csrf_response = page.request.get(
                "/api/v1/auth/csrf/"
            )

            self.assertEqual(csrf_response.status, 200)

            csrf = next(
                cookie["value"]
                for cookie in page.context.cookies()
                if cookie["name"] == "csrftoken"
            )

            headers = {
                "X-CSRFToken": csrf,
                "Origin": self._frontend_url,
            }

        kwargs = {
            "method": method,
            "headers": headers,
        }

        if data is not None:
            kwargs["data"] = data

        response = page.request.fetch(
            "/api/v1/" + path.lstrip("/"),
            **kwargs,
        )

        expected = (
            (expected,)
            if isinstance(expected, int)
            else expected
        )

        self.assertIn(
            response.status,
            expected,
            f"{method} {path}: "
            f"{response.status} {response.text()}",
        )

        if response.status == 204:
            return None

        return response.json()

    def effective(self, page):
        return self.browser_api(
            page, "GET", "permissions/effective/"
        )

    def assert_scope(self, page, ids, all_branches=False):
        access = self.effective(page)

        self.assertEqual(
            access["all_branches"],
            all_branches,
        )

        if all_branches:
            self.assertIsNone(access["branch_ids"])
        else:
            self.assertEqual(
                set(access["branch_ids"]),
                set(ids),
            )

    def open_roles(self, page):
        self.nav(page, "Team members")

        page.get_by_role(
            "tab",
            name="Roles & permissions",
            exact=True,
        ).click()

        expect(
            self.button(page, "Create role")
        ).to_be_visible(timeout=self.WAIT)

    def create_custom_role(self, owner):
        self.open_roles(owner)

        self.button(owner, "Create role").click()

        dialog = owner.get_by_role(
            "dialog",
            name="Create a custom role",
        )

        dialog.get_by_label("Role name").fill(
            self.ROLE_NAME
        )

        dialog.get_by_label(
            "Start with preset permissions"
        ).select_option("STAFF")

        dialog.get_by_label(
            "Live queue: edit", exact=True
        ).uncheck()

        dialog.get_by_label(
            "Counters: edit", exact=True
        ).uncheck()

        dialog.get_by_label(
            "Reports: view", exact=True
        ).check()

        self.button(dialog, "Create role").click()

        expect(dialog).to_have_count(
            0, timeout=self.WAIT
        )

        expect(
            self.row(owner, self.ROLE_NAME)
        ).to_be_visible(timeout=self.WAIT)

        roles = self.browser_api(
            owner, "GET", "roles/"
        )

        if isinstance(roles, dict):
            roles = roles["results"]

        role = next(
            item for item in roles
            if item["name"] == self.ROLE_NAME
        )

        self.custom_role_id = role["id"]
        self.custom_role_code = role["code"]

        self.assertTrue(
            role["permissions"]["queue"]["view"]
        )

        self.assertFalse(
            role["permissions"]["queue"]["edit"]
        )

        self.assertTrue(
            role["permissions"]["reports"]["view"]
        )

    def set_queue_permission(
        self, owner, action, enabled
    ):
        self.open_roles(owner)

        self.button(
            self.row(owner, self.ROLE_NAME),
            "Edit permissions",
        ).click()

        dialog = owner.get_by_role(
            "dialog",
            name=f"Edit {self.ROLE_NAME}",
        )

        dialog.get_by_label(
            f"Live queue: {action}",
            exact=True,
        ).set_checked(enabled)

        self.button(
            dialog, "Save permissions"
        ).click()

        expect(dialog).to_have_count(
            0, timeout=self.WAIT
        )

        role = self.browser_api(
            owner,
            "GET",
            f"roles/{self.custom_role_id}/",
        )

        self.assertEqual(
            role["permissions"]["queue"][action],
            enabled,
        )

    def select_branches(
        self, dialog, names, all_branches=False
    ):
        all_checkbox = dialog.get_by_role(
            "checkbox",
            name="All branches (including new branches)",
            exact=True,
        )

        all_checkbox.set_checked(all_branches)

        if all_branches:
            return

        checkboxes = dialog.locator(
            ".branch-access-fieldset input[type=checkbox]"
        )

        for checkbox in checkboxes.all()[1:]:
            checkbox.uncheck()

        for name in names:
            dialog.get_by_role(
                "checkbox",
                name=name,
                exact=True,
            ).check()

    def open_members(self, owner):
        self.nav(owner, "Team members")

        owner.get_by_role(
            "tab",
            name="Members",
            exact=True,
        ).click()

    def create_custom_member(self, owner):
        self.open_members(owner)

        self.header_button(
            owner, "Create team account"
        ).click()

        dialog = owner.get_by_role(
            "dialog",
            name="Create team account",
        )

        dialog.get_by_label("Email").fill(
            self.emails["CUSTOM"]
        )

        dialog.get_by_label(
            "Temporary password"
        ).fill(rlat.TEMP_PASSWORD)

        dialog.get_by_label("Role").select_option(
            label=self.ROLE_NAME
        )

        self.select_branches(
            dialog,
            ["North Branch", "South Branch"],
        )

        self.button(dialog, "Create login").click()

        expect(dialog).to_have_count(
            0, timeout=self.WAIT
        )

        row = self.row(
            owner, self.emails["CUSTOM"]
        )

        expect(row).to_contain_text(self.ROLE_NAME)
        expect(row).to_contain_text("North Branch")
        expect(row).to_contain_text("South Branch")

        self.button(
            owner, "Dismiss login details"
        ).click()

    def edit_custom_member(
        self, owner, branches,
        all_branches=False, role=None,
    ):
        self.open_members(owner)

        row = self.row(
            owner, self.emails["CUSTOM"]
        )

        self.button(row, "Edit").click()

        dialog = owner.get_by_role(
            "dialog",
            name="Edit team member",
        )

        if role is not None:
            dialog.get_by_label(
                "Role"
            ).select_option(role)

        self.select_branches(
            dialog, branches, all_branches
        )

        self.button(
            dialog, "Save changes"
        ).click()

        expect(dialog).to_have_count(
            0, timeout=self.WAIT
        )

    def create_future_branch(self, owner):
        self.nav(owner, "Branches")

        self.header_button(
            owner, "Add branch"
        ).click()

        dialog = owner.get_by_role(
            "dialog",
            name="Add a new branch",
        )

        dialog.get_by_label(
            "Branch name"
        ).fill("West Branch")

        dialog.get_by_label(
            "Branch slug"
        ).fill("west")

        self.button(
            dialog, "Create branch"
        ).click()

        expect(dialog).to_have_count(
            0, timeout=self.WAIT
        )

        expect(
            self.row(owner, "West Branch")
        ).to_be_visible(timeout=self.WAIT)

    def branch_selector(self, page):
        return page.get_by_role(
            "combobox",
            name="Selected branch",
        )

    def counter_card(self, page, desk):
        return page.locator(
            ".counter-card"
        ).filter(has_text=desk)

    def test_rbac_browser_journey(self):
        with sync_playwright() as playwright:

            browser = playwright.chromium.launch(
                headless=os.environ.get("QB_HEADLESS") == "1",
                slow_mo=int(
                    os.environ.get("QB_SLOW_MO", "100")
                ),
            )

            try:
                owner = self.new_page(
                    browser, "OWNER"
                )

                reviewer = self.new_page(
                    browser, "CUSTOM"
                )

                north_customer = self.new_page(
                    browser, "NORTH_CUSTOMER", mobile=True
                )

                south_customer = self.new_page(
                    browser, "SOUTH_CUSTOMER", mobile=True
                )

                # RB-01: Custom role creation.

                self.stage(
                    "RB-01",
                    "Owner creates custom read-only role",
                )

                self.login(
                    owner,
                    self.emails["OWNER"],
                    rlat.OWNER_PASSWORD,
                )

                self.assert_navigation(owner, "OWNER")
                self.create_custom_role(owner)
                self.stage_pass()

                # RB-02: Multi-branch assignment.

                self.stage(
                    "RB-02",
                    "Custom member with two branches",
                )

                self.create_custom_member(owner)

                self.login(
                    reviewer,
                    self.emails["CUSTOM"],
                    rlat.TEMP_PASSWORD,
                    first_login=True,
                    new_password=self.CUSTOM_PASSWORD,
                )

                self.assertEqual(
                    self.effective(reviewer)["role_code"],
                    self.custom_role_code,
                )

                self.assert_scope(
                    reviewer,
                    [self.north.pk, self.south.pk],
                )

                self.stage_pass()

                # RB-03: Read-only queue access.

                self.stage(
                    "RB-03",
                    "Real customers and read-only permissions",
                )

                self.customer_join(
                    north_customer,
                    "NORTH_CUSTOMER",
                    f"/q/{self.slug}/north",
                    "Haircut",
                    "H-001",
                )

                self.customer_join(
                    south_customer,
                    "SOUTH_CUSTOMER",
                    f"/q/{self.slug}/south",
                    "Billing",
                    "B-001",
                )

                self.open_queue(
                    reviewer, "North Branch"
                )

                expect(
                    self.ticket_card(
                        reviewer, "WAITING", "H-001"
                    )
                ).to_be_visible(timeout=self.WAIT)

                expect(
                    self.button(reviewer, "Call next")
                ).to_have_count(0)

                self.browser_api(
                    reviewer,
                    "POST",
                    f"counters/{self.north_counter.pk}/call-next/",
                    expected=403,
                    data={},
                )

                self.assert_tracking(
                    north_customer, "WAITING"
                )

                self.verify_reports(
                    reviewer,
                    {"Total tickets": 2},
                )

                self.stage_pass()

                # RB-04: Grant edit without reload.

                self.stage(
                    "RB-04",
                    "Live permission grant and ticket lifecycle",
                )

                self.open_queue(
                    reviewer, "North Branch"
                )

                self.set_queue_permission(
                    owner, "edit", True
                )

                reviewer.bring_to_front()

                expect(
                    self.button(reviewer, "Call next")
                ).to_be_enabled(timeout=self.WAIT)

                self.call_ticket(
                    reviewer,
                    "North Desk",
                    "H-001",
                    north_customer,
                )

                self.start_ticket(
                    reviewer,
                    "H-001",
                    north_customer,
                )

                self.complete_ticket(
                    reviewer,
                    "H-001",
                    north_customer,
                )

                self.assert_tracking(
                    south_customer, "WAITING"
                )

                self.stage_pass()

                # RB-05: Live branch reassignment.

                self.stage(
                    "RB-05",
                    "Remove branch access without reload",
                )

                selector = self.open_queue(
                    reviewer, "South Branch"
                )

                expect(
                    self.ticket_card(
                        reviewer, "WAITING", "B-001"
                    )
                ).to_be_visible(timeout=self.WAIT)

                self.edit_custom_member(
                    owner, ["North Branch"]
                )

                self.assert_scope(
                    reviewer, [self.north.pk]
                )

                reviewer.bring_to_front()

                expect(
                    selector.locator("option")
                ).to_have_text(
                    ["North Branch"],
                    timeout=self.WAIT,
                )

                expect(
                    self.counter_card(
                        reviewer, "South Desk"
                    )
                ).to_have_count(
                    0, timeout=self.WAIT
                )

                expect(
                    self.ticket_card(
                        reviewer, "WAITING", "B-001"
                    )
                ).to_have_count(
                    0, timeout=self.WAIT
                )

                self.browser_api(
                    reviewer,
                    "POST",
                    f"counters/{self.south_counter.pk}/call-next/",
                    expected=403,
                    data={},
                )

                self.stage_pass()

                # RB-06: Empty scope.

                self.stage(
                    "RB-06",
                    "Unassigned member has no queue access",
                )

                self.edit_custom_member(owner, [])

                self.assert_scope(reviewer, [])

                self.browser_api(
                    reviewer,
                    "GET",
                    "tickets/",
                    expected=403,
                )

                self.browser_api(
                    reviewer,
                    "GET",
                    "reports/overview/",
                    expected=403,
                )

                reviewer.bring_to_front()

                expect(
                    reviewer.locator(".counter-card")
                ).to_have_count(
                    0, timeout=self.WAIT
                )

                expect(
                    reviewer.locator(".ticket-card")
                ).to_have_count(
                    0, timeout=self.WAIT
                )

                self.stage_pass()

                # RB-07: Explicit all-branch access.

                self.stage(
                    "RB-07",
                    "All branches includes future locations",
                )

                self.edit_custom_member(
                    owner, [], all_branches=True
                )

                self.assert_scope(
                    reviewer, [], all_branches=True
                )

                self.create_future_branch(owner)

                reviewer.bring_to_front()

                options = self.branch_selector(
                    reviewer
                ).locator("option")

                expect(options).to_have_count(
                    3, timeout=self.WAIT
                )

                self.assertEqual(
                    set(options.all_text_contents()),
                    {
                        "North Branch",
                        "South Branch",
                        "West Branch",
                    },
                )

                self.browser_api(
                    reviewer,
                    "GET",
                    f"branches/?business={self.business_b.pk}",
                    expected=403,
                )

                self.stage_pass()

                # RB-08: Revoke queue view permission.

                self.stage(
                    "RB-08",
                    "Live page permission revocation",
                )

                self.set_queue_permission(
                    owner, "view", False
                )

                reviewer.bring_to_front()

                expect(
                    reviewer.get_by_role(
                        "heading",
                        name="Access restricted",
                        exact=True,
                    )
                ).to_be_visible(timeout=self.WAIT)

                expect(
                    reviewer.get_by_role(
                        "navigation",
                        name="Main navigation",
                    ).get_by_role(
                        "link",
                        name="Live queue",
                        exact=True,
                    )
                ).to_have_count(0)

                expect(
                    reviewer.locator(".ticket-card")
                ).to_have_count(0)

                self.browser_api(
                    reviewer,
                    "GET",
                    "tickets/",
                    expected=403,
                )

                self.stage_pass()

                # RB-09: Role deletion protection.

                self.stage(
                    "RB-09",
                    "Assigned role protection and deletion",
                )

                self.browser_api(
                    owner,
                    "DELETE",
                    f"roles/{self.custom_role_id}/",
                    expected=409,
                )

                self.browser_api(
                    reviewer,
                    "GET",
                    "roles/",
                    expected=403,
                )

                self.edit_custom_member(
                    owner,
                    [],
                    all_branches=True,
                    role="STAFF",
                )

                self.assertEqual(
                    self.effective(reviewer)["role_code"],
                    "STAFF",
                )

                self.assert_scope(
                    reviewer, [], all_branches=True
                )

                self.open_roles(owner)

                owner.once(
                    "dialog",
                    lambda dialog: dialog.accept(),
                )

                owner.get_by_role(
                    "button",
                    name=f"Delete role {self.ROLE_NAME}",
                    exact=True,
                ).click()

                expect(
                    self.row(owner, self.ROLE_NAME)
                ).to_have_count(
                    0, timeout=self.WAIT
                )

                self.stage_pass()

                # RB-10: Multi-business switching.

                self.stage(
                    "RB-10",
                    "Owner in A switches to Staff in B",
                )

                self.nav(owner, "Live queue")

                selector = self.branch_selector(owner)

                expect(
                    selector.locator("option")
                ).to_have_count(
                    3, timeout=self.WAIT
                )

                selector.select_option(
                    label="North Branch"
                )

                expect(
                    self.counter_card(owner, "North Desk")
                ).to_be_visible(timeout=self.WAIT)

                owner.get_by_label(
                    "Switch business"
                ).select_option(
                    str(self.business_b.pk)
                )

                self.assert_navigation(owner, "STAFF")

                profile = self.browser_api(
                    owner, "GET", "auth/me/"
                )

                self.assertEqual(
                    profile["business_id"],
                    self.business_b.pk,
                )

                self.assertEqual(
                    self.effective(owner)["role_code"],
                    "STAFF",
                )

                self.assert_scope(
                    owner, [self.east.pk]
                )

                expect(
                    self.counter_card(owner, "East Desk")
                ).to_be_visible(timeout=self.WAIT)

                expect(
                    self.counter_card(owner, "North Desk")
                ).to_have_count(0)

                self.browser_api(
                    owner,
                    "GET",
                    f"branches/?business={self.business_a.pk}",
                    expected=403,
                )

                self.browser_api(
                    owner,
                    "POST",
                    "auth/switch-business/",
                    expected=403,
                    data={
                        "business_id": self.foreign_business.pk,
                    },
                )

                self.assertEqual(
                    self.browser_api(
                        owner, "GET", "auth/me/"
                    )["business_id"],
                    self.business_b.pk,
                )

                owner.reload()

                self.assert_navigation(owner, "STAFF")

                expect(
                    owner.get_by_label("Switch business")
                ).to_have_value(
                    str(self.business_b.pk),
                    timeout=self.WAIT,
                )

                owner.get_by_label(
                    "Switch business"
                ).select_option(
                    str(self.business_a.pk)
                )

                self.assert_navigation(owner, "OWNER")

                self.assertEqual(
                    self.effective(owner)["role_code"],
                    "OWNER",
                )

                self.stage_pass()

                # RB-11: Browser integrity.

                self.stage(
                    "RB-11",
                    "Final customer state and browser integrity",
                )

                self.assert_tracking(
                    north_customer, "COMPLETED"
                )

                self.assert_tracking(
                    south_customer, "WAITING"
                )

                server_errors = [
                    error for error in self.network_errors
                    if error["status"] >= 500
                ]

                self.assertEqual(server_errors, [])
                self.assertEqual(self.page_errors, [])

                self.screenshot(
                    owner, "final-owner-workspace"
                )

                self.stage_pass()

            except BaseException as exc:
                self.log(
                    f"[FAIL] {self.current_stage}: {exc}"
                )
                raise

            finally:
                self.save_artifacts()
                browser.close()

        # Database checks outside Playwright.

        self.current_stage = "DATABASE_VERIFICATION"

        member = Membership.objects.get(
            business=self.business_a,
            user__email=self.emails["CUSTOM"],
        )

        self.assertEqual(
            member.role_config.code, "STAFF"
        )

        self.assertTrue(member.all_branches)
        self.assertIsNone(member.branch_id)

        self.assertFalse(
            member.allowed_branches.exists()
        )

        self.assertFalse(
            BusinessRole.objects.filter(
                pk=self.custom_role_id
            ).exists()
        )

        self.assertTrue(
            Branch.objects.filter(
                business=self.business_a,
                slug="west",
            ).exists()
        )

        north_ticket = Ticket.objects.get(
            tracking_token=self.tokens["NORTH_CUSTOMER"]
        )

        south_ticket = Ticket.objects.get(
            tracking_token=self.tokens["SOUTH_CUSTOMER"]
        )

        self.assertEqual(
            north_ticket.status, "COMPLETED"
        )

        self.assertEqual(
            south_ticket.status, "WAITING"
        )

        self.assertEqual(
            north_ticket.branch_id, self.north.pk
        )

        self.assertEqual(
            south_ticket.branch_id, self.south.pk
        )

        self.assertEqual(
            list(
                TicketEvent.objects.filter(
                    ticket=north_ticket
                ).order_by("id").values_list(
                    "to_status", flat=True
                )
            ),
            [
                "WAITING",
                "CALLED",
                "SERVING",
                "COMPLETED",
            ],
        )

        self.assertEqual(
            TicketEvent.objects.get(
                ticket=north_ticket,
                to_status="CALLED",
            ).actor_id,
            member.user_id,
        )

        self.assertEqual(
            Ticket.objects.filter(
                business=self.business_a
            ).count(),
            2,
        )

        self.assertEqual(
            Ticket.objects.filter(
                business=self.business_b
            ).count(),
            0,
        )

        self.assertEqual(
            len(self.completed_stages), 11
        )

        self.log("DATABASE_VERIFICATION: PASS")

        self.log(
            "RBAC BROWSER ACCEPTANCE PASSED: 11/11 stages"
        )

        self.log(
            f"EVIDENCE_DIRECTORY: {self.artifacts}"
        )

        self.write_report()

