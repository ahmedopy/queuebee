"""QueueBee Chunk 14A: real-browser customer waiting-ticket cancellation.

Install: backend/browser_tests/test_browser_cancel.py
Run with file-backed SQLite test settings (not the default in-memory DB):

    python manage.py test browser_tests.test_browser_cancel \
        --settings=backend.browser_test_settings --verbosity 2

This reuses the proven Next.js + Django LiveServerTestCase harness from
browser_tests.test_browser_journey. It creates a disposable test business,
branch, service, and counter via actual UI, joins via the public QR page,
cancels via the confirmation modal, and validates UI and database state.

The base browser journey test is intentionally NOT inherited as an additional
runnable test; it was already tested in Chunk 13B.
"""

import re
import uuid

from playwright.sync_api import expect, sync_playwright
from queues.models import Ticket, TicketEvent

from browser_tests import test_browser_journey as journey


class CustomerCancellationBrowserTests(journey.FullBrowserJourneyTests):
    # Avoid running the base class's complete-service scenario a second time.
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_customer_cancels_waiting_ticket_and_queue_updates(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"e2e-cancel-{suffix}"
        branch_slug = "main-branch"
        browser = None

        # Django ORM assertions must happen AFTER leaving sync_playwright().
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            owner_page = customer_page = None
            try:
                # Deliberately use separate browser contexts for owner/customer.
                owner = browser.new_context(base_url=self._frontend_url)
                customer = browser.new_context(base_url=self._frontend_url)
                owner_page = owner.new_page()
                customer_page = customer.new_page()

                # Same already-verified UI registration + setup path as Chunk 13B.
                owner_page.goto("/register")
                expect(owner_page.get_by_role("heading", name="Create your account")).to_be_visible()
                owner_page.get_by_label("Business name").fill("QueueBee Cancel E2E")
                owner_page.get_by_label("Business URL").fill(slug)
                owner_page.get_by_label("Work email").fill(f"cancel-{suffix}@queuebee.test")
                owner_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_label("Confirm password").fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_role("radio", name=re.compile("Starter", re.I)).click()
                owner_page.get_by_role("button", name=re.compile("Create account & business")).click()
                expect(owner_page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name=re.compile("Continue to setup")).click()

                expect(owner_page.get_by_role("heading", name="Create your first branch")).to_be_visible(timeout=30000)
                owner_page.get_by_label("Branch name").fill("Main Branch")
                owner_page.get_by_label("Branch slug").fill(branch_slug)
                owner_page.get_by_label("Address (optional)").fill("Dhaka")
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
                owner_page.get_by_label("Counter label").fill("Desk 1")
                owner_page.get_by_role("button", name="Save and continue").click()
                expect(owner_page.get_by_role("heading", name="Connect the counter")).to_be_visible()
                owner_page.get_by_role("button", name="Connect and open counter").click()
                expect(owner_page.get_by_role("heading", name="Ready to welcome customers!")).to_be_visible()

                # Real customer joins a waiting queue using the public UI.
                customer_page.goto(f"/q/{slug}/{branch_slug}")
                expect(customer_page.get_by_text("Haircut", exact=True).first).to_be_visible(timeout=30000)
                customer_page.get_by_role("button", name=re.compile("Join this queue")).click()
                customer_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(customer_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)
                expect(customer_page.locator(".ticket-hero h1")).to_have_text("H-001")

                # Ensure the public tracking endpoint tells the *original*
                # browser it may cancel. This currently might reveal a missing
                # `can_cancel` field in TicketSerializer: do NOT weaken the test.
                tracker = customer_page.evaluate("""async () => {
                    const response = await fetch(location.pathname.replace(/^\\/t\\//, '/api/v1/public/tickets/') , {
                        credentials: 'include', cache: 'no-store'
                    });
                    return {status: response.status, body: await response.json()};
                }""")
                self.assertEqual(tracker["status"], 200)
                self.assertEqual(tracker["body"].get("status"), "WAITING")
                self.assertIs(
                    tracker["body"].get("can_cancel"), True,
                    "Public tracking API must return can_cancel=true for the "
                    "original browser's WAITING ticket. Check TicketSerializer "
                    "and PublicTicket serializer context."
                )

                # Cancel by clicking the actual confirmation modal controls.
                customer_page.get_by_role("button", name="Cancel my waiting ticket").click()
                expect(customer_page.get_by_text("Cancel your waiting ticket?")).to_be_visible()
                customer_page.get_by_role("button", name="Cancel ticket", exact=True).click()
                expect(customer_page.get_by_role("heading", name="Ticket cancelled")).to_be_visible(timeout=30000)
                expect(customer_page.get_by_role("button", name="Cancel my waiting ticket")).to_have_count(0)

                # A fresh GET after reload must still show the persisted status.
                customer_page.reload()
                expect(customer_page.get_by_role("heading", name="Ticket cancelled")).to_be_visible(timeout=30000)

                # Owner's real dashboard must no longer show a WAITING ticket.
                owner_page.goto("/app/queue")
                expect(owner_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                expect(owner_page.get_by_role("combobox", name="Selected branch")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Refresh now").click()
                expect(owner_page.get_by_text("No one is waiting right now.")).to_be_visible(timeout=30000)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (("cancel-owner", owner_page), ("cancel-customer", customer_page)):
                    if page is not None:
                        try:
                            page.screenshot(path=str(journey.ARTIFACTS / f"{label}-failure.png"), full_page=True)
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        # Only access Django ORM after Playwright's sync event loop exits.
        ticket = Ticket.objects.select_related("business", "branch").get(business__slug=slug)
        self.assertEqual(ticket.status, Ticket.Status.CANCELLED)
        self.assertEqual(ticket.display_token, "H-001")
        self.assertIsNotNone(ticket.closed_at)
        self.assertEqual(
            list(TicketEvent.objects.filter(ticket=ticket).order_by("id").values_list("to_status", flat=True)),
            ["WAITING", "CANCELLED"],
        )
        self.assertFalse(Ticket.objects.filter(business=ticket.business, status=Ticket.Status.WAITING).exists())
