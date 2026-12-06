"""QueueBee v4 browser regression: activation and direct counter operations.
Run with backend.browser_test_settings; no development database is used.
"""
import re
import uuid

from playwright.sync_api import expect, sync_playwright

from businesses.models import Branch, BranchService, Business, Counter, CounterService
from queues.models import Ticket, TicketEvent
from browser_tests import test_browser_journey as journey


class V4CounterOperationsBrowserTests(journey.FullBrowserJourneyTests):
    # Reuse the existing live-server harness, not the inherited test itself.
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_activate_and_open_counter_from_guidance_then_serve(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"v4-counter-ops-{suffix}"
        branch_slug = "operations-branch"
        password = "QueueBeeBrowserTest!2026"
        owner_page = customer_page = None
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                owner_context = browser.new_context(base_url=self._frontend_url)
                customer_context = browser.new_context(base_url=self._frontend_url)
                owner_page = owner_context.new_page()
                customer_page = customer_context.new_page()
                # Independent real browser registration and setup.
                owner_page.goto("/register")
                expect(owner_page.get_by_role("heading", name="Create your account")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Business name").fill("V4 Counter Operations")
                owner_page.get_by_label("Business URL").fill(slug)
                owner_page.get_by_label("Work email").fill(f"ops-{suffix}@queuebee.test")
                owner_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill(password)
                owner_page.get_by_label("Confirm password").fill(password)
                owner_page.get_by_role("radio", name=re.compile("Starter", re.I)).click()
                owner_page.get_by_role("button", name="Create account & business").click()
                expect(owner_page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Continue to setup").click()
                expect(owner_page.get_by_role("heading", name="Create your first branch")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Branch name").fill("Operations Branch")
                owner_page.get_by_label("Branch slug").fill(branch_slug)
                owner_page.get_by_label("Address (optional)").fill("Dhaka")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="What service do you offer?")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Service name").fill("Haircut")
                owner_page.get_by_label("Service slug").fill("haircut")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Offer this service at your branch")).to_be_visible(timeout=30000)
                owner_page.get_by_label(re.compile("Ticket prefix")).fill("H")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Set up a service counter")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Counter number").fill("1")
                owner_page.get_by_label("Counter label").fill("Operations Desk")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Connect the counter")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Connect and open counter").click()
                expect(owner_page.get_by_role("heading", name="Ready to welcome customers!")).to_be_visible(timeout=30000)

                nav = owner_page.get_by_role("navigation", name="Main navigation")
                step = owner_page.get_by_role("region", name="Recommended next step")
                nav.get_by_role("link", name="Counters", exact=True).click()
                expect(owner_page.get_by_role("heading", name="Counters", exact=True, level=1)).to_be_visible(timeout=30000)
                row = owner_page.get_by_role("row").filter(has_text="Operations Desk")
                open_switch = row.get_by_role("switch", name="Open or close Operations Desk", exact=True)
                active_switch = row.get_by_role("switch", name="Activate Operations Desk", exact=True)
                expect(open_switch).to_have_attribute("aria-checked", "true", timeout=30000)
                expect(active_switch).to_have_attribute("aria-checked", "true")

                # Close before deactivating, as required by CounterDetail.
                open_switch.click()
                expect(open_switch).to_have_attribute("aria-checked", "false", timeout=30000)
                active_switch.click()
                expect(active_switch).to_have_attribute("aria-checked", "false", timeout=30000)
                expect(open_switch).to_be_disabled()
                expect(step.get_by_role("heading", name="Activate a counter", exact=True)).to_be_visible(timeout=30000)

                # Live Queue should not permit operations on an inactive counter.
                row.get_by_role("link", name="Live queue", exact=True).click()
                expect(owner_page.get_by_role("heading", name="Live queue dashboard", exact=True)).to_be_visible(timeout=30000)
                expect(step.get_by_role("heading", name="Counters are inactive", exact=True)).to_be_visible(timeout=30000)
                card = owner_page.locator(".counter-card").filter(has_text="Operations Desk")
                expect(card.get_by_role("button", name="Open", exact=True)).to_be_disabled()
                expect(card.get_by_role("button", name="Call next", exact=True)).to_be_disabled()
                step.get_by_role("link", name="Manage counters", exact=True).click()

                # Activate via the v4 recommendation, then open via its next action.
                expect(step.get_by_role("heading", name="Activate a counter", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("button", name="Activate counter", exact=True).click()
                expect(active_switch).to_have_attribute("aria-checked", "true", timeout=30000)
                expect(open_switch).to_have_attribute("aria-checked", "false")
                expect(open_switch).to_be_enabled()
                expect(step.get_by_role("heading", name="Ready to start serving", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("button", name="Open counter", exact=True).click()
                expect(open_switch).to_have_attribute("aria-checked", "true", timeout=30000)
                expect(step).to_have_count(0, timeout=30000)
                expect(row.get_by_text("Haircut", exact=True)).to_be_visible()

                # Close again to exercise the distinct direct Live Queue CTA.
                open_switch.click()
                expect(open_switch).to_have_attribute("aria-checked", "false", timeout=30000)
                row.get_by_role("link", name="Live queue", exact=True).click()
                expect(step.get_by_role("heading", name="Counters are closed", exact=True)).to_be_visible(timeout=30000)
                call = card.get_by_role("button", name="Call next", exact=True)
                expect(call).to_be_disabled()
                step.get_by_role("button", name="Open counter", exact=True).click()
                expect(card.get_by_role("button", name="Close", exact=True)).to_be_visible(timeout=30000)
                expect(call).to_be_enabled(timeout=30000)
                expect(step).to_have_count(0, timeout=30000)

                # A real anonymous customer joins, then owner serves the ticket.
                customer_page.goto(f"/q/{slug}/{branch_slug}")
                expect(customer_page.get_by_text("Haircut", exact=True).first).to_be_visible(timeout=30000)
                customer_page.get_by_role("button", name=re.compile("Join this queue")).click()
                customer_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(customer_page.locator(".ticket-hero h1")).to_have_text("H-001", timeout=30000)
                owner_page.bring_to_front()
                waiting = owner_page.locator(".queue-column.is-waiting .ticket-card").filter(has_text="H-001")
                expect(waiting).to_be_visible(timeout=30000)
                call.click()
                called = owner_page.locator(".queue-column.is-called .ticket-card").filter(has_text="H-001")
                expect(called).to_be_visible(timeout=30000)
                expect(call).to_be_disabled()
                called.get_by_role("button", name="Start service", exact=True).click()
                serving = owner_page.locator(".queue-column.is-serving .ticket-card").filter(has_text="H-001")
                expect(serving).to_be_visible(timeout=30000)
                expect(call).to_be_disabled()
                serving.get_by_role("button", name="Complete service", exact=True).click()
                expect(serving).to_have_count(0, timeout=30000)
                expect(call).to_be_enabled(timeout=30000)
                customer_page.reload()
                expect(customer_page.get_by_role("heading", name="All done. Thank you!")).to_be_visible(timeout=30000)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (("owner", owner_page), ("customer", customer_page)):
                    if page is not None:
                        try:
                            page.screenshot(path=str(journey.ARTIFACTS / f"v4-counter-operations-{label}-failure.png"), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        # ORM verification must run outside sync_playwright.
        business = Business.objects.get(slug=slug)
        branch = Branch.objects.get(business=business, slug=branch_slug)
        offering = BranchService.objects.get(branch=branch)
        counter = Counter.objects.get(business=business, branch=branch, number=1)
        self.assertTrue(counter.is_active)
        self.assertTrue(counter.is_open)
        self.assertTrue(CounterService.objects.filter(counter=counter, branch_service=offering, is_active=True).exists())
        ticket = Ticket.objects.get(business=business, branch=branch)
        self.assertEqual(ticket.display_token, "H-001")
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertEqual(list(TicketEvent.objects.filter(ticket=ticket).order_by("id").values_list("to_status", flat=True)),
                         ["WAITING", "CALLED", "SERVING", "COMPLETED"])
