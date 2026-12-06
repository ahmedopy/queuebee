"""QueueBee Chunk 14B: two-branch browser isolation, using real Next.js UI.

Save as: backend/browser_tests/test_browser_branch_isolation.py

Run from backend with the already-working FILE-BACKED SQLite test settings:
    python manage.py test browser_tests.test_browser_branch_isolation \
      --settings=backend.browser_test_settings --verbosity 2

Prerequisites: The working Chunk 13B test_browser_journey.py remains installed.
Do not run against production. Django creates and destroys a separate test DB.

Test: register on BUSINESS plan; build branch A through UI setup; create
branch B, its offering/counter/eligibility through UI; have two independent
anonymous browsers join both branch QR pages; call next in one branch and
verify the other remains waiting; call next in second; verify persistent
branch/service/counter linkage after the Playwright event loop is closed.
"""

import re
import uuid

from playwright.sync_api import expect, sync_playwright

from businesses.models import Branch, BranchService, Business, Counter, CounterService, SaaSPlan
from queues.models import Ticket, TicketEvent
from browser_tests import test_browser_journey as journey


class BranchIsolationBrowserTests(journey.FullBrowserJourneyTests):
    # Reuse the proven Next.js + LiveServerTestCase setup, but not its test.
    test_registration_setup_join_call_start_complete_through_browser = None

    def setUp(self):
        super().setUp()
        SaaSPlan.objects.create(
            code="BUSINESS", name="Business",
            max_branches=3, max_counters=10, max_members=15,
        )

    def test_01_two_branches_have_independent_customer_queues(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"e2e-multibranch-{suffix}"
        north_slug, south_slug = "north", "south"
        owner_page = north_page = south_page = None

        # No Django ORM calls while sync_playwright() is active: Playwright
        # executes an asyncio event loop and synchronous ORM would fail.
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                owner_context = browser.new_context(base_url=self._frontend_url)
                north_context = browser.new_context(base_url=self._frontend_url)
                south_context = browser.new_context(base_url=self._frontend_url)
                owner_page = owner_context.new_page()
                north_page = north_context.new_page()
                south_page = south_context.new_page()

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

                # 7. Two different anonymous customer contexts visit different QR
                # pages. Both branches should issue their OWN H-001 ticket.
                north_page.goto(f"/q/{slug}/{north_slug}")
                expect(north_page.get_by_text("North Branch", exact=False).first).to_be_visible(timeout=30000)
                north_page.get_by_role("button", name=re.compile("Join this queue")).click()
                north_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(north_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)
                expect(north_page.locator(".ticket-hero h1")).to_have_text("H-001")
                north_token = north_page.url.rsplit("/", 1)[-1]

                south_page.goto(f"/q/{slug}/{south_slug}")
                expect(south_page.get_by_text("South Branch", exact=False).first).to_be_visible(timeout=30000)
                south_page.get_by_role("button", name=re.compile("Join this queue")).click()
                south_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(south_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)
                expect(south_page.locator(".ticket-hero h1")).to_have_text("H-001")
                south_token = south_page.url.rsplit("/", 1)[-1]
                self.assertNotEqual(north_token, south_token, "Customers must receive unique tracking tokens")

                # 8. Live queue: calling in NORTH must never call SOUTH.
                owner_page.goto("/app/queue")
                expect(owner_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                branch_selector = owner_page.get_by_role("combobox", name="Selected branch")
                expect(branch_selector.locator("option")).to_have_count(2, timeout=30000)
                branch_selector.select_option(label="North Branch")
                expect(owner_page.get_by_text("North Desk", exact=True)).to_be_visible(timeout=30000)
                expect(owner_page.get_by_text("H-001", exact=True).first).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Call next").click()
                expect(owner_page.get_by_role("button", name="Start service")).to_be_visible(timeout=30000)

                # Switch to SOUTH: its ticket must still be WAITING and its
                # counter must be idle even though North called H-001.
                branch_selector.select_option(label="South Branch")
                expect(owner_page.get_by_text("South Desk", exact=True)).to_be_visible(timeout=30000)
                expect(owner_page.get_by_text("No tickets have been called.")).to_be_visible(timeout=30000)
                expect(owner_page.get_by_text("H-001", exact=True).first).to_be_visible(timeout=30000)
                south_page.reload()
                expect(south_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)

                # South may call its ticket independently.
                owner_page.get_by_role("button", name="Call next").click()
                expect(owner_page.get_by_role("button", name="Start service")).to_be_visible(timeout=30000)

            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (("branch-owner", owner_page), ("branch-north", north_page), ("branch-south", south_page)):
                    if page is not None:
                        try:
                            page.screenshot(path=str(journey.ARTIFACTS / f"{label}-failure.png"), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        # 9. ORM verification OUTSIDE sync_playwright() context.
        business = Business.objects.get(slug=slug)
        self.assertEqual(business.subscription.plan.code, "BUSINESS")
        north = Branch.objects.get(business=business, slug=north_slug)
        south = Branch.objects.get(business=business, slug=south_slug)
        self.assertNotEqual(north.pk, south.pk)
        north_offering = BranchService.objects.get(branch=north, service__slug="haircut")
        south_offering = BranchService.objects.get(branch=south, service__slug="haircut")
        self.assertEqual(north_offering.token_prefix, "H")
        self.assertEqual(south_offering.token_prefix, "H")
        north_counter = Counter.objects.get(branch=north, number=1)
        south_counter = Counter.objects.get(branch=south, number=1)
        self.assertTrue(CounterService.objects.filter(counter=north_counter, branch_service=north_offering).exists())
        self.assertTrue(CounterService.objects.filter(counter=south_counter, branch_service=south_offering).exists())
        self.assertTrue(south_counter.is_open)

        north_ticket = Ticket.objects.get(business=business, branch=north)
        south_ticket = Ticket.objects.get(business=business, branch=south)
        self.assertEqual(north_ticket.display_token, "H-001")
        self.assertEqual(south_ticket.display_token, "H-001")
        self.assertNotEqual(north_ticket.tracking_token, south_ticket.tracking_token)
        self.assertEqual(north_ticket.status, Ticket.Status.CALLED)
        self.assertEqual(south_ticket.status, Ticket.Status.CALLED)
        self.assertEqual(north_ticket.counter_id, north_counter.pk)
        self.assertEqual(south_ticket.counter_id, south_counter.pk)
        self.assertEqual(TicketEvent.objects.filter(ticket=north_ticket, to_status=Ticket.Status.CALLED).count(), 1)
        self.assertEqual(TicketEvent.objects.filter(ticket=south_ticket, to_status=Ticket.Status.CALLED).count(), 1)
