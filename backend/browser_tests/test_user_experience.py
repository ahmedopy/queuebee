import json
import os
import re
import time

from statistics import median

from django.contrib.auth import get_user_model

from playwright.sync_api import (
    expect,
    sync_playwright,
)

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from businesses.models import (
    Branch,
    BranchService,
    Counter,
    CounterService,
    Service,
)

from businesses.services import build_business

from queues.models import (
    Ticket,
    TicketEvent,
    QueueDay,
)

from browser_tests import (
    test_real_life_acceptance as rlat,
)


class UserExperienceTests(
    rlat.RealLifeAcceptanceTests
):

    test_complete_real_life_business_journey = None

    TIMEOUT = 30000

    STAFF_PASSWORD = "QueueBeeUXStaff!2026"

    BUDGETS = {
        "staff_login": 5,
        "queue_page": 3,
        "mobile_qr_page": 5,
        "join_queue": 5,
        "call_next": 3,
        "start_service": 3,
        "complete_service": 3,
        "customer_called": 12,
        "customer_serving": 12,
        "customer_completed": 12,
    }

    def setUp(self):
        super().setUp()

        User = get_user_model()

        self.slug = f"ux-test-{self.suffix}"

        self.owner_user = User.objects.create_user(
            email=self.emails["OWNER"],
            password=rlat.OWNER_PASSWORD,
        )

        self.staff_user = User.objects.create_user(
            email=self.emails["STAFF_A"],
            password=self.STAFF_PASSWORD,
        )

        self.business = build_business(
            self.owner_user,
            name="QueueBee UX Acceptance",
            slug=self.slug,
            plan_code="BUSINESS",
        )

        self.business_code = self.business.business_code

        self.branch = Branch.objects.create(
            business=self.business,
            name="North Branch",
            slug="north",
        )

        self.service = Service.objects.create(
            business=self.business,
            name="Haircut",
            slug="haircut",
        )

        self.offering = BranchService.objects.create(
            branch=self.branch,
            service=self.service,
            token_prefix="H",
        )

        self.counter = Counter.objects.create(
            business=self.business,
            branch=self.branch,
            label="North Desk",
            number=1,
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=self.counter,
            branch_service=self.offering,
        )

        staff_role = BusinessRole.objects.get(
            business=self.business,
            code="STAFF",
        )

        member = Membership.objects.create(
            user=self.staff_user,
            business=self.business,
            role="STAFF",
            role_config=staff_role,
            branch=self.branch,
            all_branches=False,
        )

        MembershipBranch.objects.create(
            membership=member,
            branch=self.branch,
        )

        self.metrics = []
        self.ux_issues = []
        self.performance_issues = []
        self.network_sessions = []

    # ==================================================
    # PERFORMANCE MEASUREMENT
    # ==================================================

    def record_time(self, name, started, actor):

        elapsed = time.perf_counter() - started

        budget = self.BUDGETS[name]

        passed = elapsed <= budget

        result = {
            "metric": name,
            "actor": actor,
            "seconds": round(elapsed, 3),
            "budget_seconds": budget,
            "passed": passed,
        }

        self.metrics.append(result)

        status = "PASS" if passed else "SLOW"

        self.log(
            f"[{status}] {actor} | {name}: "
            f"{elapsed:.3f}s / target {budget}s"
        )

        if not passed:
            self.performance_issues.append(result)

        return elapsed

    # ==================================================
    # MOBILE NETWORK SIMULATION
    # ==================================================

    def simulate_mobile_network(self, page):

        session = page.context.new_cdp_session(page)

        session.send("Network.enable")

        session.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 150,
                "downloadThroughput": 200000,
                "uploadThroughput": 93750,
            },
        )

        self.network_sessions.append(session)

    # ==================================================
    # RESPONSIVE LAYOUT
    # ==================================================

    def check_layout(self, page, actor):

        dimensions = page.evaluate("""
            () => ({
                viewport:
                    document.documentElement.clientWidth,

                document:
                    document.documentElement.scrollWidth
            })
        """)

        if (
            dimensions["document"]
            > dimensions["viewport"] + 1
        ):

            self.ux_issues.append({
                "actor": actor,
                "issue": "Horizontal page overflow",
                "dimensions": dimensions,
            })

            self.log(
                f"[UX ISSUE] {actor}: "
                f"Horizontal overflow {dimensions}"
            )

        else:
            self.log(
                f"[PASS] {actor}: no horizontal overflow"
            )

    # ==================================================
    # STAFF LOGIN AND QUEUE READY
    # ==================================================

    def measured_login(self, page):

        page.bring_to_front()

        response = page.goto(
            "/login",
            wait_until="load",
            timeout=self.TIMEOUT,
        )

        self.assertIsNotNone(response)

        self.assertEqual(
            response.status,
            200,
        )

        self.heading(page, "Welcome back")

        page.get_by_label(
            "Business code"
        ).fill(self.business_code)

        page.get_by_label(
            "Email address"
        ).fill(self.emails["STAFF_A"])

        page.get_by_label(
            re.compile(r"^Password\s*\*?$", re.I)
        ).fill(self.STAFF_PASSWORD)

        sign_in = self.button(
            page, "Sign in"
        )

        expect(sign_in).to_be_enabled(
            timeout=self.TIMEOUT
        )

        started = time.perf_counter()

        with page.expect_response(
            lambda response: (
                "/api/v1/auth/login/" in response.url
                and response.request.method == "POST"
            ),
            timeout=self.TIMEOUT,
        ) as login_event:

            sign_in.click()

        login_response = login_event.value

        self.log(
            f"Measured login API status: "
            f"{login_response.status}"
        )

        self.assertEqual(
            login_response.status,
            200,
            f"Login API failed: {login_response.text()}",
        )

        page.wait_for_url(
            re.compile(r"/app(?:\?.*)?$"),
            timeout=self.TIMEOUT,
            wait_until="domcontentloaded",
        )

        self.assert_navigation(
            page, "STAFF"
        )

        self.record_time(
            "staff_login",
            started,
            "STAFF",
        )


    def open_staff_queue(
        self, page, measure=True
    ):

        started = time.perf_counter()

        self.nav(page, "Live queue")

        self.heading(
            page,
            "Live queue dashboard",
        )

        expect(
            page.locator(".counter-card").filter(
                has_text="North Desk"
            )
        ).to_be_visible(timeout=self.TIMEOUT)

        expect(
            page.get_by_role(
                "combobox",
                name="Selected branch",
            ).locator("option")
        ).to_have_text(
            ["North Branch"],
            timeout=self.TIMEOUT,
        )

        if measure:

            self.record_time(
                "queue_page",
                started,
                "STAFF",
            )

            self.check_layout(page, "STAFF")

    # ==================================================
    # PUBLIC CUSTOMER JOIN
    # ==================================================

    def join_customer(
        self,
        page,
        actor,
        token,
        measure=True,
    ):

        page.bring_to_front()

        started = time.perf_counter()

        page.goto(
            f"/q/{self.slug}/north",
            wait_until="load",
            timeout=60000,
        )

        service = page.get_by_role(
            "button",
            name=re.compile("Haircut", re.I),
        )

        expect(service).to_be_visible(
            timeout=self.TIMEOUT
        )

        expect(service).to_be_enabled(
            timeout=self.TIMEOUT
        )

        if measure:

            self.record_time(
                "mobile_qr_page",
                started,
                actor,
            )

            self.check_layout(
                page,
                f"{actor}-QR",
            )

        service.click()

        join = self.button(
            page,
            "Join this queue",
        )

        expect(join).to_be_enabled(
            timeout=self.TIMEOUT
        )

        join.scroll_into_view_if_needed()

        started = time.perf_counter()

        join.click()

        page.wait_for_url(
            re.compile(r"/t/[0-9a-f-]{36}"),
            timeout=self.TIMEOUT,
        )

        expect(
            page.locator(".ticket-hero h1")
        ).to_have_text(
            token,
            timeout=self.TIMEOUT,
        )

        self.heading(
            page,
            "You're in the queue!",
        )

        if measure:

            self.record_time(
                "join_queue",
                started,
                actor,
            )

        self.tokens[actor] = (
            page.url.split("?")[0].rsplit("/", 1)[-1]
        )

        # Detect any unexpected document reload during
        # subsequent live ticket updates.

        page.evaluate("""
            marker => {
                window.__queuebeeUXDocument = marker;
            }
        """, actor)

        self.check_layout(
            page,
            f"{actor}-TRACKING",
        )

    def assert_same_document(
        self, page, actor
    ):

        marker = page.evaluate(
            "() => window.__queuebeeUXDocument"
        )

        self.assertEqual(
            marker,
            actor,
            f"{actor}: customer page unexpectedly reloaded",
        )

    # ==================================================
    # MEASURE STAFF ACTIONS AND CUSTOMER SYNC
    # ==================================================

    def serve_customer(
        self,
        staff,
        customer,
        actor,
        token,
        measure=True,
    ):

        self.assert_same_document(
            customer,
            actor,
        )

        staff.bring_to_front()

        waiting = self.ticket_card(
            staff,
            "WAITING",
            token,
        )

        expect(waiting).to_be_visible(
            timeout=self.TIMEOUT
        )

        counter = staff.locator(
            ".counter-card"
        ).filter(has_text="North Desk")

        call = self.button(
            counter,
            "Call next",
        )

        expect(call).to_be_enabled(
            timeout=self.TIMEOUT
        )

        # CALL NEXT

        started = time.perf_counter()

        call.click()

        called = self.ticket_card(
            staff,
            "CALLED",
            token,
        )

        expect(called).to_be_visible(
            timeout=self.TIMEOUT
        )

        if measure:

            self.record_time(
                "call_next",
                started,
                actor,
            )

        expect(call).to_be_disabled()

        self.assert_tracking(
            customer,
            "CALLED",
        )

        if measure:

            self.record_time(
                "customer_called",
                started,
                actor,
            )

        self.assert_same_document(
            customer,
            actor,
        )

        # START SERVICE

        staff.bring_to_front()

        started = time.perf_counter()

        self.button(
            called,
            "Start service",
        ).click()

        serving = self.ticket_card(
            staff,
            "SERVING",
            token,
        )

        expect(serving).to_be_visible(
            timeout=self.TIMEOUT
        )

        if measure:

            self.record_time(
                "start_service",
                started,
                actor,
            )

        self.assert_tracking(
            customer,
            "SERVING",
        )

        if measure:

            self.record_time(
                "customer_serving",
                started,
                actor,
            )

        self.assert_same_document(
            customer,
            actor,
        )

        # COMPLETE SERVICE

        staff.bring_to_front()

        started = time.perf_counter()

        self.button(
            serving,
            "Complete service",
        ).click()

        expect(serving).to_have_count(
            0,
            timeout=self.TIMEOUT,
        )

        if measure:

            self.record_time(
                "complete_service",
                started,
                actor,
            )

        self.assert_tracking(
            customer,
            "COMPLETED",
        )

        if measure:

            self.record_time(
                "customer_completed",
                started,
                actor,
            )

        self.assert_same_document(
            customer,
            actor,
        )

        self.check_layout(
            customer,
            f"{actor}-COMPLETED",
        )

    # ==================================================
    # STAFF GUIDANCE
    # ==================================================

    def check_staff_guidance(self, staff):

        self.nav(staff, "Counters")

        expect(
            staff.get_by_role("row").filter(
                has_text="North Desk"
            )
        ).to_be_visible(timeout=self.TIMEOUT)

        guidance = staff.get_by_role(
            "region",
            name="Recommended next step",
        )

        forbidden = guidance.locator(
            'a[href^="/app/services"]'
        )

        for link in forbidden.all():

            if link.is_visible():

                issue = {
                    "actor": "STAFF",
                    "issue": (
                        "Counter guidance links to "
                        "restricted Services page"
                    ),
                    "href": link.get_attribute("href"),
                }

                self.ux_issues.append(issue)

                self.log(
                    f"[UX ISSUE] {issue}"
                )

        self.check_layout(
            staff,
            "STAFF-COUNTERS",
        )

    # ==================================================
    # UX REPORT
    # ==================================================

    def write_ux_report(self):

        summary = {}

        for metric, budget in self.BUDGETS.items():

            samples = [
                item["seconds"]
                for item in self.metrics
                if item["metric"] == metric
            ]

            if not samples:
                continue

            summary[metric] = {
                "samples": len(samples),
                "min_seconds": min(samples),
                "median_seconds": round(
                    median(samples), 3
                ),
                "max_seconds": max(samples),
                "budget_seconds": budget,
                "passed": all(
                    item["passed"]
                    for item in self.metrics
                    if item["metric"] == metric
                ),
            }

        report = {
            "environment": (
                "Local Django and Next.js "
                "browser-test development servers"
            ),

            "mobile_network": {
                "latency_ms": 150,
                "download_mbps": 1.6,
                "upload_kbps": 750,
            },

            "completed_stages": self.completed_stages,
            "metrics": self.metrics,
            "summary": summary,
            "performance_issues": self.performance_issues,
            "ux_issues": self.ux_issues,
            "page_errors": self.page_errors,
            "console_errors": self.console_errors,
            "network_errors": self.network_errors,
        }

        output = self.artifacts / "ux-report.json"

        output.write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        print("\n" + "=" * 65)
        print("QUEUEBEE USER EXPERIENCE REPORT")
        print("=" * 65)

        for metric, item in summary.items():

            print(
                f"{metric:24} "
                f"median={item['median_seconds']:.3f}s "
                f"max={item['max_seconds']:.3f}s "
                f"target={item['budget_seconds']}s "
                f"{'PASS' if item['passed'] else 'SLOW'}"
            )

        print(
            f"\nMeasured operations: {len(self.metrics)}"
        )

        print(
            f"Slow operations: "
            f"{len(self.performance_issues)}"
        )

        print(
            f"UX issues: {len(self.ux_issues)}"
        )

        print(
            f"JavaScript page errors: "
            f"{len(self.page_errors)}"
        )

        print(f"UX_REPORT: {output}")

    # ==================================================
    # COMPLETE UX ACCEPTANCE JOURNEY
    # ==================================================

    def test_real_user_experience(self):

        customers = []

        with sync_playwright() as playwright:

            browser = playwright.chromium.launch(
                headless=(
                    os.environ.get("QB_HEADLESS", "1")
                    == "1"
                ),
                slow_mo=0,
            )

            try:

                # UX-01: Warm up Next.js routes.
                # Do not count development compilation
                # time as normal user interaction time.

                self.stage(
                    "UX-01",
                    "Warm up real application routes",
                )

                warm_staff = self.new_page(
                    browser,
                    "WARM_STAFF",
                )

                warm_customer = self.new_page(
                    browser,
                    "WARM_CUSTOMER",
                    mobile=True,
                )

                self.login(
                    warm_staff,
                    self.emails["STAFF_A"],
                    self.STAFF_PASSWORD,
                )

                self.open_staff_queue(
                    warm_staff,
                    measure=False,
                )

                self.join_customer(
                    warm_customer,
                    "WARM_CUSTOMER",
                    "H-001",
                    measure=False,
                )

                self.serve_customer(
                    warm_staff,
                    warm_customer,
                    "WARM_CUSTOMER",
                    "H-001",
                    measure=False,
                )

                self.stage_pass()

                # UX-02: Fresh Staff session.

                self.stage(
                    "UX-02",
                    "Measure staff login and queue readiness",
                )

                staff = self.new_page(
                    browser,
                    "STAFF",
                )

                self.measured_login(staff)

                self.open_staff_queue(staff)

                self.stage_pass()

                # UX-03: Three independent mobile customers
                # with different screen widths.

                self.stage(
                    "UX-03",
                    "Mobile queue joining under limited network",
                )

                devices = [
                    ("CUSTOMER_A", 360, 800, "H-002"),
                    ("CUSTOMER_B", 390, 844, "H-003"),
                    ("CUSTOMER_C", 430, 932, "H-004"),
                ]

                for actor, width, height, token in devices:

                    customer = self.new_page(
                        browser,
                        actor,
                        mobile=True,
                    )

                    customer.set_viewport_size({
                        "width": width,
                        "height": height,
                    })

                    self.simulate_mobile_network(
                        customer
                    )

                    self.join_customer(
                        customer,
                        actor,
                        token,
                    )

                    customers.append(
                        (actor, customer, token)
                    )

                self.assertEqual(
                    len(set(self.tokens.values())),
                    4,
                )

                self.stage_pass()

                # UX-04: Accurate queue positions.

                self.stage(
                    "UX-04",
                    "Correct queue position for each customer",
                )

                for position, (
                    actor, customer, token
                ) in enumerate(customers):

                    customer.bring_to_front()

                    self.assert_people_ahead(
                        customer,
                        position,
                    )

                    self.assert_same_document(
                        customer,
                        actor,
                    )

                self.stage_pass()

                # UX-05: All customers served in FIFO order.
                # Status and position updates without reload.

                self.stage(
                    "UX-05",
                    "FIFO service and live synchronization",
                )

                for index, (
                    actor, customer, token
                ) in enumerate(customers):

                    self.serve_customer(
                        staff,
                        customer,
                        actor,
                        token,
                    )

                    remaining = customers[index + 1:]

                    for position, (
                        next_actor,
                        next_customer,
                        next_token,
                    ) in enumerate(remaining):

                        next_customer.bring_to_front()

                        self.assert_people_ahead(
                            next_customer,
                            position,
                        )

                        self.assert_same_document(
                            next_customer,
                            next_actor,
                        )

                self.stage_pass()

                # UX-06: Staff permissions and guidance.

                self.stage(
                    "UX-06",
                    "No misleading staff guidance",
                )

                self.check_staff_guidance(staff)

                self.stage_pass()

                # UX-07: Runtime integrity.

                self.stage(
                    "UX-07",
                    "Runtime errors and browser integrity",
                )

                server_errors = [
                    item
                    for item in self.network_errors
                    if item["status"] >= 500
                ]

                self.assertEqual(
                    server_errors,
                    [],
                    "Server errors occurred during UX journey",
                )

                self.assertEqual(
                    self.page_errors,
                    [],
                    "Unhandled JavaScript errors",
                )

                self.stage_pass()

            except BaseException as exc:

                self.log(
                    f"[FAIL] {self.current_stage}: {exc}"
                )

                raise

            finally:

                self.save_artifacts()

                self.write_ux_report()

                browser.close()

        # UX-08: Database verification.
        # ORM operations outside Playwright.

        self.stage(
            "UX-08",
            "Final ticket and event integrity",
        )

        tickets = list(
            Ticket.objects.filter(
                business=self.business
            ).order_by("number")
        )

        self.assertEqual(len(tickets), 4)

        self.assertEqual(
            [ticket.number for ticket in tickets],
            [1, 2, 3, 4],
        )

        for ticket in tickets:

            self.assertEqual(
                ticket.status,
                "COMPLETED",
            )

            self.assertEqual(
                ticket.branch_id,
                self.branch.pk,
            )

            self.assertEqual(
                ticket.counter_id,
                self.counter.pk,
            )

            events = TicketEvent.objects.filter(
                ticket=ticket
            ).order_by("id")

            self.assertEqual(
                list(
                    events.values_list(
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
                events.get(
                    to_status="CALLED"
                ).actor_id,
                self.staff_user.pk,
            )

        self.assertEqual(
            QueueDay.objects.get(
                branch_service=self.offering
            ).last_number,
            4,
        )

        self.assertFalse(
            Ticket.objects.filter(
                business=self.business,
                status__in=[
                    "WAITING",
                    "CALLED",
                    "SERVING",
                ],
            ).exists()
        )

        self.stage_pass()

        self.log("DATABASE_VERIFICATION: PASS")

        self.write_report()

        self.write_ux_report()

        # Performance issues do not interrupt a customer
        # halfway through the journey. Evaluate them after
        # completing all functional and database checks.

        if (
            self.performance_issues
            or self.ux_issues
        ):

            self.log(
                "USER_EXPERIENCE_ACCEPTANCE: "
                "IMPROVEMENT_REQUIRED"
            )

        self.assertEqual(
            self.ux_issues,
            [],
            "User experience issues detected",
        )

        self.assertEqual(
            self.performance_issues,
            [],
            "Performance budgets exceeded",
        )

        self.log(
            "USER_EXPERIENCE_ACCEPTANCE: PASS"
        )

        self.log(
            f"UX STAGES PASSED: "
            f"{len(self.completed_stages)}/8"
        )

        self.log(
            f"EVIDENCE_DIRECTORY: {self.artifacts}"
        )

