"""v4 UX regression: branch offering and counter eligibility guidance.

Run using backend.browser_test_settings, not the development database.
"""
import re
import uuid

from playwright.sync_api import expect, sync_playwright

from businesses.models import Branch, BranchService, Business, Counter, CounterService, Service
from browser_tests import test_browser_journey as journey


class V4CounterEligibilityBrowserTests(journey.FullBrowserJourneyTests):
    # Reuse the known browser harness without collecting its original test.
    test_registration_setup_join_call_start_complete_through_browser = None

    def test_01_offering_and_mapping_update_counter_guidance(self):
        suffix = uuid.uuid4().hex[:9]
        slug = f"v4-eligibility-{suffix}"
        password = "QueueBeeBrowserTest!2026"

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(base_url=self._frontend_url)
                page.goto("/register")
                expect(page.get_by_role("heading", name="Create your account")).to_be_visible(timeout=30000)
                page.get_by_label("Business name").fill("QueueBee V4 Guidance")
                page.get_by_label("Business URL").fill(slug)
                page.get_by_label("Work email").fill(f"guidance-{suffix}@queuebee.test")
                page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill(password)
                page.get_by_label("Confirm password").fill(password)
                page.get_by_role("radio", name=re.compile(r"Starter", re.I)).click()
                page.get_by_role("button", name=re.compile(r"Create account & business")).click()
                expect(page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                page.get_by_role("button", name=re.compile(r"Continue to setup")).click()
                expect(page.get_by_role("heading", name="Create your first branch")).to_be_visible(timeout=30000)

                nav = page.get_by_role("navigation", name="Main navigation")
                step = page.get_by_role("region", name="Recommended next step")

                # Overview: the empty business recommends a branch, not live queue.
                nav.get_by_role("link", name="Overview", exact=True).click()
                expect(step.get_by_role("heading", name="Set up your branch", exact=True)).to_be_visible(timeout=30000)
                expect(
                    step.get_by_role(
                        "link",
                        name="Create branch",
                        exact=True,
                    )
                ).to_have_attribute(
                    "href",
                    "/app/branches",
                    timeout=30000,
                )

                # Counters: follow the recommended action to create the missing branch.
                nav.get_by_role("link", name="Counters", exact=True).click()
                expect(step.get_by_role("heading", name="Create your first branch", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("link", name="Create branch", exact=True).click()
                expect(page.get_by_role("heading", name="Branches", exact=True, level=1)).to_be_visible(timeout=30000)
                expect(page.locator(".empty-state").get_by_text("No branches yet", exact=True)).to_be_visible(timeout=30000)
                page.get_by_role("button", name="Create branch", exact=True).click()
                dialog = page.get_by_role("dialog", name="Add a new branch")
                dialog.get_by_label("Branch name").fill("Guidance Branch")
                dialog.get_by_label("Branch slug").fill("guidance-branch")
                dialog.get_by_role("button", name="Create branch", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(page.get_by_role("cell").get_by_text("Guidance Branch", exact=True)).to_be_visible(timeout=30000)

                # Overview must now recommend counters; counters must recommend service.
                nav.get_by_role("link", name="Overview", exact=True).click()
                expect(step.get_by_role("heading", name="Get a counter ready", exact=True)).to_be_visible(timeout=30000)
                expect(
                    step.get_by_role(
                        "link",
                        name="Set up counters",
                        exact=True,
                    )
                ).to_have_attribute(
                    "href",
                    "/app/counters",
                    timeout=30000,
                )
                step.get_by_role("link", name="Set up counters", exact=True).click()
                expect(step.get_by_role("heading", name="First, add a service", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("link", name="Create service", exact=True).click()
                page.wait_for_url(re.compile(r"/app/services\?tab=services$"), timeout=30000)
                expect(step.get_by_role("heading", name="No services yet", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("button", name="Create service", exact=True).click()
                dialog = page.get_by_role("dialog", name="Add service")
                dialog.get_by_label("Service name").fill("Guidance Service")
                dialog.get_by_label("Service slug").fill("guidance-service")
                dialog.get_by_role("button", name="Create", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(page.get_by_role("cell").get_by_text("Guidance Service", exact=True)).to_be_visible(timeout=30000)

                # Missing offering is now the next dependency, not a counter yet.
                nav.get_by_role("link", name="Counters", exact=True).click()
                expect(step.get_by_role("heading", name="Offer a service at this branch", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("link", name="Configure branch offering", exact=True).click()
                page.wait_for_url(re.compile(r"/app/services\?tab=offerings$"), timeout=30000)
                expect(page.get_by_role("button", name="Branch offerings", exact=True)).to_have_attribute("aria-pressed", "true")
                expect(step.get_by_role("heading", name="No branch offerings", exact=True)).to_be_visible(timeout=30000)

                # Create the offering through the recommended empty-state action.
                step.get_by_role("button", name="Add branch offering", exact=True).click()
                dialog = page.get_by_role("dialog", name="Add branch offering")
                dialog.get_by_label(re.compile(r"^Branch\b")).select_option(label="Guidance Branch")
                dialog.get_by_label(re.compile(r"^Service\b")).select_option(label="Guidance Service")
                dialog.get_by_label("Token prefix").fill("G")
                dialog.get_by_role("button", name="Create", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                offering_row = page.get_by_role("row").filter(has_text="Guidance Branch").filter(has_text="Guidance Service")
                expect(offering_row.get_by_text("G-001", exact=True)).to_be_visible(timeout=30000)
                expect(offering_row.get_by_role("switch", name="Active mapping")).to_have_attribute("aria-checked", "true")

                # The new offering unlocks counter creation, but not queue readiness.
                nav.get_by_role("link", name="Counters", exact=True).click()
                expect(step.get_by_role("heading", name="Create your first counter", exact=True)).to_be_visible(timeout=30000)
                step.get_by_role("button", name="Create counter", exact=True).click()
                dialog = page.get_by_role("dialog", name="Create counter")
                dialog.get_by_label("Branch").select_option(label="Guidance Branch")
                dialog.get_by_label("Counter number").fill("1")
                dialog.get_by_label("Counter label").fill("Guidance Desk")
                dialog.get_by_role("button", name="Create counter", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                expect(step.get_by_role("heading", name="Connect a counter to a service", exact=True)).to_be_visible(timeout=30000)
                counter_row = page.get_by_role("row").filter(has_text="Guidance Desk")
                expect(counter_row.get_by_role("link", name="Set eligibility", exact=True)).to_be_visible()
                expect(counter_row.get_by_role("switch", name="Open or close Guidance Desk")).to_have_attribute("aria-checked", "false")
                step.get_by_role("link", name="Configure eligibility", exact=True).click()
                page.wait_for_url(re.compile(r"/app/services\?tab=mappings$"), timeout=30000)
                expect(page.get_by_role("button", name="Counter eligibility", exact=True)).to_have_attribute("aria-pressed", "true")
                expect(step.get_by_role("heading", name="No service mappings yet", exact=True)).to_be_visible(timeout=30000)

                # Create the actual counter-to-offering mapping using the UI.
                step.get_by_role("button", name="Link service to counter", exact=True).click()
                dialog = page.get_by_role("dialog", name="Add counter mapping")
                dialog.get_by_label("Counter", exact=False).select_option(label="Guidance Branch · Guidance Desk")
                dialog.get_by_label("Eligible branch offering").select_option(label="Guidance Service (G)")
                dialog.get_by_role("button", name="Create", exact=True).click()
                expect(dialog).to_have_count(0, timeout=30000)
                mapping_row = page.get_by_role("row").filter(has_text="Guidance Desk").filter(has_text="Guidance Service")
                expect(mapping_row.get_by_role("cell", name="Guidance Branch", exact=True)).to_be_visible(timeout=30000)
                expect(mapping_row.get_by_role("switch", name="Active mapping")).to_have_attribute("aria-checked", "true")

                # Mapping completes configuration, but the counter must still be opened.
                nav.get_by_role("link", name="Counters", exact=True).click()
                expect(step.get_by_role("heading", name="Ready to start serving", exact=True)).to_be_visible(timeout=30000)
                expect(step.get_by_role("button", name="Open counter", exact=True)).to_be_visible()
                expect(counter_row.get_by_text("Guidance Service", exact=True)).to_be_visible(timeout=30000)
                expect(counter_row.get_by_role("switch", name="Open or close Guidance Desk")).to_have_attribute("aria-checked", "false")
                expect(counter_row.get_by_role("link", name="Set eligibility", exact=True)).to_have_count(0)
            except BaseException:
                journey.ARTIFACTS.mkdir(parents=True, exist_ok=True)
                if "page" in locals():
                    try:
                        page.screenshot(path=str(journey.ARTIFACTS / "v4-counter-eligibility-failure.png"), full_page=True)
                    except Exception:
                        pass
                raise
            finally:
                browser.close()

        # ORM assertions run only after leaving sync_playwright().
        business = Business.objects.get(slug=slug)
        branch = Branch.objects.get(business=business, slug="guidance-branch")
        service = Service.objects.get(business=business, slug="guidance-service")
        offering = BranchService.objects.get(branch=branch, service=service)
        self.assertEqual(offering.token_prefix, "G")
        self.assertTrue(offering.is_active)
        counter = Counter.objects.get(business=business, branch=branch, number=1)
        self.assertEqual(counter.label, "Guidance Desk")
        self.assertTrue(counter.is_active)
        self.assertFalse(counter.is_open)
        mapping = CounterService.objects.get(counter=counter, branch_service=offering)
        self.assertTrue(mapping.is_active)
