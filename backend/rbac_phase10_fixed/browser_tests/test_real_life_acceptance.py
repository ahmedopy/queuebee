
"""
QueueBee — Real-Life Acceptance Test (RLAT)

Run from backend:
    python manage.py test browser_tests.test_real_life_acceptance \
        --settings=backend.browser_test_settings --verbosity 2

Visible Chromium by default.
All business operations are performed through the real UI.
Only SaaS plans are seeded before registration.
Database assertions run after Playwright exits.

Existing development database and migrations are not modified.
"""

import os
import re
import uuid
import json

from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime

from django.conf import settings
from django.db import connection
from django.contrib.auth import get_user_model

from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import (
    Business,
    Branch,
    Service,
    BranchService,
    Counter,
    CounterService,
    SaaSPlan,
)
from queues.models import Ticket, TicketEvent, QueueDay

from browser_tests import test_browser_journey as journey


TIMEOUT = 30000

OWNER_PASSWORD = "QueueBeeOwner!2026"
TEMP_PASSWORD = "QueueBeeTemporary!2026"
MANAGER_PASSWORD = "QueueBeeManagerNew!2026"
STAFF_A_PASSWORD = "QueueBeeNorthStaff!2026"
STAFF_B_PASSWORD = "QueueBeeSouthStaff!2026"

NAVIGATION = {
    "OWNER": [
        "Overview", "Live queue", "Branches",
        "Services", "Counters", "Team members",
        "Reports", "My plan", "Setup guide",
    ],
    "MANAGER": [
        "Overview", "Live queue", "Branches",
        "Services", "Counters", "Reports",
    ],
    "STAFF": [
        "Overview", "Live queue", "Counters",
    ],
}

TRACKING_HEADINGS = {
    "WAITING": "You're in the queue!",
    "CALLED": "It's your turn!",
    "SERVING": "Service in progress",
    "COMPLETED": "All done. Thank you!",
    "CANCELLED": "Ticket cancelled",
    "NO_SHOW": "You were marked no-show",
    "EXPIRED": "This ticket has expired",
}


