"""QueueBee browser E2E (isolated Django test database + real Next.js UI).

Copy to: backend/browser_tests/test_browser_journey.py
Run from backend: python manage.py test browser_tests.test_browser_journey --verbosity 2

Prerequisites:
  cd backend && python -m pip install playwright
  python -m playwright install chromium
  cd ../frontend && npm install

The Django test runner creates and discards its test database. A separate Next.js
server is automatically launched on an available localhost port and proxied to
Django's temporary LiveServerTestCase HTTP server. DO NOT run on production.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from django.core.cache import cache
from django.test import LiveServerTestCase, override_settings

from businesses.models import Branch, BranchService, Business, Counter, CounterService, SaaSPlan
from queues.models import QueueDay, Ticket, TicketEvent

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError as exc:
    raise ImportError(
        "Playwright is missing. Run: python -m pip install playwright "
        "and python -m playwright install chromium"
    ) from exc


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
ARTIFACTS = ROOT / "backend" / "browser_test_artifacts"


def _free_local_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FullBrowserJourneyTests(LiveServerTestCase):
    host = "127.0.0.1"

    @classmethod
    def setUpClass(cls):
        if not (FRONTEND / "package.json").exists():
            raise RuntimeError(f"Frontend directory not found: {FRONTEND}")
        if not (FRONTEND / "node_modules" / "next").exists():
            raise RuntimeError("Missing Next.js dependencies. Run 'npm install' in frontend/.")
        npm = shutil.which("npm.cmd" if sys.platform == "win32" else "npm")
        if not npm:
            raise RuntimeError("Node.js/npm not found on PATH.")

        cls._frontend_port = _free_local_port()
        cls._frontend_url = f"http://127.0.0.1:{cls._frontend_port}"
        cls._settings_context = override_settings(
            # Cache remains test-only, so rate-limit keys and sessions are isolated.
            CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "qb-browser-e2e"}},
            CSRF_TRUSTED_ORIGINS=[cls._frontend_url, f"http://localhost:{cls._frontend_port}"],
            ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
            SESSION_COOKIE_SECURE=False,
            CSRF_COOKIE_SECURE=False,
        )
        cls._settings_context.enable()
        cls._next_process = None
        cls._next_output = None
        try:
            super().setUpClass()
            env = os.environ.copy()
            env.update({
                "DJANGO_API_ORIGIN": cls.live_server_url,
                "NEXT_PUBLIC_DEMO_MODE": "false",
                "NEXT_TELEMETRY_DISABLED": "1",
            })
            ARTIFACTS.mkdir(parents=True, exist_ok=True)
            cls._next_output = open(ARTIFACTS / "next-e2e.log", "w", encoding="utf-8")
            args = [npm, "run", "dev", "--", "--port", str(cls._frontend_port)]
            popen_kwargs = {"cwd": str(FRONTEND), "env": env,
                            "stdout": cls._next_output, "stderr": subprocess.STDOUT}
            if sys.platform == "win32":
                popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                popen_kwargs["start_new_session"] = True
            cls._next_process = subprocess.Popen(args, **popen_kwargs)

            # Probe a real Next.js page; starting process alone is insufficient.
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                if cls._next_process.poll() is not None:
                    raise RuntimeError("Next.js exited during startup. Check backend/browser_test_artifacts/next-e2e.log")
                try:
                    with urlopen(cls._frontend_url + "/register", timeout=3) as response:
                        if response.status == 200:
                            return
                except (OSError, URLError):
                    pass
                time.sleep(1)
            raise RuntimeError("Next.js browser-test server did not become ready; check browser_test_artifacts/next-e2e.log")
        except BaseException:
            cls._stop_next()
            try:
                super().tearDownClass()
            except Exception:
                pass
            cls._settings_context.disable()
            raise

    @classmethod
    def _stop_next(cls):
        proc = getattr(cls, "_next_process", None)
        if proc and proc.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=12, check=False)
                else:
                    import os as _os
                    import signal
                    _os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(timeout=5)
        output = getattr(cls, "_next_output", None)
        if output:
            output.close()

    @classmethod
    def tearDownClass(cls):
        try:
            cls._stop_next()
        finally:
            try:
                super().tearDownClass()
            finally:
                cls._settings_context.disable()

    def setUp(self):
        cache.clear()
        SaaSPlan.objects.create(
            code="STARTER", name="Starter",
            max_branches=1, max_counters=2, max_members=3,
        )

    def test_registration_setup_join_call_start_complete_through_browser(self):
        unique = uuid.uuid4().hex[:9]
        slug = f"e2e-studio-{unique}"
        branch_slug = "main-branch"
        email = f"owner-{unique}@queuebee.test"
        password = "QueueBeeBrowserTest!2026"
        owner_page = customer_page = None
        api_errors = []
        session_checkpoints = []
        cookie_timeline = []
        aliases = {}

        def cookie_alias(value):
            if not value:
                return "none"
            if value not in aliases:
                aliases[value] = f"SID-{len(aliases) + 1}"
            return aliases[value]

        def watch_response(who, response):
            if "/api/v1/" not in response.url:
                return

            # No raw session IDs or Cookie/Set-Cookie values are written to disk.
            try:
                request_headers = response.request.all_headers()
                cookie_header = request_headers.get("cookie", "")
                match = re.search(r"(?:^|;\s*)sessionid=([^;]+)", cookie_header)
                sent_alias = cookie_alias(match.group(1)) if match else "none"
            except Exception:
                sent_alias = "unknown"

            set_action = "-"
            try:
                set_cookie_header = response.all_headers().get("set-cookie", "")
                if re.search(r"(?:^|[,\s])sessionid=", set_cookie_header, re.I):
                    if re.search(r"max-age\s*=\s*0(?:[;,]|$)", set_cookie_header, re.I):
                        set_action = "DELETE sessionid"
                    else:
                        set_action = "SET sessionid"
            except Exception:
                set_action = "unknown"

            short_url = response.url.split("/api/v1/", 1)[-1]
            record = (
                f"{who} {response.request.method} /api/v1/{short_url} "
                f"-> {response.status} | sent={sent_alias} | response={set_action}"
            )
            if response.status >= 400:
                try:
                    body = response.json()
                    if isinstance(body, dict):
                        record += (
                            f" | code={body.get('code')}"
                            f" | detail={str(body.get('detail'))[:160]}"
                        )
                except Exception:
                    pass
                api_errors.append(record)

            # Log authentication transitions, denied requests, and session
            # cookies set/deleted by any API response (including 200 replies).
            if (
                response.status >= 400
                or set_action != "-"
                or short_url.startswith("auth/")
            ):
                cookie_timeline.append(record)

        def check_owner_session(stage, context, page):
            # This uses an actual browser fetch (through the Next.js rewrite).
            # The backend must return 200 while the owner is signed in.
            cookies = context.cookies(self._frontend_url)
            cookie_present = any(c["name"] == "sessionid" for c in cookies)
            result = page.evaluate("""async () => {
                try {
                    const response = await fetch('/api/v1/auth/me/', {
                        credentials: 'include', cache: 'no-store'
                    });
                    let body = {};
                    try { body = await response.json(); } catch (_) {}
                    return {status: response.status, code: body?.code || null,
                            detail: typeof body?.detail === 'string' ? body.detail : null};
                } catch (error) {
                    return {status: 'FETCH_ERROR', code: null,
                            detail: String(error)};
                }
            }""")
            session_checkpoints.append(
                f"{stage}: /auth/me/={result['status']} "
                f"session_cookie_present={cookie_present} "
                f"code={result.get('code')} detail={result.get('detail')}"
            )
            if result["status"] != 200:
                raise AssertionError(
                    f"Owner authentication lost at: {stage}. "
                    "See browser_test_artifacts/session-diagnostics.txt"
                )

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                owner_context = browser.new_context(base_url=self._frontend_url)
                customer_context = browser.new_context(base_url=self._frontend_url)
                owner_page = owner_context.new_page()
                customer_page = customer_context.new_page()
                owner_page.on("response", lambda response: watch_response("OWNER", response))
                customer_page.on("response", lambda response: watch_response("CUSTOMER", response))

                # 1. Real browser registration (not APIClient/ORM account creation).
                owner_page.goto("/register")
                expect(owner_page.get_by_role("heading", name="Create your account")).to_be_visible()
                owner_page.get_by_label("Business name").fill("QueueBee E2E Studio")
                owner_page.get_by_label("Business URL").fill(slug)
                owner_page.get_by_label("Work email").fill(email)
                owner_page.get_by_label(re.compile(r"^Password\s*\*?$", re.I)).fill(password)
                owner_page.get_by_label("Confirm password").fill(password)
                owner_page.get_by_role("radio", name=re.compile(r"Starter", re.I)).click()
                owner_page.get_by_role("button", name=re.compile(r"Create account & business")).click()
                expect(owner_page.get_by_text("Your unique business code")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name=re.compile(r"Continue to setup")).click()

                # 2. Walk through the seven-step setup wizard using actual fields.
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
                check_owner_session("after setup", owner_context, owner_page)

                # 3. Anonymous customer visits public branch QR page and joins.
                customer_page.goto(f"/q/{slug}/{branch_slug}")
                expect(customer_page.get_by_text("Haircut", exact=True).first).to_be_visible(timeout=30000)
                customer_page.get_by_role("button", name=re.compile("Join this queue")).click()
                customer_page.wait_for_url(re.compile(r"/t/[0-9a-f-]{36}"), timeout=30000)
                expect(customer_page.get_by_role("heading", name="You're in the queue!")).to_be_visible()
                expect(customer_page.locator(".ticket-hero h1")).to_have_text("H-001")
                check_owner_session("after customer join", owner_context, owner_page)

                # 4. Owner handles this ticket in the real live-queue UI.
                owner_page.goto("/app/queue")
                expect(owner_page.get_by_role("heading", name="Live queue dashboard")).to_be_visible(timeout=30000)
                check_owner_session("on live queue page", owner_context, owner_page)
                expect(owner_page.get_by_role("button", name="Call next")).to_be_enabled(timeout=30000)
                owner_page.get_by_role("button", name="Call next").click()
                expect(owner_page.get_by_role("button", name="Start service")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Start service").click()
                expect(owner_page.get_by_role("button", name="Complete service")).to_be_visible(timeout=30000)
                owner_page.get_by_role("button", name="Complete service").click()

                # 5. Customer refreshes the ticket tracker, confirms final status.
                customer_page.reload()
                expect(customer_page.get_by_role("heading", name="All done. Thank you!")).to_be_visible(timeout=30000)

            except BaseException as exc:
                # Screenshots help diagnose UI mismatches without manual clicks.
                ARTIFACTS.mkdir(parents=True, exist_ok=True)
                for label, page in (("owner", owner_page), ("customer", customer_page)):
                    if page:
                        try:
                            page.screenshot(path=str(ARTIFACTS / f"{label}-failure.png"), full_page=True)
                        except Exception:
                            pass
                diagnostic_file = ARTIFACTS / "session-diagnostics.txt"
                diagnostic_file.write_text(
                    "OWNER SESSION CHECKPOINTS\n" +
                    ("\n".join(session_checkpoints) or "(none)") +
                    "\n\nSESSION COOKIE TIMELINE\n" +
                    ("\n".join(cookie_timeline[-80:]) or "(none)") +
                    "\n\nRECENT API ERRORS\n" +
                    ("\n".join(api_errors[-20:]) or "(none)"),
                    encoding="utf-8",
                )
                extra = "\nRecent API errors: " + " | ".join(api_errors[-12:]) if api_errors else ""
                checkpoints = "\nOwner session checks:\n" + "\n".join(session_checkpoints)
                raise AssertionError(
                    f"Browser journey failed: {exc}{checkpoints}{extra}"
                    f"\nSession diagnostics: {diagnostic_file}\nScreenshots: {ARTIFACTS}"
                ) from exc
            finally:
                browser.close()

        # 6. Verify persisted data AFTER exiting sync_playwright().
        # Playwright runs an asyncio loop while its sync context is active;
        # Django ORM must not be used from that loop.
        business = Business.objects.get(slug=slug)
        branch = Branch.objects.get(business=business, slug=branch_slug)
        offering = BranchService.objects.get(branch=branch)
        counter = Counter.objects.get(branch=branch, number=1)
        self.assertTrue(CounterService.objects.filter(counter=counter, branch_service=offering).exists())
        ticket = Ticket.objects.get(business=business, branch=branch)
        self.assertEqual(ticket.display_token, "H-001")
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertEqual(list(TicketEvent.objects.filter(ticket=ticket).order_by("id").values_list("to_status", flat=True)),
                         ["WAITING", "CALLED", "SERVING", "COMPLETED"])
        self.assertTrue(QueueDay.objects.filter(branch_service=offering, last_number=1).exists())

