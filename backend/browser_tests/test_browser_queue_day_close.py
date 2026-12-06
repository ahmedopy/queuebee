"""QueueBee Chunk 14C: real-browser close queue day E2E test.

Install as: backend/browser_tests/test_browser_queue_day_close.py

Run in PowerShell from D:\\QueueBee\\backend:
    python manage.py test browser_tests.test_browser_queue_day_close --settings=backend.browser_test_settings --verbosity 2

Reuses the proven Chunk 13B Next.js / Django LiveServerTestCase harness.
Uses only a disposable, FILE-BACKED SQLite test database. Does NOT touch
production or the developer's normal db.sqlite3; does not change migrations.

Coverage:
  - Owner registers and configures a branch/service/counter through UI.
  - Independent visitors join the queue; tickets H-001 and H-002 are issued.
  - First visitor is CALLED; second stays WAITING.
  - Owner closes the queue day via real UI + confirmation modal.
  - Both CALLED and WAITING tickets become EXPIRED in their tracking UIs.
  - A third browser's fresh, CSRF-protected public join POST receives HTTP 409.
  - ORM verifies the queue day, both tickets, and transition event histories.

Important: ORM assertions happen AFTER sync_playwright exits, to avoid
Django's SynchronousOnlyOperation from Playwright's asyncio event loop.
"""

import re
import uuid

from playwright.sync_api import expect, sync_playwright

from businesses.models import Business
from queues.models import QueueDay, Ticket, TicketEvent
from browser_tests import test_browser_journey as journey


