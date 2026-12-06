r"""QueueBee Chunk 14D: real-browser staff branch restriction test.

Save to: backend/browser_tests/test_browser_staff_scope.py
Run from D:\QueueBee\backend:
    python manage.py test browser_tests.test_browser_staff_scope --settings=backend.browser_test_settings --verbosity 2

Creates a BUSINESS-plan owner and two branches through the actual Next.js UI,
assigns a new STAFF member to North only, completes first-login password
change, verifies the visible branch scope after refresh, verifies an attempted
South counter operation is rejected by the Django API, and confirms that a
permitted North call works. Uses the disposable file-backed test database.

Only the main browser setup from the previously PASSING Chunk 14B test was
reused. Avoid ORM access inside sync_playwright(). No app code is changed.
"""

import re
import uuid

from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from accounts.models import Membership
from businesses.models import Branch, Business, Counter, SaaSPlan
from queues.models import Ticket, TicketEvent
from browser_tests import test_browser_journey as journey


class StaffBranchScopeBrowserTests(journey.FullBrowserJourneyTests):
    test_registration_setup_join_call_start_complete_through_browser = None

    def setUp(self):
        super().setUp()
        SaaSPlan.objects.create(
            code="BUSINESS", name="Business",
            max_branches=3, max_counters=10, max_members=15,
        )

    def test_01_staff_only_operates_assigned_branch(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"e2e-staff-scope-{suffix}"
        north_slug, south_slug = "north", "south"
        owner_page = north_page = south_page = staff_page = None
        staff_email = f"north-staff-{suffix}@queuebee.test"
        temp_password = "QueueBeeTemporary!2026"
        new_password = "QueueBeeStaffNew!2026"
        north_token = south_token = None

        # Playwright's sync API runs an event loop. Django ORM must only be
        # used after exiting this with block.
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                owner_context = browser.new_context(base_url=self._frontend_url)
                north_context = browser.new_context(base_url=self._frontend_url)
                south_context = browser.new_context(base_url=self._frontend_url)
                staff_context = browser.new_context(base_url=self._frontend_url)
                owner_page = owner_context.new_page()
                north_page = north_context.new_page()
                south_page = south_context.new_page()
                staff_page = staff_context.new_page()
                # 1. Register a BUSINESS-plan owner (STARTER only permits one branch).
                owner_page.goto("/register")
                expect(owner_page.get_by_role("heading", name="Create your account")).to_be_visible()
                owner_page.get_by_label("Business name").fill("QueueBee Multi-Branch E2E")
                owner_page.get_by_label("Business URL").fill(slug)
                owner_page.get_by_label("Work email").fill(f"multibranch-{suffix}@queuebee.test")
                owner_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_label("Confirm password").fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_role("radio", name=re.compile(r"Business", re.I)).click()
                owner_page.get_by_role("button", name=re.compile(r"Create account & business")).click()
                expect(owner_page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name=re.compile(r"Continue to setup")).click()

                # 2. North branch, Haircut service, offering H, Desk 1 via wizard.
                expect(owner_page.get_by_role("heading", name="Create your first branch")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Branch name").fill("North Branch")
                owner_page.get_by_label("Branch slug").fill(north_slug)
                owner_page.get_by_label("Address (optional)").fill("North Dhaka")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="What service do you offer?")).to_be_visible()
                owner_page.get_by_label("Service name").fill("Haircut")
                owner_page.get_by_label("Service slug").fill("haircut")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Offer this service at your branch")).to_be_visible()
                owner_page.get_by_label(re.compile(r"Ticket prefix")).fill("H")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Set up a service counter")).to_be_visible()
                owner_page.get_by_label("Counter number").fill("1")
                owner_page.get_by_label("Counter label").fill("North Desk")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Connect the counter")).to_be_visible()
                owner_page.get_by_role("button", name="Connect and open counter").click()
                expect(owner_page.get_by_role("heading", name="Ready to welcome customers!")).to_be_visible()

                # 3. Create South branch through the actual Branches page/modal.
                owner_page.goto("/app/branches")
                expect(owner_page.get_by_role("heading", name="Branches", exact=True)).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Add branch").click()
                dialog = owner_page.get_by_role("dialog", name="Add a new branch")
                dialog.get_by_label("Branch name").fill("South Branch")
                dialog.get_by_label("Branch slug").fill(south_slug)
                dialog.get_by_label("Address (optional)").fill("South Dhaka")
                dialog.get_by_role("button", name="Create branch").click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(owner_page.locator(".data-table").get_by_text("South Branch", exact=True)).to_be_visible()

                # 4. Connect the same service to South; same prefix H is valid
                # because numbering/prefixes are scoped to a BRANCH.
                owner_page.goto("/app/services")
                expect(owner_page.get_by_role("heading", name="Services & eligibility")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Branch offerings").click()
                owner_page.get_by_role("button", name="Add branch offering").click()
                dialog = owner_page.get_by_role("dialog", name="Add branch offering")
                dialog.get_by_label("Branch").select_option(label="South Branch")
                dialog.get_by_label("Service").select_option(label="Haircut")
                dialog.get_by_label("Token prefix").fill("H")
                dialog.get_by_role("button", name="Create", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)

                # 5. Create South's independent counter via UI.
                owner_page.goto("/app/counters")
                expect(owner_page.get_by_role("heading", name="Counters", exact=True, level=1)).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Add counter").click()
                dialog = owner_page.get_by_role("dialog", name="Create counter")
                dialog.get_by_label("Branch").select_option(label="South Branch")
                dialog.get_by_label("Counter number").fill("1")
                dialog.get_by_label("Counter label").fill("South Desk")
                dialog.get_by_role("button", name="Create counter").click()
                expect(dialog).to_have_count(0, timeout=30000)
                # Counter table cell also contains "Counter #1", so an exact
                # text lookup for "South Desk" cannot match this cell.
                south_row = owner_page.locator(".data-table tbody tr").filter(has_text="South Desk")
                expect(south_row).to_be_visible(timeout=30000)
                expect(south_row).to_contain_text("South Branch")

                # 6. Assign South offering to South counter; open counter.
                owner_page.goto("/app/services")
                expect(owner_page.get_by_role("heading", name="Services & eligibility")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Counter eligibility").click()
                owner_page.get_by_role("button", name="Link counter to service").click()
                dialog = owner_page.get_by_role("dialog", name="Add counter mapping")
                dialog.get_by_label("Counter").select_option(label="South Branch · South Desk")
                dialog.get_by_label("Eligible branch offering").select_option(label="Haircut (H)")
                dialog.get_by_role("button", name="Create", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)

                owner_page.goto("/app/counters")
                expect(owner_page.get_by_role("heading", name="Counters", exact=True, level=1)).to_be_visible(timeout=30000)
                south_row = owner_page.locator(".data-table tr").filter(has_text="South Desk")
                expect(south_row).to_be_visible(timeout=30000)
                south_row.get_by_role("switch", name="Open or close South Desk").click()
                expect(south_row.get_by_text("Open", exact=True)).to_be_visible(timeout=30000)

                # 7. Read IDs through the real owner browser session (no ORM
                # inside Playwright). The server is authoritative for branch IDs.
                owner_page.goto("/app/queue")
                branch_selector = owner_page.get_by_role("combobox", name="Selected branch")
                expect(branch_selector.locator("option")).to_have_count(2, timeout=30000)
                choices = branch_selector.locator("option").evaluate_all(
                    "opts => opts.map(o => ({name: o.textContent.trim(), id: o.value}))"
                )
                north_id = int(next(item["id"] for item in choices if item["name"] == "North Branch"))
                south_id = int(next(item["id"] for item in choices if item["name"] == "South Branch"))
                business_id = owner_page.evaluate(
                    "async () => (await (await fetch('/api/v1/auth/me/', {credentials:'include'})).json()).business_id"
                )
                self.assertIsNotNone(business_id)
                south_counters = owner_page.evaluate(
                    """async ({business, branch}) => {
                        const url = `/api/v1/counters/?business=${business}&branch=${branch}&page_size=100`;
                        const res = await fetch(url, {credentials:'include', cache:'no-store'});
                        if (!res.ok) throw new Error(`Owner cannot list South counters: ${res.status}`);
                        const body = await res.json();
                        return Array.isArray(body) ? body : (body.results || []);
                    }""",
                    {"business": business_id, "branch": south_id},
                )
                south_counter_id = next(
                    (int(row["id"]) for row in south_counters if row.get("label") == "South Desk"), None
                )
                self.assertIsNotNone(south_counter_id, "Owner must see the South counter")

                # 8. Owner creates an actual STAFF account scoped to North.
                owner_page.goto("/app/staff")
                expect(owner_page.get_by_role("heading", name="Team members")).to_be_visible(timeout=30000)
                business_code = owner_page.locator(".team-code-panel strong").inner_text(timeout=30000).strip()
                self.assertTrue(business_code.startswith("QB-"))
                owner_page.locator(".page-heading").get_by_role("button", name="Create team account", exact=True).click()
                dialog = owner_page.get_by_role("dialog", name="Create team account")
                dialog.get_by_label("Email").fill(staff_email)
                dialog.get_by_label("Temporary password").fill(temp_password)
                dialog.get_by_label("Role").select_option("STAFF")
                dialog.get_by_role(
                    "checkbox",
                    name="All branches (including new branches)",
                    exact=True,
                ).uncheck()

                dialog.get_by_role(
                    "checkbox",
                    name="North Branch",
                    exact=True,
                ).check()

                dialog.get_by_role(
                    "checkbox",
                    name="South Branch",
                    exact=True,
                ).uncheck()

                expect(
                    dialog.get_by_role(
                        "checkbox",
                        name="North Branch",
                        exact=True,
                    )
                ).to_be_checked()

                expect(
                    dialog.get_by_role(
                        "checkbox",
                        name="South Branch",
                        exact=True,
                    )
                ).not_to_be_checked()
                dialog.get_by_role("button", name="Create login").click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(owner_page.locator(".team-created-card")).to_contain_text(staff_email, timeout=30000)
                member_row = owner_page.locator(".data-table tbody tr").filter(has_text=staff_email)
                expect(member_row).to_contain_text("North Branch", timeout=30000)

                # 9. Staff logs in, changes mandatory temporary password.
                staff_page.goto("/login")
                expect(staff_page.get_by_role("heading", name="Welcome back")).to_be_visible(timeout=30000)
                staff_page.get_by_label("Business code").fill(business_code)
                staff_page.get_by_label("Email address").fill(staff_email)
                staff_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill(temp_password)
                staff_page.get_by_role("button", name=re.compile("Sign in")).click()
                staff_page.wait_for_url(re.compile(r"/change-password(?:\?.*)?$"), timeout=30000)
                expect(staff_page.get_by_role("heading", name="Set your password")).to_be_visible(timeout=30000)
                staff_page.get_by_label("Temporary password").fill(temp_password)
                staff_page.get_by_label(re.compile(r"^New password\s*\*?$", re.I)).fill(new_password)
                staff_page.get_by_label("Confirm new password").fill(new_password)
                staff_page.get_by_role("button", name="Save password").click()
                staff_page.wait_for_url(re.compile(r"/app(?:\?.*)?$"), timeout=30000)

                # 10. On a real staff page, only North is available; South
                # must remain inaccessible even after a forced deep link.
                staff_page.goto(f"/app/queue?branch={south_id}")
                expect(staff_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                scoped_select = staff_page.get_by_role("combobox", name="Selected branch")
                expect(scoped_select.locator("option")).to_have_count(1, timeout=30000)
                expect(scoped_select.locator("option")).to_have_text("North Branch")
                expect(staff_page.get_by_text("North Desk", exact=True)).to_be_visible(timeout=30000)
                expect(staff_page.get_by_text("South Desk", exact=True)).to_have_count(0)
                expect(staff_page.get_by_role("button", name="Close queue", exact=True)).to_have_count(0)
                staff_page.reload()
                expect(staff_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                expect(staff_page.get_by_role("combobox", name="Selected branch").locator("option")).to_have_text("North Branch", timeout=30000)
                expect(staff_page.get_by_text("North Desk", exact=True)).to_be_visible(timeout=30000)

                # 11. Customers join both branches with separate browsers.
                north_page.goto(f"/q/{slug}/{north_slug}")
                expect(north_page.get_by_text("North Branch", exact=False).first).to_be_visible(timeout=30000)
                north_page.get_by_role("button", name=re.compile("Join this queue")).click()
                north_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(north_page.locator(".ticket-hero h1")).to_have_text("H-001")
                north_token = north_page.url.rsplit("/", 1)[-1]
                south_page.goto(f"/q/{slug}/{south_slug}")
                expect(south_page.get_by_text("South Branch", exact=False).first).to_be_visible(timeout=30000)
                south_page.get_by_role("button", name=re.compile("Join this queue")).click()
                south_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(south_page.locator(".ticket-hero h1")).to_have_text("H-001")
                south_token = south_page.url.rsplit("/", 1)[-1]
                self.assertNotEqual(north_token, south_token)

                # 12. An authenticated, password-changed Staff user attempts
                # to POST the South counter's call-next endpoint. This is a
                # real same-origin browser fetch WITH CSRF, not a forged 403
                # caused by a missing token. The server must deny access.
                denied = staff_page.evaluate(
                    """async ({business, southCounterId}) => {
                        const meRes = await fetch('/api/v1/auth/me/', {credentials:'include'});
                        const me = await meRes.json();
                        const csrfRes = await fetch('/api/v1/auth/csrf/', {credentials:'include'});
                        const csrfBody = await csrfRes.json();
                        const raw = document.cookie.split('; ').find(x => x.startsWith('csrftoken='));
                        const csrf = raw ? decodeURIComponent(raw.slice('csrftoken='.length))
                            : (csrfBody.csrfToken || csrfBody.csrf_token || csrfBody.token);
                        if (!csrf) throw new Error('Missing CSRF token; cannot test authorization');
                        const res = await fetch(
                            `/api/v1/counters/${southCounterId}/call-next/?business=${business}`, {
                            method:'POST', credentials:'include',
                            headers:{'Content-Type':'application/json','X-CSRFToken':csrf},
                            body:'{}',
                        });
                        let body={}; try {body=await res.json();} catch {}
                        return {meStatus:meRes.status, mustChange:me.must_change_password,
                                status:res.status, body};
                    }""",
                    {"business": business_id, "southCounterId": south_counter_id},
                )
                self.assertEqual(denied["meStatus"], 200, denied)
                self.assertIs(denied["mustChange"], False, denied)
                self.assertIn(denied["status"], (403, 404),
                              f"Staff must not be able to call South counter: {denied}")
                self.assertNotIn("csrf", str(denied["body"]).lower(),
                                 f"Authorization test accidentally failed on CSRF: {denied}")
                south_page.reload()
                expect(south_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)

                # 13. Permitted North operations work; South stays untouched.
                staff_page.goto("/app/queue")
                expect(staff_page.get_by_text("North Desk", exact=True)).to_be_visible(timeout=30000)
                expect(staff_page.get_by_role("button", name="Call next")).to_be_enabled(timeout=30000)
                staff_page.get_by_role("button", name="Call next").click()
                expect(staff_page.get_by_role("button", name="Start service")).to_be_visible(timeout=30000)
                north_page.reload()
                expect(north_page.get_by_role("heading", name="It's your turn!")).to_be_visible(timeout=30000)
                south_page.reload()
                expect(south_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)

            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (
                    ("staff-owner", owner_page), ("staff-member", staff_page),
                    ("staff-north", north_page), ("staff-south", south_page),
                ):
                    if page is not None:
                        try:
                            page.screenshot(path=str(journey.ARTIFACTS / f"{label}-failure.png"), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        # ORM only after Playwright exits; avoids SynchronousOnlyOperation.
        business = Business.objects.get(slug=slug)
        north = Branch.objects.get(business=business, slug=north_slug)
        south = Branch.objects.get(business=business, slug=south_slug)
        member = Membership.objects.get(business=business, user__email=staff_email)
        self.assertEqual(member.role, Membership.Role.STAFF)
        self.assertTrue(member.is_active)
        self.assertEqual(member.branch_id, north.id)

        self.assertIsNotNone(member.role_config_id)

        self.assertEqual(
            member.role_config.code,
            "STAFF",
        )

        self.assertEqual(
            member.role_config.business_id,
            business.pk,
        )

        self.assertFalse(member.all_branches)

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk", flat=True
                )
            ),
            {north.pk},
        )
        self.assertFalse(get_user_model().objects.get(email=staff_email).must_change_password)
        north_counter = Counter.objects.get(branch=north, number=1)
        south_counter = Counter.objects.get(branch=south, number=1)
        self.assertTrue(north_counter.is_open)
        self.assertTrue(south_counter.is_open)
        north_ticket = Ticket.objects.get(tracking_token=north_token)
        south_ticket = Ticket.objects.get(tracking_token=south_token)
        self.assertEqual(north_ticket.status, Ticket.Status.CALLED)
        self.assertEqual(north_ticket.counter_id, north_counter.pk)
        self.assertEqual(south_ticket.status, Ticket.Status.WAITING)
        self.assertIsNone(south_ticket.counter_id)
        self.assertEqual(TicketEvent.objects.filter(ticket=north_ticket, to_status=Ticket.Status.CALLED).count(), 1)
        self.assertEqual(TicketEvent.objects.filter(ticket=south_ticket, to_status=Ticket.Status.CALLED).count(), 0)