class RealLifeAcceptanceTests(
    journey.FullBrowserJourneyTests
):
    # Do not collect the inherited journey again.
    test_registration_setup_join_call_start_complete_through_browser = None

    @classmethod
    def setUpClass(cls):
        database = connection.settings_dict

        if (
            settings.SETTINGS_MODULE
            != "backend.browser_test_settings"
        ):
            raise RuntimeError(
                "Use --settings=backend.browser_test_settings"
            )

        if database["ENGINE"] != "django.db.backends.sqlite3":
            raise RuntimeError("SQLite is required.")

        db_name = Path(str(database["NAME"])).name

        if not re.fullmatch(
            r"queuebee_browser_test_[0-9a-f]{32}\.sqlite3",
            db_name,
        ):
            raise RuntimeError(
                f"Unsafe database for browser testing: {db_name}"
            )

        super().setUpClass()

    def setUp(self):
        super().setUp()

        SaaSPlan.objects.create(
            code="BUSINESS",
            name="Business",
            max_branches=3,
            max_counters=10,
            max_members=15,
        )

        self.suffix = uuid.uuid4().hex[:9]
        self.slug = f"real-life-{self.suffix}"

        self.emails = {
            "OWNER": f"owner-{self.suffix}@queuebee.test",
            "MANAGER": f"manager-{self.suffix}@queuebee.test",
            "STAFF_A": f"staff-north-{self.suffix}@queuebee.test",
            "STAFF_B": f"staff-south-{self.suffix}@queuebee.test",
        }

        self.artifacts = (
            journey.ARTIFACTS / f"real-life-{self.suffix}"
        )

        self.artifacts.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.pages = {}
        self.contexts = {}
        self.tokens = {}
        self.logs = []
        self.network_errors = []
        self.console_errors = []
        self.page_errors = []
        self.completed_stages = []

        self.current_stage = "STARTUP"

    # =====================================================
    # BROWSER HELPERS
    # =====================================================

    def log(self, message):
        entry = (
            f"{datetime.now().isoformat(timespec='seconds')} "
            f"{message}"
        )

        print(entry, flush=True)
        self.logs.append(entry)

    def stage(self, code, description):
        self.current_stage = code
        self.log(f"\n[START] {code}: {description}")

    def stage_pass(self):
        self.completed_stages.append(self.current_stage)
        self.log(f"[PASS] {self.current_stage}")

    def heading(self, page, name):
        expect(
            page.get_by_role(
                "heading",
                name=name,
                exact=True,
            )
        ).to_be_visible(timeout=TIMEOUT)

    def button(self, scope, name):
        return scope.get_by_role(
            "button",
            name=name,
            exact=True,
        )

    def nav(self, page, name):
        page.bring_to_front()

        page.get_by_role(
            "navigation",
            name="Main navigation",
        ).get_by_role(
            "link",
            name=name,
            exact=True,
        ).click()

    def assert_navigation(self, page, role):
        expect(
            page.get_by_role(
                "navigation",
                name="Main navigation",
            ).get_by_role("link")
        ).to_have_text(
            NAVIGATION[role],
            timeout=TIMEOUT,
        )

    def row(self, page, text):
        return page.locator(
            ".data-table tbody tr"
        ).filter(has_text=text)

    def header_button(self, page, name):
        return self.button(
            page.locator(".page-heading"),
            name,
        )

    def record_response(self, actor, response):
        path = urlsplit(response.url).path

        if "/api/v1/" in path and response.status >= 400:
            self.network_errors.append({
                "actor": actor,
                "stage": self.current_stage,
                "method": response.request.method,
                "path": path,
                "status": response.status,
            })

    def new_page(self, browser, actor, mobile=False):
        options = {
            "base_url": self._frontend_url,
            "accept_downloads": True,
            "viewport": {
                "width": 1440,
                "height": 900,
            },
        }

        if mobile:
            options.update({
                "viewport": {
                    "width": 390,
                    "height": 844,
                },
                "is_mobile": True,
                "has_touch": True,
                "device_scale_factor": 2,
            })

        context = browser.new_context(**options)

        context.set_default_timeout(TIMEOUT)

        context.tracing.start(
            screenshots=True,
            snapshots=True,
            sources=True,
        )

        page = context.new_page()

        page.on(
            "response",
            lambda response: self.record_response(
                actor, response
            ),
        )

        page.on(
            "console",
            lambda message: self.console_errors.append({
                "actor": actor,
                "stage": self.current_stage,
                "message": message.text,
            }) if message.type == "error" else None,
        )

        page.on(
            "pageerror",
            lambda error: self.page_errors.append({
                "actor": actor,
                "stage": self.current_stage,
                "message": str(error),
            }),
        )

        page.on(
            "requestfailed",
            lambda request: self.log(
                f"REQUEST FAILED: {actor} "
                f"{request.method} "
                f"{urlsplit(request.url).path} "
                f"{request.failure}"
            ),
        )

        self.contexts[actor] = context
        self.pages[actor] = page

        return page

    def screenshot(self, page, name):
        page.screenshot(
            path=str(self.artifacts / f"{name}.png"),
            full_page=True,
        )

    def save_artifacts(self):
        for actor, page in self.pages.items():
            try:
                self.screenshot(page, f"{actor}-final")
            except Exception as exc:
                self.log(f"Screenshot failed: {actor}: {exc}")

        for actor, context in self.contexts.items():
            try:
                context.tracing.stop(
                    path=str(
                        self.artifacts / f"{actor}-trace.zip"
                    )
                )
            except Exception as exc:
                self.log(f"Trace failed: {actor}: {exc}")

        self.write_report()

    def write_report(self):
        report = {
            "business_slug": self.slug,
            "completed_stages": self.completed_stages,
            "last_stage": self.current_stage,
            "api_errors": self.network_errors,
            "console_errors": self.console_errors,
            "page_errors": self.page_errors,
            "log": self.logs,
        }

        (self.artifacts / "report.json").write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        (self.artifacts / "journey-log.txt").write_text(
            "\n".join(self.logs),
            encoding="utf-8",
        )

    # =====================================================
    # AUTHENTICATION
    # =====================================================

    def register_owner(self, page):
        # The supplied frontend root redirects to /login.
        page.goto("/")

        self.heading(page, "Welcome back")

        page.get_by_role(
            "link",
            name="Create an account",
            exact=True,
        ).click()

        self.heading(page, "Create your account")

        page.get_by_label("Business name").fill(
            "QueueBee Real Life Studio"
        )

        page.get_by_label("Business URL").fill(
            self.slug
        )

        page.get_by_label("Work email").fill(
            self.emails["OWNER"]
        )

        page.get_by_label(
            re.compile(r"^Password\s*\*?$", re.I)
        ).fill(OWNER_PASSWORD)

        page.get_by_label(
            "Confirm password"
        ).fill(OWNER_PASSWORD)

        page.get_by_role(
            "radio",
            name=re.compile("Business", re.I),
        ).click()

        self.button(
            page,
            "Create account & business",
        ).click()

        expect(
            page.get_by_text(
                "Your unique business code"
            )
        ).to_be_visible(timeout=TIMEOUT)

        self.screenshot(
            page,
            "01-owner-registration",
        )

        self.button(page, "Continue to setup").click()

        self.heading(page, "Create your first branch")


    def login(
        self,
        page,
        email,
        password,
        first_login=False,
        new_password=None,
    ):
        page.bring_to_front()
        page.goto("/login")

        self.log(f"Authenticating: {email}")

        self.heading(page, "Welcome back")

        page.get_by_label("Business code").fill(
            self.business_code
        )

        page.get_by_label("Email address").fill(
            email
        )

        page.get_by_label(
            re.compile(r"^Password\s*\*?$", re.I)
        ).fill(password)

        # Capture actual login API response.
        with page.expect_response(
            lambda response: (
                "/api/v1/auth/login/"
                in response.url
                and response.request.method == "POST"
            ),
            timeout=TIMEOUT,
        ) as login_event:

            self.button(page, "Sign in").click()

        login_response = login_event.value

        self.log(
            f"Login API status: {login_response.status}"
        )

        if not login_response.ok:
            body = login_response.text()

            self.log(f"Login API error: {body}")

            self.fail(
                f"Login rejected for {email}: "
                f"HTTP {login_response.status} — {body}"
            )

        if first_login:
            page.wait_for_url(
                re.compile(
                    r"/change-password(?:\?.*)?$"
                ),
                timeout=TIMEOUT,
            )

            self.heading(
                page,
                "Set your password",
            )

            page.get_by_label(
                "Temporary password"
            ).fill(password)

            page.get_by_label(
                re.compile(
                    r"^New password\s*\*?$",
                    re.I,
                )
            ).fill(new_password)

            page.get_by_label(
                "Confirm new password"
            ).fill(new_password)

            # Capture password change API response.
            with page.expect_response(
                lambda response: (
                    "/api/v1/auth/change-password/"
                    in response.url
                    and response.request.method == "POST"
                ),
                timeout=TIMEOUT,
            ) as password_event:

                self.button(
                    page,
                    "Save password",
                ).click()

            password_response = password_event.value

            self.log(
                "Change password API status: "
                f"{password_response.status}"
            )

            if not password_response.ok:
                body = password_response.text()

                self.log(
                    f"Change password API error: {body}"
                )

                self.fail(
                    f"Password change rejected for {email}: "
                    f"HTTP {password_response.status} — {body}"
                )

            self.log(
                f"Password successfully changed: {email}"
            )

        page.wait_for_url(
            re.compile(r"/app(?:\?.*)?$"),
            timeout=TIMEOUT,
        )

        expect(
            page.get_by_role(
                "navigation",
                name="Main navigation",
            )
        ).to_be_visible(timeout=TIMEOUT)

        self.log(
            f"Workspace access successful: {email}"
        )


    def logout(self, page):
        page.bring_to_front()

        signout = self.button(page, "Sign out")

        if not signout.is_visible():
            self.button(
                page,
                "Open account menu",
            ).click()

        expect(signout).to_be_visible(timeout=TIMEOUT)

        signout.click()

        page.wait_for_url(
            re.compile(r"/login(?:\?.*)?$"),
            timeout=TIMEOUT,
        )

        self.heading(page, "Welcome back")

    # =====================================================
    # BUSINESS SETUP
    # =====================================================

    def setup_north_branch(self, page):
        page.get_by_label("Branch name").fill(
            "North Branch"
        )

        page.get_by_label("Branch slug").fill(
            "north"
        )

        page.get_by_label(
            "Address (optional)"
        ).fill("North Dhaka")

        self.button(
            page, "Save and continue"
        ).click()

        self.heading(
            page,
            "What service do you offer?",
        )

        page.get_by_label("Service name").fill(
            "Haircut"
        )

        page.get_by_label("Service slug").fill(
            "haircut"
        )

        self.button(
            page, "Save and continue"
        ).click()

        self.heading(
            page,
            "Offer this service at your branch",
        )

        page.get_by_label(
            re.compile("Ticket prefix")
        ).fill("H")

        self.button(
            page, "Save and continue"
        ).click()

        self.heading(
            page,
            "Set up a service counter",
        )

        page.get_by_label("Counter number").fill("1")

        page.get_by_label("Counter label").fill(
            "North Desk"
        )

        self.button(
            page, "Save and continue"
        ).click()

        self.heading(page, "Connect the counter")

        self.button(
            page,
            "Connect and open counter",
        ).click()

        self.heading(
            page,
            "Ready to welcome customers!",
        )

        self.screenshot(
            page,
            "02-north-setup-complete",
        )

    def create_south_branch(self, page):
        self.nav(page, "Branches")

        self.heading(page, "Branches")

        self.header_button(
            page,
            "Add branch",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Add a new branch",
        )

        dialog.get_by_label(
            "Branch name"
        ).fill("South Branch")

        dialog.get_by_label(
            "Branch slug"
        ).fill("south")

        dialog.get_by_label(
            "Address (optional)"
        ).fill("South Dhaka")

        self.button(
            dialog,
            "Create branch",
        ).click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.row(page, "South Branch")
        ).to_be_visible(timeout=TIMEOUT)

    def create_billing_service(self, page):
        self.nav(page, "Services")

        expect(
            self.row(page, "Haircut")
        ).to_be_visible(timeout=TIMEOUT)

        self.header_button(
            page,
            "Add service",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Add service",
        )

        dialog.get_by_label(
            "Service name"
        ).fill("Billing")

        dialog.get_by_label(
            "Service slug"
        ).fill("billing")

        self.button(dialog, "Create").click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.row(page, "Billing")
        ).to_be_visible(timeout=TIMEOUT)

    # =====================================================
    # TEAM MANAGEMENT
    # =====================================================

    def create_team_member(
        self,
        owner,
        email,
        role,
        branch,
    ):
        self.header_button(
            owner,
            "Create team account",
        ).click()

        dialog = owner.get_by_role(
            "dialog",
            name="Create team account",
        )

        dialog.get_by_label("Email").fill(email)

        dialog.get_by_label(
            "Temporary password"
        ).fill(TEMP_PASSWORD)

        dialog.get_by_label(
            "Role"
        ).select_option(role)

        dialog.get_by_role(
            "checkbox",
            name="All branches (including new branches)",
            exact=True,
        ).uncheck()

        for checkbox in dialog.locator(
            ".branch-access-fieldset input[type=checkbox]"
        ).all()[1:]:
            checkbox.uncheck()

        dialog.get_by_role(
            "checkbox",
            name=branch,
            exact=True,
        ).check()

        self.button(
            dialog,
            "Create login",
        ).click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            owner.locator(".team-created-card")
        ).to_contain_text(
            email,
            timeout=TIMEOUT,
        )

        member = self.row(owner, email)

        expect(member).to_contain_text(branch)
        expect(member).to_contain_text(re.compile(re.escape(role), re.I))

        self.button(
            owner,
            "Dismiss login details",
        ).click()

    def edit_member(
        self,
        owner,
        email,
        role=None,
        branch=None,
    ):
        member = self.row(owner, email)

        self.button(member, "Edit").click()

        dialog = owner.get_by_role(
            "dialog",
            name="Edit team member",
        )

        if role is not None:
            dialog.get_by_label(
                "Role"
            ).select_option(role)

        if branch is not None:
            dialog.get_by_role(
                "checkbox",
                name="All branches (including new branches)",
                exact=True,
            ).uncheck()

            for checkbox in dialog.locator(
                ".branch-access-fieldset input[type=checkbox]"
            ).all()[1:]:
                checkbox.uncheck()

            dialog.get_by_role(
                "checkbox",
                name=branch,
                exact=True,
            ).check()

        self.button(
            dialog,
            "Save changes",
        ).click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        if role is not None:
            expect(member).to_contain_text(
                re.compile(re.escape(role), re.I),
                timeout=TIMEOUT,
            )

        if branch is not None:
            expect(member).to_contain_text(
                branch,
                timeout=TIMEOUT,
            )

    def change_member_active(
        self,
        owner,
        email,
        active,
    ):
        toggle = self.row(
            owner, email
        ).get_by_role(
            "switch",
            name="Active membership",
        )

        expected = str(active).lower()

        if toggle.get_attribute(
            "aria-checked"
        ) != expected:
            toggle.click()

        expect(toggle).to_have_attribute(
            "aria-checked",
            expected,
            timeout=TIMEOUT,
        )

    # =====================================================
    # MANAGER CONFIGURATION
    # =====================================================

    def manager_configure_south(self, page):
        self.nav(page, "Branches")

        expect(
            self.row(page, "South Branch")
        ).to_be_visible(timeout=TIMEOUT)

        expect(
            self.row(page, "North Branch")
        ).to_have_count(0)

        expect(
            self.button(page, "Add branch")
        ).to_have_count(0)

        self.nav(page, "Services")

        billing = self.row(page, "Billing")

        expect(billing).to_be_visible(
            timeout=TIMEOUT
        )

        # Scoped manager may read global services,
        # but must not edit them.
        for control in [
            self.button(page, "Add service"),
            self.button(billing, "Edit"),
            billing.get_by_role(
                "switch",
                name="Active mapping",
            ),
        ]:
            self.assertFalse(
                any(
                    item.is_visible()
                    and item.is_enabled()
                    for item in control.all()
                ),
                "Unauthorized global service control",
            )

        self.button(
            page, "Branch offerings"
        ).click()

        step = page.get_by_role(
            "region",
            name="Recommended next step",
        )

        self.button(
            step,
            "Add branch offering",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Add branch offering",
        )

        expect(
            dialog.get_by_label(
                "Branch"
            ).locator("option")
        ).to_have_text(["South Branch"])

        dialog.get_by_label(
            "Branch"
        ).select_option(label="South Branch")

        dialog.get_by_label(
            "Service"
        ).select_option(label="Billing")

        dialog.get_by_label(
            "Token prefix"
        ).fill("B")

        self.button(dialog, "Create").click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.row(page, "South Branch")
        ).to_contain_text(
            "B-001",
            timeout=TIMEOUT,
        )

        # Manager creates the first South counter.
        self.nav(page, "Counters")

        self.button(
            step,
            "Create counter",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Create counter",
        )

        expect(
            dialog.get_by_label(
                "Branch"
            ).locator("option")
        ).to_have_text(["South Branch"])

        dialog.get_by_label(
            "Branch"
        ).select_option(label="South Branch")

        dialog.get_by_label(
            "Counter number"
        ).fill("1")

        dialog.get_by_label(
            "Counter label"
        ).fill("South Desk")

        self.button(
            dialog,
            "Create counter",
        ).click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.row(page, "South Desk")
        ).to_be_visible(timeout=TIMEOUT)

        # Manager connects the counter to Billing.
        self.nav(page, "Services")

        self.button(
            page,
            "Counter eligibility",
        ).click()

        self.button(
            step,
            "Link service to counter",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Add counter mapping",
        )

        dialog.get_by_label(
            "Counter"
        ).select_option(
            label="South Branch · South Desk"
        )

        dialog.get_by_label(
            "Eligible branch offering"
        ).select_option(
            label="Billing (B)"
        )

        self.button(dialog, "Create").click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.row(page, "South Desk")
        ).to_contain_text(
            "Billing",
            timeout=TIMEOUT,
        )

    # =====================================================
    # COUNTER AND QUEUE OPERATIONS
    # =====================================================

    def set_counter_open(
        self,
        page,
        desk,
        is_open,
    ):
        self.nav(page, "Counters")

        row = self.row(page, desk)

        expect(row).to_be_visible(
            timeout=TIMEOUT
        )

        toggle = row.get_by_role(
            "switch",
            name=f"Open or close {desk}",
        )

        expected = str(is_open).lower()

        if toggle.get_attribute(
            "aria-checked"
        ) != expected:
            toggle.click()

        expect(toggle).to_have_attribute(
            "aria-checked",
            expected,
            timeout=TIMEOUT,
        )

    def open_queue(
        self,
        page,
        branch,
        scoped=False,
    ):
        self.nav(page, "Live queue")

        self.heading(
            page,
            "Live queue dashboard",
        )

        selector = page.get_by_role(
            "combobox",
            name="Selected branch",
        )

        if scoped:
            expect(
                selector.locator("option")
            ).to_have_text(
                [branch],
                timeout=TIMEOUT,
            )
        else:
            expect(
                selector.locator("option")
            ).to_have_count(
                2,
                timeout=TIMEOUT,
            )

            selector.select_option(label=branch)

        expect(
            page.locator(".counter-card").filter(
                has_text=(
                    "North Desk"
                    if branch == "North Branch"
                    else "South Desk"
                )
            )
        ).to_be_visible(timeout=TIMEOUT)

        return selector

    def ticket_card(self, page, status, token):
        return page.locator(
            f".queue-column.is-{status.lower()} "
            ".ticket-card"
        ).filter(
            has=page.get_by_text(
                token,
                exact=True,
            )
        )

    def assert_tracking(
        self,
        customer,
        status,
    ):
        customer.bring_to_front()

        self.heading(
            customer,
            TRACKING_HEADINGS[status],
        )

    def assert_people_ahead(
        self,
        page,
        count,
    ):
        detail = page.locator(
            ".ticket-detail"
        ).filter(
            has_text="People ahead"
        )

        expect(
            detail.locator("strong")
        ).to_have_text(
            str(count),
            timeout=TIMEOUT,
        )

    def call_ticket(
        self,
        operator,
        desk,
        token,
        customer,
    ):
        operator.bring_to_front()

        waiting = self.ticket_card(
            operator,
            "WAITING",
            token,
        )

        expect(waiting).to_be_visible(
            timeout=TIMEOUT
        )

        counter = operator.locator(
            ".counter-card"
        ).filter(has_text=desk)

        call = self.button(counter, "Call next")

        expect(call).to_be_enabled(
            timeout=TIMEOUT
        )

        call.click()

        called = self.ticket_card(
            operator,
            "CALLED",
            token,
        )

        expect(called).to_be_visible(
            timeout=TIMEOUT
        )

        expect(call).to_be_disabled()

        # Deliberately wait for customer-side polling.
        # Do not reload the page to hide sync problems.
        self.assert_tracking(customer, "CALLED")

        return called

    def start_ticket(
        self,
        operator,
        token,
        customer,
    ):
        operator.bring_to_front()

        called = self.ticket_card(
            operator,
            "CALLED",
            token,
        )

        self.button(
            called,
            "Start service",
        ).click()

        expect(
            self.ticket_card(
                operator,
                "SERVING",
                token,
            )
        ).to_be_visible(timeout=TIMEOUT)

        self.assert_tracking(customer, "SERVING")

    def complete_ticket(
        self,
        operator,
        token,
        customer,
    ):
        operator.bring_to_front()

        serving = self.ticket_card(
            operator,
            "SERVING",
            token,
        )

        self.button(
            serving,
            "Complete service",
        ).click()

        expect(serving).to_have_count(
            0, timeout=TIMEOUT
        )

        self.assert_tracking(
            customer,
            "COMPLETED",
        )

        customer.reload()

        self.assert_tracking(
            customer,
            "COMPLETED",
        )

    # =====================================================
    # CUSTOMER QR AND JOINING
    # =====================================================

    def get_qr_path(
        self,
        owner,
        branch,
        branch_slug,
    ):
        owner.bring_to_front()

        row = self.row(owner, branch)

        self.button(
            row,
            "QR code",
        ).click()

        dialog = owner.get_by_role(
            "dialog",
            name=f"{branch} · Customer QR",
        )

        image = dialog.get_by_role(
            "img",
            name=f"QR code for {branch}",
            exact=True,
        )

        expect(image).to_have_attribute(
            "src",
            re.compile(
                r"^data:image/png;base64,"
            ),
            timeout=TIMEOUT,
        )

        link = dialog.get_by_role(
            "link",
            name="Open",
            exact=True,
        )

        path = link.get_attribute("href")

        self.assertEqual(
            path,
            f"/q/{self.slug}/{branch_slug}",
        )

        with owner.expect_download(
            timeout=TIMEOUT
        ) as download_event:
            self.button(
                dialog,
                "Download PNG",
            ).click()

        target = self.artifacts / (
            f"{branch_slug}-qr.png"
        )

        download_event.value.save_as(
            str(target)
        )

        self.assertEqual(
            target.read_bytes()[:8],
            b"\x89PNG\r\n\x1a\n",
        )

        self.button(
            dialog,
            "Close dialog",
        ).click()

        expect(dialog).to_have_count(0)

        return path

    def customer_join(
        self,
        page,
        actor,
        path,
        service,
        token,
    ):
        page.bring_to_front()
        page.goto(path)

        page.get_by_role(
            "button",
            name=re.compile(
                re.escape(service),
                re.I,
            ),
        ).click()

        self.button(
            page,
            "Join this queue",
        ).click()

        page.wait_for_url(
            re.compile(
                r"/t/[0-9a-f-]{36}"
            ),
            timeout=TIMEOUT,
        )

        expect(
            page.locator(".ticket-hero h1")
        ).to_have_text(
            token,
            timeout=TIMEOUT,
        )

        self.assert_tracking(
            page,
            "WAITING",
        )

        self.tokens[actor] = urlsplit(
            page.url
        ).path.rsplit("/", 1)[-1]

        # Mobile layout must not overflow horizontally.
        dimensions = page.evaluate("""
            () => ({
                width: document.documentElement.clientWidth,
                scroll: document.documentElement.scrollWidth
            })
        """)

        self.assertLessEqual(
            dimensions["scroll"],
            dimensions["width"] + 1,
            "Customer page has horizontal overflow.",
        )

    def cancel_customer(self, page):
        page.bring_to_front()

        self.button(
            page,
            "Cancel my waiting ticket",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Cancel your waiting ticket?",
        )

        self.button(
            dialog,
            "Cancel ticket",
        ).click()

        self.assert_tracking(
            page,
            "CANCELLED",
        )

        page.reload()

        self.assert_tracking(
            page,
            "CANCELLED",
        )

    def duplicate_join(
        self,
        page,
        path,
        original_token,
    ):
        page.bring_to_front()
        page.goto(path)

        self.button(
            page,
            "Join this queue",
        ).click()

        alert = page.locator(".notice-error")

        ticket = page.locator(
            ".ticket-hero h1"
        )

        expect(
            alert.or_(ticket).first
        ).to_be_visible(timeout=TIMEOUT)

        if ticket.is_visible():
            self.assertEqual(
                urlsplit(page.url).path.rsplit(
                    "/", 1
                )[-1],
                original_token,
            )
        else:
            expect(alert).to_contain_text(
                re.compile(
                    r"active ticket|already",
                    re.I,
                )
            )

        page.goto(f"/t/{original_token}")

        self.assert_tracking(
            page,
            "WAITING",
        )

    # =====================================================
    # REPORTING AND END OF DAY
    # =====================================================

    def close_queue_day(self, page):
        self.button(
            page,
            "Close queue",
        ).click()

        dialog = page.get_by_role(
            "dialog",
            name="Close this queue day?",
        )

        self.button(
            dialog,
            "Close queue day",
        ).click()

        expect(dialog).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            self.button(page, "Close queue")
        ).to_have_count(
            0, timeout=TIMEOUT
        )

        expect(
            page.get_by_text(
                "No one is waiting right now.",
                exact=True,
            )
        ).to_be_visible(timeout=TIMEOUT)

    def report_value(
        self,
        page,
        label,
        value,
    ):
        card = page.locator(
            ".stat-card"
        ).filter(
            has=page.get_by_text(
                label,
                exact=True,
            )
        )

        expect(
            card.locator("strong")
        ).to_have_text(
            str(value),
            timeout=TIMEOUT,
        )

    def verify_reports(
        self,
        page,
        expected,
        branch=None,
    ):
        self.nav(page, "Reports")

        self.heading(page, "Queue reports")

        selector = page.get_by_role(
            "combobox",
            name="Report branch",
        )

        if branch:
            selector.select_option(label=branch)

        for label, value in expected.items():
            self.report_value(
                page,
                label,
                value,
            )

        expect(
            page.locator("main .notice-error")
        ).to_have_count(0)

    # =====================================================
    # MAIN CONTINUOUS BUSINESS JOURNEY
    # =====================================================

    def test_complete_real_life_business_journey(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=(
                    os.environ.get("QB_HEADLESS")
                    == "1"
                ),
                slow_mo=int(
                    os.environ.get(
                        "QB_SLOW_MO",
                        "100",
                    )
                ),
            )

            try:
                owner = self.new_page(
                    browser, "OWNER"
                )

                # -----------------------------------------
                # RLAT-01: Fresh owner registration.
                # -----------------------------------------

                self.stage(
                    "RLAT-01",
                    "Owner registration",
                )

                self.register_owner(owner)

                self.assert_navigation(
                    owner, "OWNER"
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-02: Owner configuration.
                # -----------------------------------------

                self.stage(
                    "RLAT-02",
                    "Owner configures business",
                )

                self.setup_north_branch(owner)
                self.create_south_branch(owner)
                self.create_billing_service(owner)

                self.stage_pass()

                # -----------------------------------------
                # RLAT-03: Team accounts.
                # -----------------------------------------

                self.stage(
                    "RLAT-03",
                    "Owner provisions manager and staff",
                )

                self.nav(owner, "Team members")

                self.business_code = owner.locator(
                    ".team-code-panel strong"
                ).inner_text(
                    timeout=TIMEOUT
                ).strip()

                self.assertTrue(
                    self.business_code.startswith(
                        "QB-"
                    )
                )

                self.create_team_member(
                    owner,
                    self.emails["MANAGER"],
                    "MANAGER",
                    "South Branch",
                )

                self.create_team_member(
                    owner,
                    self.emails["STAFF_A"],
                    "STAFF",
                    "North Branch",
                )

                self.create_team_member(
                    owner,
                    self.emails["STAFF_B"],
                    "STAFF",
                    "South Branch",
                )

                self.screenshot(
                    owner,
                    "03-team-created",
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-04: Mandatory password changes.
                # -----------------------------------------

                self.stage(
                    "RLAT-04",
                    "Team first login and password changes",
                )

                manager = self.new_page(
                    browser, "MANAGER"
                )

                staff_a = self.new_page(
                    browser, "STAFF_A"
                )

                staff_b = self.new_page(
                    browser, "STAFF_B"
                )

                for page, actor, role, password in [
                    (
                        manager, "MANAGER",
                        "MANAGER", MANAGER_PASSWORD
                    ),
                    (
                        staff_a, "STAFF_A",
                        "STAFF", STAFF_A_PASSWORD
                    ),
                    (
                        staff_b, "STAFF_B",
                        "STAFF", STAFF_B_PASSWORD
                    ),
                ]:
                    self.login(
                        page,
                        self.emails[actor],
                        TEMP_PASSWORD,
                        first_login=True,
                        new_password=password,
                    )

                    self.assert_navigation(
                        page,
                        role,
                    )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-05: Manager runs setup independently.
                # -----------------------------------------

                self.stage(
                    "RLAT-05",
                    "Scoped manager configures South",
                )

                self.manager_configure_south(
                    manager
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-06: Staff counter operations.
                # -----------------------------------------

                self.stage(
                    "RLAT-06",
                    "Staff opens assigned counters",
                )

                # Exercise both close and open on North.
                self.set_counter_open(
                    staff_a, "North Desk", False
                )

                self.set_counter_open(
                    staff_a, "North Desk", True
                )

                expect(
                    self.row(staff_a, "South Desk")
                ).to_have_count(0)

                self.set_counter_open(
                    staff_b, "South Desk", True
                )

                expect(
                    self.row(staff_b, "North Desk")
                ).to_have_count(0)

                expect(
                    self.button(staff_b, "Add counter")
                ).to_be_visible(timeout=TIMEOUT)

                expect(
                    self.button(
                        self.row(staff_b, "South Desk"),
                        "Edit",
                    )
                ).to_be_visible(timeout=TIMEOUT)

                self.stage_pass()

                # -----------------------------------------
                # RLAT-07: Real QR and public joining.
                # -----------------------------------------

                self.stage(
                    "RLAT-07",
                    "QR download and mobile customers",
                )

                self.nav(owner, "Branches")

                north_path = self.get_qr_path(
                    owner,
                    "North Branch",
                    "north",
                )

                south_path = self.get_qr_path(
                    owner,
                    "South Branch",
                    "south",
                )

                customers = {}

                for actor in [
                    "N1", "N2", "N3", "N4", "N5",
                    "S1", "S2",
                ]:
                    customers[actor] = self.new_page(
                        browser,
                        actor,
                        mobile=True,
                    )

                for actor, path, service, token in [
                    ("N1", north_path, "Haircut", "H-001"),
                    ("N2", north_path, "Haircut", "H-002"),
                    ("N3", north_path, "Haircut", "H-003"),
                    ("S1", south_path, "Billing", "B-001"),
                    ("S2", south_path, "Billing", "B-002"),
                ]:
                    self.customer_join(
                        customers[actor],
                        actor,
                        path,
                        service,
                        token,
                    )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-08: Positions and duplicate joins.
                # -----------------------------------------

                self.stage(
                    "RLAT-08",
                    "FIFO and duplicate join protection",
                )

                self.assert_people_ahead(
                    customers["N1"], 0
                )

                self.assert_people_ahead(
                    customers["N2"], 1
                )

                self.assert_people_ahead(
                    customers["N3"], 2
                )

                self.assert_people_ahead(
                    customers["S1"], 0
                )

                self.assert_people_ahead(
                    customers["S2"], 1
                )

                self.duplicate_join(
                    customers["N3"],
                    north_path,
                    self.tokens["N3"],
                )

                # A copied tracking link may be viewed,
                # but another browser cannot cancel it.
                foreign = self.new_page(
                    browser,
                    "FOREIGN_TRACKER",
                    mobile=True,
                )

                foreign.goto(
                    f"/t/{self.tokens['N2']}"
                )

                self.assert_tracking(
                    foreign,
                    "WAITING",
                )

                expect(
                    self.button(
                        foreign,
                        "Cancel my waiting ticket",
                    )
                ).to_have_count(0)

                self.stage_pass()

                # -----------------------------------------
                # RLAT-09: Staff serves first customer.
                # -----------------------------------------

                self.stage(
                    "RLAT-09",
                    "North staff serves first customer",
                )

                self.open_queue(
                    staff_a,
                    "North Branch",
                    scoped=True,
                )

                self.call_ticket(
                    staff_a,
                    "North Desk",
                    "H-001",
                    customers["N1"],
                )

                # South must remain unaffected.
                self.assert_tracking(
                    customers["S1"],
                    "WAITING",
                )

                self.start_ticket(
                    staff_a,
                    "H-001",
                    customers["N1"],
                )

                self.complete_ticket(
                    staff_a,
                    "H-001",
                    customers["N1"],
                )

                self.assert_people_ahead(
                    customers["N2"], 0
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-10: Cancellation and no-show.
                # -----------------------------------------

                self.stage(
                    "RLAT-10",
                    "Customer cancellation and no-show",
                )

                self.cancel_customer(
                    customers["N2"]
                )

                self.assert_people_ahead(
                    customers["N3"], 0
                )

                expect(
                    self.ticket_card(
                        staff_a,
                        "WAITING",
                        "H-002",
                    )
                ).to_have_count(
                    0,
                    timeout=TIMEOUT,
                )

                called = self.call_ticket(
                    staff_a,
                    "North Desk",
                    "H-003",
                    customers["N3"],
                )

                staff_a.bring_to_front()

                self.button(
                    called,
                    "No-show",
                ).click()

                self.assert_tracking(
                    customers["N3"],
                    "NO_SHOW",
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-11: Manager and TV synchronization.
                # -----------------------------------------

                self.stage(
                    "RLAT-11",
                    "Manager, staff and TV live operations",
                )

                self.open_queue(
                    manager,
                    "South Branch",
                    scoped=True,
                )

                # Obtain TV destination through UI.
                display_link = manager.get_by_role(
                    "link",
                    name="Open TV display",
                )

                display_path = (
                    display_link.get_attribute("href")
                )

                self.assertEqual(
                    display_path,
                    f"/display/{self.slug}/south",
                )

                tv = self.new_page(
                    browser,
                    "TV_DISPLAY",
                )

                tv.goto(display_path)

                self.heading(tv, "Now serving")

                self.call_ticket(
                    manager,
                    "South Desk",
                    "B-001",
                    customers["S1"],
                )

                tv.bring_to_front()

                serving_card = tv.locator(
                    ".display-serving-card"
                ).filter(
                    has_text="B-001"
                )

                expect(
                    serving_card
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                self.start_ticket(
                    manager,
                    "B-001",
                    customers["S1"],
                )

                expect(
                    serving_card
                ).to_contain_text(
                    "IN SERVICE",
                    timeout=TIMEOUT,
                )

                self.complete_ticket(
                    manager,
                    "B-001",
                    customers["S1"],
                )

                expect(
                    serving_card
                ).to_have_count(
                    0,
                    timeout=TIMEOUT,
                )

                # South staff serves the next customer.
                self.open_queue(
                    staff_b,
                    "South Branch",
                    scoped=True,
                )

                self.call_ticket(
                    staff_b,
                    "South Desk",
                    "B-002",
                    customers["S2"],
                )

                self.start_ticket(
                    staff_b,
                    "B-002",
                    customers["S2"],
                )

                self.complete_ticket(
                    staff_b,
                    "B-002",
                    customers["S2"],
                )

                self.screenshot(
                    tv,
                    "11-tv-display",
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-12: Owner operations and permissions.
                # -----------------------------------------

                self.stage(
                    "RLAT-12",
                    "Owner operations and role restrictions",
                )

                self.customer_join(
                    customers["N4"],
                    "N4",
                    north_path,
                    "Haircut",
                    "H-004",
                )

                self.customer_join(
                    customers["N5"],
                    "N5",
                    north_path,
                    "Haircut",
                    "H-005",
                )

                selector = self.open_queue(
                    owner,
                    "North Branch",
                )

                branch_ids = selector.locator(
                    "option"
                ).evaluate_all("""
                    options => Object.fromEntries(
                        options.map(
                            o => [o.textContent.trim(), o.value]
                        )
                    )
                """)

                self.call_ticket(
                    owner,
                    "North Desk",
                    "H-004",
                    customers["N4"],
                )

                self.start_ticket(
                    owner,
                    "H-004",
                    customers["N4"],
                )

                self.complete_ticket(
                    owner,
                    "H-004",
                    customers["N4"],
                )

                # Restricted URL: staff may not select
                # another branch by editing the URL.
                staff_a.goto(
                    "/app/queue?branch="
                    + branch_ids["South Branch"]
                )

                expect(
                    staff_a.get_by_role(
                        "combobox",
                        name="Selected branch",
                    ).locator("option")
                ).to_have_text(
                    ["North Branch"],
                    timeout=TIMEOUT,
                )

                expect(
                    staff_a.locator(
                        ".counter-card"
                    ).filter(
                        has_text="South Desk"
                    )
                ).to_have_count(0)

                expect(
                    self.button(
                        staff_a,
                        "Close queue",
                    )
                ).to_have_count(0)

                staff_a.goto("/app/reports")

                expect(
                    staff_a.get_by_text(
                        "Access restricted",
                        exact=True,
                    )
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                manager.goto("/app/staff")

                expect(
                    manager.get_by_text(
                        "Access restricted",
                        exact=True,
                    )
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                manager.goto("/app/plan")

                expect(
                    manager.get_by_text(
                        "Access restricted",
                        exact=True,
                    )
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-13: Close day and counters.
                # -----------------------------------------

                self.stage(
                    "RLAT-13",
                    "End-of-day queue closure",
                )

                self.open_queue(
                    owner,
                    "North Branch",
                )

                self.close_queue_day(owner)

                self.assert_tracking(
                    customers["N5"],
                    "EXPIRED",
                )

                self.set_counter_open(
                    owner,
                    "North Desk",
                    False,
                )

                # Manager independently closes South.
                self.open_queue(
                    manager,
                    "South Branch",
                    scoped=True,
                )

                self.close_queue_day(manager)

                self.set_counter_open(
                    manager,
                    "South Desk",
                    False,
                )

                # Attempt to join the closed North queue
                # via the real public UI.
                blocked = self.new_page(
                    browser,
                    "CLOSED_QUEUE_CUSTOMER",
                    mobile=True,
                )

                blocked.goto(north_path)

                unavailable = blocked.get_by_text(
                    "Check-in is unavailable",
                    exact=True,
                )

                join_button = self.button(
                    blocked,
                    "Join this queue",
                )

                expect(
                    unavailable.or_(join_button).first
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                if join_button.is_visible():
                    join_button.click()

                    expect(
                        blocked.locator(".notice-error")
                    ).to_contain_text(
                        re.compile(
                            r"closed|not allowed|"
                            r"not accepting",
                            re.I,
                        ),
                        timeout=TIMEOUT,
                    )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-14: Reports and subscription.
                # -----------------------------------------

                self.stage(
                    "RLAT-14",
                    "Owner and manager reports",
                )

                self.verify_reports(
                    owner,
                    {
                        "Total tickets": 7,
                        "Waiting": 0,
                        "Called": 0,
                        "Serving": 0,
                        "Completed": 4,
                        "Cancelled": 1,
                        "No-show": 1,
                        "Expired": 1,
                    },
                )

                self.screenshot(
                    owner,
                    "14-owner-all-reports",
                )

                self.verify_reports(
                    owner,
                    {
                        "Total tickets": 5,
                        "Completed": 2,
                        "Cancelled": 1,
                        "No-show": 1,
                        "Expired": 1,
                    },
                    branch="North Branch",
                )

                self.verify_reports(
                    manager,
                    {
                        "Total tickets": 2,
                        "Completed": 2,
                        "Cancelled": 0,
                        "No-show": 0,
                        "Expired": 0,
                    },
                )

                expect(
                    manager.get_by_role(
                        "combobox",
                        name="Report branch",
                    ).locator("option")
                ).to_have_count(2, timeout=TIMEOUT)

                report_selector = manager.get_by_role(
                    "combobox",
                    name="Report branch",
                )

                expect(
                    report_selector.locator('option[value=""]')
                ).to_have_count(1)

                expect(
                    report_selector.locator("option").nth(1)
                ).to_have_text("South Branch")

                self.screenshot(
                    manager,
                    "14-manager-scoped-report",
                )

                self.nav(owner, "My plan")

                expect(
                    owner.locator(".plan-highlight h2")
                ).to_contain_text(
                    "Business",
                    timeout=TIMEOUT,
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-15: Real permission changes.
                # -----------------------------------------

                self.stage(
                    "RLAT-15",
                    "Reassignment, demotion and revocation",
                )

                self.nav(owner, "Team members")

                # Reassign North staff to South.
                self.edit_member(
                    owner,
                    self.emails["STAFF_A"],
                    branch="South Branch",
                )

                # Same browser session; no new login.
                staff_a.reload()

                self.open_queue(
                    staff_a,
                    "South Branch",
                    scoped=True,
                )

                expect(
                    staff_a.locator(
                        ".counter-card"
                    ).filter(
                        has_text="North Desk"
                    )
                ).to_have_count(0)

                # Demote manager to staff.
                self.edit_member(
                    owner,
                    self.emails["MANAGER"],
                    role="STAFF",
                )

                manager.reload()

                self.assert_navigation(
                    manager,
                    "STAFF",
                )

                manager.goto("/app/reports")

                expect(
                    manager.get_by_text(
                        "Access restricted",
                        exact=True,
                    )
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                # Restore manager privileges.
                self.edit_member(
                    owner,
                    self.emails["MANAGER"],
                    role="MANAGER",
                )

                manager.reload()

                self.assert_navigation(
                    manager,
                    "MANAGER",
                )

                # Revoke Staff A while their browser
                # session still exists.
                self.change_member_active(
                    owner,
                    self.emails["STAFF_A"],
                    False,
                )

                staff_a.reload()

                denied = staff_a.get_by_role(
                    "heading",
                    name=re.compile(
                        r"Welcome back|"
                        r"No business workspace"
                    ),
                )

                expect(denied).to_be_visible(
                    timeout=TIMEOUT
                )

                expect(
                    staff_a.locator(".counter-card")
                ).to_have_count(0)

                # Restore Staff A and original assignment.
                self.edit_member(
                    owner,
                    self.emails["STAFF_A"],
                    branch="North Branch",
                )

                self.change_member_active(
                    owner,
                    self.emails["STAFF_A"],
                    True,
                )

                staff_a.reload()

                restored = staff_a.get_by_role(
                    "navigation",
                    name="Main navigation",
                ).get_by_role(
                    "link",
                    name="Live queue",
                    exact=True,
                )

                login_heading = staff_a.get_by_role(
                    "heading",
                    name="Welcome back",
                    exact=True,
                )

                expect(
                    restored.or_(login_heading).first
                ).to_be_visible(
                    timeout=TIMEOUT
                )

                if login_heading.is_visible():
                    self.login(
                        staff_a,
                        self.emails["STAFF_A"],
                        STAFF_A_PASSWORD,
                    )

                self.open_queue(
                    staff_a,
                    "North Branch",
                    scoped=True,
                )

                self.stage_pass()

                # -----------------------------------------
                # RLAT-16: Persistence and logout/login.
                # -----------------------------------------

                self.stage(
                    "RLAT-16",
                    "Logout, login and final persistence",
                )

                self.logout(owner)

                self.login(
                    owner,
                    self.emails["OWNER"],
                    OWNER_PASSWORD,
                )

                self.assert_navigation(
                    owner,
                    "OWNER",
                )

                self.verify_reports(
                    owner,
                    {
                        "Total tickets": 7,
                        "Completed": 4,
                        "Cancelled": 1,
                        "No-show": 1,
                        "Expired": 1,
                    },
                )

                # Customer terminal statuses persist.
                expected_statuses = {
                    "N1": "COMPLETED",
                    "N2": "CANCELLED",
                    "N3": "NO_SHOW",
                    "N4": "COMPLETED",
                    "N5": "EXPIRED",
                    "S1": "COMPLETED",
                    "S2": "COMPLETED",
                }

                for actor, status in (
                    expected_statuses.items()
                ):
                    customers[actor].reload()

                    self.assert_tracking(
                        customers[actor],
                        status,
                    )

                # Log everyone out through the UI.
                for page in [
                    manager, staff_a, staff_b, owner
                ]:
                    self.logout(page)

                self.stage_pass()

                # Any unexpected server crash is a failure.
                server_errors = [
                    error
                    for error in self.network_errors
                    if error["status"] >= 500
                ]

                self.assertEqual(
                    server_errors,
                    [],
                    f"Unexpected server errors: "
                    f"{server_errors}",
                )

                self.assertEqual(
                    self.page_errors,
                    [],
                    "Unhandled browser JavaScript errors.",
                )

            except BaseException as exc:
                self.log(
                    f"[FAIL] {self.current_stage}: {exc}"
                )

                raise

            finally:
                self.save_artifacts()
                browser.close()

        # =================================================
        # DATABASE ASSERTIONS
        # Outside the Playwright sync event loop.
        # =================================================

        self.current_stage = "DATABASE_VERIFICATION"

        try:
            self.verify_database()

            self.log(
                "[PASS] DATABASE_VERIFICATION"
            )

        except BaseException as exc:
            self.log(
                f"[FAIL] DATABASE_VERIFICATION: {exc}"
            )
            raise

        finally:
            self.write_report()

        self.log(
            "REAL-LIFE ACCEPTANCE PASSED: "
            f"{len(self.completed_stages)}/16 stages"
        )

        self.log(
            f"Evidence directory: {self.artifacts}"
        )

        self.write_report()

    # =====================================================
    # FINAL PERSISTED DATABASE VERIFICATION
    # =====================================================

    def verify_database(self):
        business = Business.objects.get(
            slug=self.slug
        )

        self.assertEqual(
            business.subscription.plan.code,
            "BUSINESS",
        )

        self.assertEqual(
            Branch.objects.filter(
                business=business
            ).count(),
            2,
        )

        self.assertEqual(
            Service.objects.filter(
                business=business
            ).count(),
            2,
        )

        north = Branch.objects.get(
            business=business,
            slug="north",
        )

        south = Branch.objects.get(
            business=business,
            slug="south",
        )

        north_offering = BranchService.objects.get(
            branch=north,
            service__slug="haircut",
        )

        south_offering = BranchService.objects.get(
            branch=south,
            service__slug="billing",
        )

        self.assertEqual(
            north_offering.token_prefix,
            "H",
        )

        self.assertEqual(
            south_offering.token_prefix,
            "B",
        )

        north_desk = Counter.objects.get(
            branch=north,
            number=1,
        )

        south_desk = Counter.objects.get(
            branch=south,
            number=1,
        )

        self.assertFalse(north_desk.is_open)
        self.assertFalse(south_desk.is_open)

        self.assertTrue(
            CounterService.objects.filter(
                counter=north_desk,
                branch_service=north_offering,
                is_active=True,
            ).exists()
        )

        self.assertTrue(
            CounterService.objects.filter(
                counter=south_desk,
                branch_service=south_offering,
                is_active=True,
            ).exists()
        )

        self.assertEqual(
            Membership.objects.filter(
                business=business
            ).count(),
            4,
        )

        for actor, role, branch in [
            ("MANAGER", "MANAGER", south),
            ("STAFF_A", "STAFF", north),
            ("STAFF_B", "STAFF", south),
        ]:
            member = Membership.objects.get(
                business=business,
                user__email=self.emails[actor],
            )

            self.assertEqual(member.role, role)
            self.assertTrue(member.is_active)

            self.assertIsNotNone(member.role_config_id)

            self.assertEqual(
                member.role_config.code,
                role,
            )

            self.assertEqual(
                member.role_config.business_id,
                business.pk,
            )

            self.assertFalse(member.all_branches)

            self.assertEqual(
                set(member.allowed_branches.values_list(
                    "pk", flat=True,
                )),
                {branch.pk},
            )

            self.assertEqual(
                member.branch_id,
                branch.pk,
            )

            user = get_user_model().objects.get(
                email=self.emails[actor]
            )

            self.assertFalse(
                user.must_change_password
            )

        expected = {
            "N1": ("H-001", "COMPLETED", north),
            "N2": ("H-002", "CANCELLED", north),
            "N3": ("H-003", "NO_SHOW", north),
            "N4": ("H-004", "COMPLETED", north),
            "N5": ("H-005", "EXPIRED", north),
            "S1": ("B-001", "COMPLETED", south),
            "S2": ("B-002", "COMPLETED", south),
        }

        expected_events = {
            "COMPLETED": [
                "WAITING",
                "CALLED",
                "SERVING",
                "COMPLETED",
            ],
            "CANCELLED": [
                "WAITING",
                "CANCELLED",
            ],
            "NO_SHOW": [
                "WAITING",
                "CALLED",
                "NO_SHOW",
            ],
            "EXPIRED": [
                "WAITING",
                "EXPIRED",
            ],
        }

        self.assertEqual(
            len(set(self.tokens.values())),
            7,
        )

        self.assertEqual(
            Ticket.objects.filter(
                business=business
            ).count(),
            7,
            "Unexpected duplicate or closed-day ticket.",
        )

        for actor, (
            display_token, status, branch
        ) in expected.items():

            ticket = Ticket.objects.get(
                tracking_token=self.tokens[actor]
            )

            self.assertEqual(
                ticket.business_id,
                business.pk,
            )

            self.assertEqual(
                ticket.branch_id,
                branch.pk,
            )

            self.assertEqual(
                ticket.display_token,
                display_token,
            )

            self.assertEqual(
                ticket.status,
                status,
            )

            history = list(
                TicketEvent.objects.filter(
                    ticket=ticket
                ).order_by("id").values_list(
                    "to_status",
                    flat=True,
                )
            )

            self.assertEqual(
                history,
                expected_events[status],
            )

            if status == "COMPLETED":
                self.assertIsNotNone(
                    ticket.completed_at
                )

                self.assertEqual(
                    ticket.counter_id,
                    (
                        north_desk.pk
                        if branch == north
                        else south_desk.pk
                    ),
                )

            # Ensure real users performed the actions.
            if actor in ["N1", "N3", "N4", "S1", "S2"]:
                caller = {
                    "N1": "STAFF_A",
                    "N3": "STAFF_A",
                    "N4": "OWNER",
                    "S1": "MANAGER",
                    "S2": "STAFF_B",
                }[actor]

                call_event = TicketEvent.objects.get(
                    ticket=ticket,
                    to_status=Ticket.Status.CALLED,
                )

                self.assertEqual(
                    call_event.actor.email,
                    self.emails[caller],
                )

        north_day = QueueDay.objects.get(
            branch_service=north_offering
        )

        south_day = QueueDay.objects.get(
            branch_service=south_offering
        )

        self.assertEqual(
            north_day.status,
            QueueDay.Status.CLOSED,
        )

        self.assertEqual(
            south_day.status,
            QueueDay.Status.CLOSED,
        )

        self.assertEqual(
            north_day.last_number,
            5,
        )

        self.assertEqual(
            south_day.last_number,
            2,
        )

        self.assertFalse(
            Ticket.objects.filter(
                business=business,
                status__in=Ticket.ACTIVE_STATUSES,
            ).exists()
        )