class QueueDayCloseBrowserTests(journey.FullBrowserJourneyTests):
    # Inherit the working Next.js server/test-db lifecycle, but not the
    # complete-service test itself (which has already passed as Chunk 13B).
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_close_expires_called_and_waiting_and_blocks_new_join(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"e2e-close-{suffix}"
        branch_slug = "main-branch"
        owner_page = called_page = waiting_page = blocked_page = None
        called_token = waiting_token = None

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                owner = browser.new_context(base_url=self._frontend_url)
                first_customer = browser.new_context(base_url=self._frontend_url)
                second_customer = browser.new_context(base_url=self._frontend_url)
                third_customer = browser.new_context(base_url=self._frontend_url)
                owner_page = owner.new_page()
                called_page = first_customer.new_page()
                waiting_page = second_customer.new_page()
                blocked_page = third_customer.new_page()

                # 1. Proven registration / first-branch setup flow.
                owner_page.goto("/register")
                expect(owner_page.get_by_role("heading", name="Create your account")).to_be_visible()
                owner_page.get_by_label("Business name").fill("QueueBee Close Day E2E")
                owner_page.get_by_label("Business URL").fill(slug)
                owner_page.get_by_label("Work email").fill(f"closeday-{suffix}@queuebee.test")
                owner_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_label("Confirm password").fill("QueueBeeBrowserTest!2026")
                owner_page.get_by_role("radio", name=re.compile(r"Starter", re.I)).click()
                owner_page.get_by_role("button", name=re.compile(r"Create account & business")).click()
                expect(owner_page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name=re.compile(r"Continue to setup")).click()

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
                expect(owner_page.get_by_role("heading", name="Ready to welcome customers!")).to_be_visible(timeout=30000)

                # 2. Two independent customers get H-001 and H-002.
                public_url = f"/q/{slug}/{branch_slug}"
                called_page.goto(public_url)
                expect(called_page.get_by_text("Haircut", exact=True).first).to_be_visible(timeout=30000)

                # Capture the public offering ID BEFORE closing the day, so
                # the final blocked-join check works even if closed services
                # are hidden from the QR page.
                offering_id = called_page.evaluate(
                    """async ({ slug, branch }) => {
                        const r = await fetch(`/api/v1/public/${slug}/${branch}/services/`,
                            {credentials:'include', cache:'no-store'});
                        if (!r.ok) throw new Error(`Public services HTTP ${r.status}`);
                        const body = await r.json();
                        const s = body.services?.[0];
                        if (!s) throw new Error('No public branch offering available');
                        return s.branch_service_id ?? s.id;
                    }""",
                    {"slug": slug, "branch": branch_slug},
                )
                self.assertIsNotNone(offering_id)

                called_page.get_by_role("button", name=re.compile("Join this queue")).click()
                called_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(called_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)
                expect(called_page.locator(".ticket-hero h1")).to_have_text("H-001")
                called_token = called_page.url.rsplit("/", 1)[-1]

                waiting_page.goto(public_url)
                expect(waiting_page.get_by_text("Haircut", exact=True).first).to_be_visible(timeout=30000)
                waiting_page.get_by_role("button", name=re.compile("Join this queue")).click()
                waiting_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(waiting_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)
                expect(waiting_page.locator(".ticket-hero h1")).to_have_text("H-002")
                waiting_token = waiting_page.url.rsplit("/", 1)[-1]
                self.assertNotEqual(called_token, waiting_token)

                # 3. Call H-001, leave H-002 waiting.
                owner_page.goto("/app/queue")
                expect(owner_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                expect(owner_page.get_by_text("H-002", exact=True)).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Call next").click()
                expect(owner_page.get_by_role("button", name="Start service")).to_be_visible(timeout=30000)
                called_page.reload()
                expect(called_page.get_by_role("heading", name="It's your turn!")).to_be_visible(timeout=30000)
                waiting_page.reload()
                expect(waiting_page.get_by_role("heading", name="You're in the queue!")).to_be_visible(timeout=30000)

                # 4. Close today's queue day using the actual modal.
                # QueueDay is automatically created when the first join occurs.
                owner_page.get_by_role("button", name="Close queue", exact=True).click()
                expect(owner_page.get_by_text("Close this queue day?")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Close queue day", exact=True).click()
                expect(owner_page.get_by_text("No one is waiting right now.")).to_be_visible(timeout=30000)
                expect(owner_page.get_by_text("No tickets have been called.")).to_be_visible(timeout=30000)
                expect(owner_page.get_by_role("button", name="Close queue", exact=True)).to_have_count(0, timeout=30000)

                # 5. Both customer tracking pages persistently show EXPIRED.
                called_page.reload()
                expect(called_page.get_by_role("heading", name="This ticket has expired")).to_be_visible(timeout=30000)
                waiting_page.reload()
                expect(waiting_page.get_by_role("heading", name="This ticket has expired")).to_be_visible(timeout=30000)

                # 6. Fresh anonymous browser: CSRF-protected direct public
                # POST, using the same real Next.js rewrite as the UI.
                # Even if the QR page hides its offering, the server must
                # reject a new join. An HTTP 403 would indicate a CSRF issue;
                # the actual expected business-rule response is HTTP 409.
                blocked_page.goto(public_url)
                blocked_join = blocked_page.evaluate(
                    """async ({ slug, branch, offeringId }) => {
                        const csrfResponse = await fetch('/api/v1/auth/csrf/',
                            { credentials: 'include', cache: 'no-store' });
                        if (!csrfResponse.ok) {
                            throw new Error(`CSRF bootstrap failed: ${csrfResponse.status}`);
                        }
                        const bootstrap = await csrfResponse.json();
                        const cookie = document.cookie.split('; ')
                            .find(x => x.startsWith('csrftoken='));
                        const csrf = cookie
                            ? decodeURIComponent(cookie.slice('csrftoken='.length))
                            : (bootstrap.csrfToken || bootstrap.csrf_token || bootstrap.token);
                        if (!csrf) throw new Error('No CSRF token available');
                        const response = await fetch(
                            `/api/v1/public/${slug}/${branch}/join/`, {
                                method: 'POST',
                                credentials: 'include',
                                cache: 'no-store',
                                headers: {'Content-Type':'application/json', 'X-CSRFToken':csrf},
                                body: JSON.stringify({
                                    branch_service_id: offeringId,
                                    request_id: crypto.randomUUID(),
                                }),
                            });
                        let body;
                        try { body = await response.json(); } catch { body = {}; }
                        return {status:response.status, body};
                    }""",
                    {"slug": slug, "branch": branch_slug, "offeringId": offering_id},
                )
                self.assertEqual(
                    blocked_join["status"], 409,
                    f"New customer join after closure must return HTTP 409; got {blocked_join}",
                )

            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (
                    ("close-owner", owner_page),
                    ("close-called", called_page),
                    ("close-waiting", waiting_page),
                    ("close-blocked", blocked_page),
                ):
                    if page is not None:
                        try:
                            page.screenshot(
                                path=str(journey.ARTIFACTS / f"{label}-failure.png"),
                                full_page=True,
                            )
                        except Exception:
                            pass
                raise
            finally:
                browser.close()

        # 7. Django ORM only OUTSIDE the Playwright event loop.
        business = Business.objects.get(slug=slug)
        day = QueueDay.objects.get(
            branch_service__branch__business=business,
            branch_service__branch__slug=branch_slug,
        )
        self.assertEqual(day.status, QueueDay.Status.CLOSED)
        self.assertEqual(day.last_number, 2)
        self.assertIsNotNone(day.closed_at)

        called = Ticket.objects.get(tracking_token=called_token)
        waiting = Ticket.objects.get(tracking_token=waiting_token)
        self.assertEqual(called.business_id, business.id)
        self.assertEqual(waiting.business_id, business.id)
        self.assertEqual(called.status, Ticket.Status.EXPIRED)
        self.assertEqual(waiting.status, Ticket.Status.EXPIRED)
        self.assertEqual(called.display_token, "H-001")
        self.assertEqual(waiting.display_token, "H-002")
        self.assertIsNotNone(called.closed_at)
        self.assertIsNotNone(waiting.closed_at)
        self.assertFalse(
            Ticket.objects.filter(business=business, status=Ticket.Status.WAITING).exists()
        )
        self.assertEqual(
            list(TicketEvent.objects.filter(ticket=called).order_by("id")
                 .values_list("to_status", flat=True)),
            [Ticket.Status.WAITING, Ticket.Status.CALLED, Ticket.Status.EXPIRED],
        )
        self.assertEqual(
            list(TicketEvent.objects.filter(ticket=waiting).order_by("id")
                 .values_list("to_status", flat=True)),
            [Ticket.Status.WAITING, Ticket.Status.EXPIRED],
        )
        self.assertEqual(Ticket.objects.filter(business=business).count(), 2)
