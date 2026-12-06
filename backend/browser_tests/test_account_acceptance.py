
import os
import re
import uuid
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from unittest.mock import patch
from coreauth.views import LoginRateLimit

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings

from accounts.models import (
    BusinessRole,
    Membership,
    MembershipBranch,
)

from accounts.rbac_defaults import default_permissions

from businesses.models import (
    Branch,
    BranchService,
    Business,
    Counter,
    CounterService,
    SaaSPlan,
    Service,
    Subscription,
)

from browser_tests import test_browser_journey as journey


@override_settings(
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends.locmem.LocMemCache"
            ),
            "LOCATION": "queuebee-account-acceptance-v9",
        }
    }
)
class AccountAcceptanceTests(journey.FullBrowserJourneyTests):

    # Reuse the existing browser infrastructure,
    # but do not repeat the inherited test.
    test_registration_setup_join_call_start_complete_through_browser = None

    PROFILE_API = "/api/v1/auth/profile/"
    PASSWORD_API = "/api/v1/auth/change-password/"
    LOGIN_API = "/api/v1/auth/login/"
    ME_API = "/api/v1/auth/me/"


    OWNER_PASSWORD = "X7!mR4#vK9@pT2"
    OWNER_NEW_PASSWORD = "N8@zF3!qL6#hW5"

    TEMP_PASSWORD = "J4#sD9@xB7!kP2"

    MANAGER_PASSWORD = "G6!rY2#nC8@wM4"
    MANAGER_NEW_PASSWORD = "V3@fH7!tZ9#jQ5"

    STAFF_PASSWORD = "K9#uE4@bR6!xA3"
    STAFF_NEW_PASSWORD = "P5!cL8#sF2@vN7"


    TIMEOUT = 30000

    @classmethod
    def setUpClass(cls):
        # Safety guard: never execute against the normal database.
        database_name = str(
            connection.settings_dict["NAME"]
        )

        if (
            connection.vendor != "sqlite"
            or "queuebee_browser_test_" not in database_name
        ):
            raise RuntimeError(
                "Account acceptance requires the isolated "
                "SQLite browser-test database. "
                "Use backend.browser_test_settings."
            )

        super().setUpClass()

    def setUp(self):
        super().setUp()

        self.suffix = uuid.uuid4().hex[:9]

        self.artifacts = (
            journey.ARTIFACTS
            / f"account-acceptance-{self.suffix}"
        )

        self.artifacts.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.media = TemporaryDirectory()

        self.addCleanup(self.media.cleanup)

        media_settings = override_settings(
            MEDIA_ROOT=self.media.name,
        )

        media_settings.enable()

        self.addCleanup(media_settings.disable)

        self.stages = []

        self.create_fixtures()

    def create_fixtures(self):
        User = get_user_model()

        self.owner_email = (
            f"owner-{self.suffix}@queuebee.test"
        )

        self.owner_updated_email = (
            f"owner-updated-{self.suffix}@queuebee.test"
        )

        self.manager_email = (
            f"manager-{self.suffix}@queuebee.test"
        )

        self.manager_updated_email = (
            f"manager-updated-{self.suffix}@queuebee.test"
        )

        self.staff_email = (
            f"staff-{self.suffix}@queuebee.test"
        )

        self.staff_updated_email = (
            f"staff-updated-{self.suffix}@queuebee.test"
        )

        self.owner = User.objects.create_user(
            email=self.owner_email,
            password=self.OWNER_PASSWORD,
            first_name="Original",
            last_name="Owner",
        )

        self.manager = User.objects.create_user(
            email=self.manager_email,
            password=self.TEMP_PASSWORD,
            first_name="Original",
            last_name="Manager",
            must_change_password=True,
        )

        self.staff = User.objects.create_user(
            email=self.staff_email,
            password=self.TEMP_PASSWORD,
            first_name="Original",
            last_name="Staff",
            must_change_password=True,
        )

        self.plan, _ = SaaSPlan.objects.get_or_create(
            code="BUSINESS",
            defaults={
                "name": "Business",
                "max_branches": 3,
                "max_counters": 10,
                "max_members": 15,
            },
        )

        self.business = Business.objects.create(
            name="Account Acceptance Business",
            slug=f"account-acceptance-{self.suffix}",
            owner=self.owner,
        )

        self.subscription = Subscription.objects.create(
            business=self.business,
            plan=self.plan,
        )

        self.north = Branch.objects.create(
            business=self.business,
            name="North Branch",
            slug="north",
        )

        self.south = Branch.objects.create(
            business=self.business,
            name="South Branch",
            slug="south",
        )

        Membership.objects.create(
            user=self.owner,
            business=self.business,
            role="OWNER",
            all_branches=True,
        )

        for user, code, name, branch in (
            (self.manager, "MANAGER", "Manager", self.south),
            (self.staff, "STAFF", "Staff", self.north),
        ):

            role = BusinessRole.objects.create(
                business=self.business,
                code=code,
                name=name,
                is_system=True,
                permissions=default_permissions(code),
            )

            member = Membership.objects.create(
                user=user,
                business=self.business,
                role=code,
                role_config=role,
                branch=branch,
                all_branches=False,
            )

            MembershipBranch.objects.create(
                membership=member,
                branch=branch,
            )

        service = Service.objects.create(
            business=self.business,
            name="Haircut",
            slug="haircut",
        )

        north_service = BranchService.objects.create(
            branch=self.north,
            service=service,
            token_prefix="N",
        )

        south_service = BranchService.objects.create(
            branch=self.south,
            service=service,
            token_prefix="S",
        )

        north_counter = Counter.objects.create(
            business=self.business,
            branch=self.north,
            number=1,
            label="North Desk",
            is_active=True,
            is_open=True,
        )

        south_counter = Counter.objects.create(
            business=self.business,
            branch=self.south,
            number=1,
            label="South Desk",
            is_active=True,
            is_open=True,
        )

        CounterService.objects.create(
            counter=north_counter,
            branch_service=north_service,
        )

        CounterService.objects.create(
            counter=south_counter,
            branch_service=south_service,
        )

        self.business_code = self.business.business_code

        # Save pre-test state outside Playwright's event loop.
        self.memberships_before = list(
            Membership.objects.filter(
                business=self.business
            ).order_by("pk").values(
                "pk",
                "user_id",
                "business_id",
                "role",
                "branch_id",
                "role_config_id",
                "all_branches",
                "is_active",
            )
        )

        self.assignments_before = list(
            MembershipBranch.objects.filter(
                membership__business=self.business
            ).order_by("pk").values(
                "membership_id", "branch_id",
            )
        )

        self.counters_before = list(
            Counter.objects.filter(
                business=self.business
            ).order_by("pk").values(
                "pk",
                "branch_id",
                "is_active",
                "is_open",
            )
        )

        self.subscription_before = (
            Subscription.objects.filter(
                pk=self.subscription.pk
            ).values().get()
        )

    def record_stage(self, stage, description, page=None):
        self.stages.append(stage)

        message = f"{stage}: PASS - {description}"

        print(message, flush=True)

        with open(
            self.artifacts / "stage-results.txt",
            "a",
            encoding="utf-8",
        ) as file:
            file.write(message + "\n")

        if page is not None:
            page.screenshot(
                path=str(
                    self.artifacts / f"{stage}.png"
                ),
                full_page=True,
            )

    def matches_response(self, response, path, method):
        return (
            urlparse(response.url).path.rstrip("/")
            == path.rstrip("/")
            and response.request.method == method
        )

    def check_response(self, response, expected):
        if isinstance(expected, int):
            expected = (expected,)

        self.assertIn(
            response.status,
            expected,
            f"Unexpected HTTP status: "
            f"{response.status} for "
            f"{urlparse(response.url).path}",
        )

    def login(
        self,
        page,
        email,
        password,
        first_login=False,
        expected_status=200,
    ):
        page.goto("/login")

        expect(
            page.get_by_role(
                "heading",
                name="Welcome back",
            )
        ).to_be_visible(timeout=self.TIMEOUT)

        page.get_by_label("Business code").fill(
            self.business_code
        )

        page.get_by_label("Email address").fill(email)

        page.get_by_label(
            re.compile(r"^Password\s*\*?$", re.I)
        ).fill(password)

        with page.expect_response(
            lambda r: self.matches_response(
                r, self.LOGIN_API, "POST"
            ),
            timeout=self.TIMEOUT,
        ) as response_info:

            page.get_by_role(
                "button",
                name=re.compile(r"Sign in", re.I),
            ).click()

        response = response_info.value

        self.check_response(
            response,
            expected_status,
        )

        if expected_status != 200:
            return

        if first_login:
            page.wait_for_url(
                re.compile(r"/change-password(?:\?.*)?$"),
                timeout=self.TIMEOUT,
            )
        else:
            page.wait_for_url(
                re.compile(r"/app(?:\?.*)?$"),
                timeout=self.TIMEOUT,
            )

            self.wait_for_workspace(page)

    def wait_for_workspace(self, page):
        expect(
            page.locator(".account-avatar:visible").first
        ).to_be_visible(timeout=self.TIMEOUT)

    def read_me(self, page):
        response = page.request.get(self.ME_API)

        self.assertEqual(response.status, 200)

        profile = response.json()

        return profile.get("user", profile)

    def first_password_change(self, page, password):
        expect(
            page.get_by_role(
                "heading",
                name="Set your password",
            )
        ).to_be_visible(timeout=self.TIMEOUT)

        page.get_by_label(
            "Temporary password"
        ).fill(self.TEMP_PASSWORD)

        page.get_by_label(
            re.compile(r"^New password\s*\*?$", re.I)
        ).fill(password)

        page.get_by_label(
            "Confirm new password"
        ).fill(password)

        with page.expect_response(
            lambda r: self.matches_response(
                r, self.PASSWORD_API, "POST"
            ),
            timeout=self.TIMEOUT,
        ) as response_info:

            page.get_by_role(
                "button",
                name="Save password",
                exact=True,
            ).click()

        self.check_response(
            response_info.value,
            200,
        )

        page.wait_for_url(
            re.compile(r"/app(?:\?.*)?$"),
            timeout=self.TIMEOUT,
        )

        self.wait_for_workspace(page)

        self.assertFalse(
            self.read_me(page)["must_change_password"]
        )

    def open_account(self, page):
        form = page.locator(".account-details-form")

        if form.is_visible():
            return form

        self.wait_for_workspace(page)

        page.locator(
            ".account-avatar:visible"
        ).first.click()

        page.get_by_text(
            "Account details",
            exact=True,
        ).click()

        expect(form).to_be_visible(
            timeout=self.TIMEOUT
        )

        return form

    def close_account(self, page):
        form = page.locator(".account-details-form")

        form.get_by_role(
            "button",
            name="Cancel",
            exact=True,
        ).click()

        expect(form).to_be_hidden(
            timeout=self.TIMEOUT
        )

    def fill_profile(self, form, name=None, email=None):
        if name is not None:
            form.locator(
                'input[autocomplete="name"]'
            ).fill(name)

        if email is not None:
            form.locator(
                'input[type="email"]'
            ).fill(email)

    def save_profile(
        self,
        page,
        form,
        expected=200,
    ):
        with page.expect_response(
            lambda r: self.matches_response(
                r, self.PROFILE_API, "PATCH"
            ),
            timeout=self.TIMEOUT,
        ) as response_info:

            form.get_by_role(
                "button",
                name="Save changes",
                exact=True,
            ).click()

        response = response_info.value

        self.check_response(response, expected)

        if response.status in (200, 204):
            expect(form).to_be_hidden(
                timeout=self.TIMEOUT
            )
        else:
            expect(form).to_be_visible()

        return response

    def image_payload(self, color, image_format="PNG"):
        output = BytesIO()

        Image.new(
            "RGB",
            (160, 160),
            color,
        ).save(
            output,
            format=image_format,
        )

        extension = {
            "PNG": "png",
            "JPEG": "jpg",
            "WEBP": "webp",
        }[image_format]

        mime_type = {
            "PNG": "image/png",
            "JPEG": "image/jpeg",
            "WEBP": "image/webp",
        }[image_format]

        return {
            "name": f"avatar.{extension}",
            "mimeType": mime_type,
            "buffer": output.getvalue(),
        }

    def upload_photo(
        self,
        page,
        color,
        image_format="PNG",
    ):
        form = self.open_account(page)

        form.locator(
            'input[type="file"]'
        ).set_input_files(
            self.image_payload(
                color,
                image_format,
            )
        )

        self.save_profile(
            page,
            form,
            expected=(200, 204),
        )

        profile = self.read_me(page)

        self.assertTrue(profile["avatar_url"])

        self.verify_avatar_rendered(page)

        return profile["avatar_url"]

    def verify_avatar_rendered(self, page):
        avatar = page.locator(
            ".account-avatar:visible img"
        ).first

        expect(avatar).to_be_visible(
            timeout=self.TIMEOUT
        )

        # Verify actual image bytes were loaded by Chromium.
        page.wait_for_function(
            """
            () => Array.from(
                document.querySelectorAll(
                    '.account-avatar img'
                )
            ).some(img =>
                img.complete &&
                img.naturalWidth > 0 &&
                img.naturalHeight > 0
            )
            """,
            timeout=self.TIMEOUT,
        )

    def avatar_files(self):
        return {
            str(file.relative_to(self.media.name))
            for file in Path(self.media.name).rglob("*")
            if file.is_file()
        }

    def remove_photo(self, page):
        form = self.open_account(page)

        form.get_by_role(
            "button",
            name="Remove photo",
        ).click()

        self.save_profile(
            page,
            form,
            expected=(200, 204),
        )

        self.assertIsNone(
            self.read_me(page)["avatar_url"]
        )

        expect(
            page.locator(".account-avatar img")
        ).to_have_count(0, timeout=self.TIMEOUT)

    def change_password(
        self,
        page,
        current_password,
        new_password,
        expected=200,
    ):
        self.open_account(page)

        section = page.locator(
            ".account-password-section"
        )

        if section.get_attribute("open") is None:
            section.locator("summary").click()

        form = page.locator(
            ".account-password-form"
        )

        expect(form).to_be_visible(
            timeout=self.TIMEOUT
        )

        form.locator(
            'input[autocomplete="current-password"]'
        ).fill(current_password)

        new_inputs = form.locator(
            'input[autocomplete="new-password"]'
        )

        new_inputs.nth(0).fill(new_password)
        new_inputs.nth(1).fill(new_password)

        with page.expect_response(
            lambda r: self.matches_response(
                r, self.PASSWORD_API, "POST"
            ),
            timeout=self.TIMEOUT,
        ) as response_info:

            form.get_by_role(
                "button",
                name="Update password",
                exact=True,
            ).click()

        response = response_info.value

        self.check_response(response, expected)

        if response.status in (200, 204):
            expect(
                page.locator(
                    ".account-password-success"
                )
            ).to_be_visible(
                timeout=self.TIMEOUT
            )

            expect(
                form.locator(
                    'input[autocomplete="current-password"]'
                )
            ).to_have_value("")

        return response

    def csrf_headers(self, page):
        page.request.get("/api/v1/auth/csrf/")

        cookies = page.context.cookies()

        csrf = next(
            (
                cookie["value"]
                for cookie in cookies
                if cookie["name"] == "csrftoken"
            ),
            None,
        )

        self.assertTrue(csrf)

        return {
            "X-CSRFToken": csrf,
            "Origin": self._frontend_url,
        }

    def team_account_journey(
        self,
        page,
        relogin_page,
        email,
        updated_email,
        name,
        initial_password,
        final_password,
        role,
        branch_id,
    ):
        self.login(
            page,
            email,
            self.TEMP_PASSWORD,
            first_login=True,
        )

        self.first_password_change(
            page,
            initial_password,
        )

        before = self.read_me(page)

        form = self.open_account(page)

        self.fill_profile(
            form,
            name=name,
            email=updated_email,
        )

        self.save_profile(
            page,
            form,
            expected=(200, 204),
        )

        after = self.read_me(page)

        self.assertEqual(after["id"], before["id"])
        self.assertEqual(after["name"], name)
        self.assertEqual(after["email"], updated_email)

        def authorization_snapshot(memberships):
            return [
                {
                    key: value
                    for key, value in member.items()
                    if key not in ("email", "user_email")
                }
                for member in memberships
            ]

        self.assertEqual(
            authorization_snapshot(after["memberships"]),
            authorization_snapshot(before["memberships"]),
        )

        for member in after["memberships"]:
            for key in ("email", "user_email"):
                if key in member:
                    self.assertEqual(
                        member[key],
                        updated_email,
                    )

        self.assertTrue(
            any(
                membership["role"] == role
                and membership["branch"] == branch_id
                for membership in after["memberships"]
            )
        )

        # All authenticated roles must support avatars.
        self.upload_photo(page, "green", "JPEG")

        page.reload()

        self.wait_for_workspace(page)
        self.verify_avatar_rendered(page)

        # Prevent current-password reuse for this role.
        self.change_password(
            page,
            initial_password,
            initial_password,
            expected=400,
        )

        self.change_password(
            page,
            initial_password,
            final_password,
            expected=200,
        )

        self.close_account(page)

        # Session must survive both email and password changes.
        page.reload()

        self.wait_for_workspace(page)

        self.assertEqual(
            self.read_me(page)["email"],
            updated_email,
        )

        # Fresh session: verify the updated credentials.
        self.login(
            relogin_page,
            updated_email,
            final_password,
        )

        self.remove_photo(relogin_page)

    @patch.object(LoginRateLimit, "rate", "100/min")
    def test_complete_account_management_journey(self):

        contexts = []
        pages = {}

        headless = (
            os.environ.get("QB_HEADLESS", "0") != "0"
        )

        slow_mo = int(
            os.environ.get("QB_SLOW_MO", "150")
        )

        with sync_playwright() as playwright:

            browser = playwright.chromium.launch(
                headless=headless,
                slow_mo=slow_mo,
            )

            def new_actor(name):
                context = browser.new_context(
                    base_url=self._frontend_url,
                    viewport={
                        "width": 1440,
                        "height": 900,
                    },
                )

                context.tracing.start(
                    screenshots=True,
                    snapshots=True,
                    sources=False,
                )

                contexts.append((name, context))

                page = context.new_page()

                page.set_default_timeout(
                    self.TIMEOUT
                )

                pages[name] = page

                return page

            try:
                owner_page = new_actor("owner")
                manager_page = new_actor("manager")
                staff_page = new_actor("staff")
                anonymous_page = new_actor("anonymous")

                # AM-01: Real owner login and modal.
                self.login(
                    owner_page,
                    self.owner_email,
                    self.OWNER_PASSWORD,
                )

                initial_owner = self.read_me(owner_page)

                form = self.open_account(owner_page)

                expect(
                    form.locator('input[type="email"]')
                ).to_have_value(self.owner_email)

                self.record_stage(
                    "AM-01",
                    "Owner login and account modal",
                    owner_page,
                )

                # AM-02: Update name and verify persistence.
                self.fill_profile(
                    form,
                    name="Updated QueueBee Owner",
                )

                self.save_profile(
                    owner_page,
                    form,
                    expected=(200, 204),
                )

                owner_page.reload()

                self.wait_for_workspace(owner_page)

                form = self.open_account(owner_page)

                expect(
                    form.locator(
                        'input[autocomplete="name"]'
                    )
                ).to_have_value(
                    "Updated QueueBee Owner"
                )

                self.close_account(owner_page)

                self.record_stage(
                    "AM-02",
                    "Name update survives page reload",
                    owner_page,
                )

                # AM-03: Upload image and verify actual render.
                first_url = self.upload_photo(
                    owner_page,
                    "red",
                    "PNG",
                )

                first_files = self.avatar_files()

                self.assertEqual(len(first_files), 1)

                owner_page.reload()

                self.wait_for_workspace(owner_page)
                self.verify_avatar_rendered(owner_page)

                self.record_stage(
                    "AM-03",
                    "Avatar upload and browser rendering",
                    owner_page,
                )

                # AM-04: Replace and clean old avatar.
                second_url = self.upload_photo(
                    owner_page,
                    "blue",
                    "WEBP",
                )

                second_files = self.avatar_files()

                self.assertNotEqual(first_url, second_url)
                self.assertEqual(len(second_files), 1)

                self.assertFalse(
                    first_files.intersection(second_files)
                )

                self.record_stage(
                    "AM-04",
                    "Avatar replacement and storage cleanup",
                    owner_page,
                )

                # AM-05: Remove avatar and restore initials.
                self.remove_photo(owner_page)

                self.assertEqual(
                    self.avatar_files(),
                    set(),
                )

                expect(
                    owner_page.locator(
                        ".account-avatar:visible"
                    ).first
                ).to_have_text("U")

                self.record_stage(
                    "AM-05",
                    "Avatar removal and initials fallback",
                    owner_page,
                )

                # AM-06: Fake image and duplicate email.
                form = self.open_account(owner_page)

                self.fill_profile(
                    form,
                    name="Must Not Be Saved",
                )

                form.locator(
                    'input[type="file"]'
                ).set_input_files({
                    "name": "fake.png",
                    "mimeType": "image/png",
                    "buffer": b"Not an image",
                })

                self.save_profile(
                    owner_page,
                    form,
                    expected=400,
                )

                self.assertEqual(
                    self.read_me(owner_page)["name"],
                    "Updated QueueBee Owner",
                )

                self.close_account(owner_page)

                form = self.open_account(owner_page)

                self.fill_profile(
                    form,
                    name="Must Not Be Saved",
                    email=self.manager_email,
                )

                self.save_profile(
                    owner_page,
                    form,
                    expected=(400, 409),
                )

                expect(form).to_contain_text(
                    re.compile(
                        r"already registered|already exists",
                        re.I,
                    )
                )

                self.assertEqual(
                    self.read_me(owner_page)["email"],
                    self.owner_email,
                )

                self.assertEqual(
                    self.read_me(owner_page)["name"],
                    "Updated QueueBee Owner",
                )

                self.record_stage(
                    "AM-06",
                    "Invalid image and duplicate email rejected",
                    owner_page,
                )

                self.close_account(owner_page)

                # AM-07: Email update and session continuity.
                form = self.open_account(owner_page)

                self.fill_profile(
                    form,
                    email=self.owner_updated_email,
                )

                self.save_profile(
                    owner_page,
                    form,
                    expected=(200, 204),
                )

                owner_page.reload()

                self.wait_for_workspace(owner_page)

                self.assertEqual(
                    self.read_me(owner_page)["email"],
                    self.owner_updated_email,
                )

                owner_relogin = new_actor(
                    "owner-email-relogin"
                )

                self.login(
                    owner_relogin,
                    self.owner_email,
                    self.OWNER_PASSWORD,
                    expected_status=401,
                )

                self.login(
                    owner_relogin,
                    self.owner_updated_email,
                    self.OWNER_PASSWORD,
                )

                self.record_stage(
                    "AM-07",
                    "Email update and new-email login",
                    owner_relogin,
                )

                # AM-08: Wrong current password.
                self.change_password(
                    owner_page,
                    "IncorrectCurrentPassword!2026",
                    self.OWNER_NEW_PASSWORD,
                    expected=400,
                )

                expect(
                    owner_page.locator(
                        ".account-password-form"
                    )
                ).to_contain_text(
                    re.compile(
                        r"current password.*incorrect",
                        re.I,
                    )
                )

                self.record_stage(
                    "AM-08",
                    "Incorrect current password rejected",
                    owner_page,
                )

                # AM-09: Current-password reuse.
                self.change_password(
                    owner_page,
                    self.OWNER_PASSWORD,
                    self.OWNER_PASSWORD,
                    expected=400,
                )

                expect(
                    owner_page.locator(
                        ".account-password-form"
                    )
                ).to_contain_text(
                    re.compile(
                        r"must be different",
                        re.I,
                    )
                )

                self.record_stage(
                    "AM-09",
                    "Current-password reuse rejected",
                    owner_page,
                )

                # AM-10: Weak password.
                # Eight characters passes frontend minLength
                # but should fail configured Django validators.
                self.change_password(
                    owner_page,
                    self.OWNER_PASSWORD,
                    "12345678",
                    expected=400,
                )

                self.record_stage(
                    "AM-10",
                    "Weak password rejected by backend",
                    owner_page,
                )

                # AM-11: Valid password update.
                self.change_password(
                    owner_page,
                    self.OWNER_PASSWORD,
                    self.OWNER_NEW_PASSWORD,
                    expected=200,
                )

                self.close_account(owner_page)

                owner_page.reload()

                self.wait_for_workspace(owner_page)

                self.assertEqual(
                    self.read_me(owner_page)["id"],
                    initial_owner["id"],
                )

                owner_password_relogin = new_actor(
                    "owner-password-relogin"
                )

                self.login(
                    owner_password_relogin,
                    self.owner_updated_email,
                    self.OWNER_PASSWORD,
                    expected_status=401,
                )

                self.login(
                    owner_password_relogin,
                    self.owner_updated_email,
                    self.OWNER_NEW_PASSWORD,
                )

                self.record_stage(
                    "AM-11",
                    "Password updated, session and login verified",
                    owner_password_relogin,
                )


                # AM-12: Manager account journey.
                self.team_account_journey(
                    page=manager_page,
                    relogin_page=new_actor("manager-relogin"),
                    email=self.manager_email,
                    updated_email=self.manager_updated_email,
                    name="Updated QueueBee Manager",
                    initial_password=self.MANAGER_PASSWORD,
                    final_password=self.MANAGER_NEW_PASSWORD,
                    role="MANAGER",
                    branch_id=self.south.pk,
                )

                self.record_stage(
                    "AM-12",
                    "Manager account management verified",
                    manager_page,
                )

                # AM-13: Staff account journey.
                self.team_account_journey(
                    page=staff_page,
                    relogin_page=new_actor("staff-relogin"),
                    email=self.staff_email,
                    updated_email=self.staff_updated_email,
                    name="Updated QueueBee Staff",
                    initial_password=self.STAFF_PASSWORD,
                    final_password=self.STAFF_NEW_PASSWORD,
                    role="STAFF",
                    branch_id=self.north.pk,
                )

                self.record_stage(
                    "AM-13",
                    "Staff account management verified",
                    staff_page,
                )


                # AM-14: Forged fields via authenticated HTTP.
                owner_before = self.read_me(owner_page)
                staff_before = self.read_me(staff_page)

                response = staff_page.request.patch(
                    self.PROFILE_API,
                    multipart={
                        "name": "Unauthorized Update",
                        "user_id": str(owner_before["id"]),
                        "role": "OWNER",
                        "business_id": str(self.business.pk),
                    },
                    headers=self.csrf_headers(staff_page),
                )

                self.assertEqual(response.status, 400)

                self.assertEqual(
                    self.read_me(owner_page),
                    owner_before,
                )

                self.assertEqual(
                    self.read_me(staff_page),
                    staff_before,
                )

                # Old session from before password change
                # must no longer authenticate.
                old_session_response = (
                    owner_relogin.request.get(self.ME_API)
                )

                self.assertIn(
                    old_session_response.status,
                    (401, 403),
                )

                self.record_stage(
                    "AM-14",
                    "Account isolation and old-session revocation",
                    staff_page,
                )

                # AM-15: Anonymous and missing CSRF.
                anonymous_response = (
                    anonymous_page.request.patch(
                        self.PROFILE_API,
                        multipart={
                            "name": "Anonymous Update",
                        },
                    )
                )

                self.assertIn(
                    anonymous_response.status,
                    (401, 403),
                )

                missing_csrf = staff_page.request.patch(
                    self.PROFILE_API,
                    multipart={
                        "name": "Missing CSRF Update",
                    },
                    headers={
                        "Origin": self._frontend_url,
                    },
                )

                self.assertEqual(
                    missing_csrf.status,
                    403,
                )

                self.assertEqual(
                    self.read_me(staff_page),
                    staff_before,
                )

                self.record_stage(
                    "AM-15",
                    "Anonymous and CSRF protection verified",
                )

            except Exception as error:
                print(
                    f"ACCOUNT ACCEPTANCE FAILED: {error}",
                    flush=True,
                )

                with open(
                    self.artifacts / "failure.txt",
                    "w",
                    encoding="utf-8",
                ) as file:
                    file.write(str(error))

                for actor, page in pages.items():
                    try:
                        page.screenshot(
                            path=str(
                                self.artifacts
                                / f"failure-{actor}.png"
                            ),
                            full_page=True,
                        )
                    except Exception:
                        pass

                raise

            finally:
                for actor, context in contexts:
                    try:
                        context.tracing.stop(
                            path=str(
                                self.artifacts
                                / f"trace-{actor}.zip"
                            )
                        )
                    finally:
                        context.close()

                browser.close()

        # IMPORTANT:
        # All Django ORM verification happens after
        # leaving sync_playwright().

        self.verify_database()

        self.record_stage(
            "AM-16",
            "Database, membership and storage verification",
        )

        self.assertEqual(len(self.stages), 16)

        print(
            "\nACCOUNT ACCEPTANCE PASSED: 16/16 stages",
            flush=True,
        )

        print(
            "DATABASE_VERIFICATION: PASS",
            flush=True,
        )

        print(
            f"EVIDENCE_DIRECTORY: {self.artifacts}",
            flush=True,
        )

    def verify_database(self):
        self.owner.refresh_from_db()
        self.manager.refresh_from_db()
        self.staff.refresh_from_db()

        expected_accounts = [
            (
                self.owner,
                "Updated QueueBee Owner",
                self.owner_updated_email,
                self.OWNER_NEW_PASSWORD,
            ),
            (
                self.manager,
                "Updated QueueBee Manager",
                self.manager_updated_email,
                self.MANAGER_NEW_PASSWORD,
            ),
            (
                self.staff,
                "Updated QueueBee Staff",
                self.staff_updated_email,
                self.STAFF_NEW_PASSWORD,
            ),
        ]

        for user, name, email, password in expected_accounts:
            self.assertEqual(
                user.get_full_name(),
                name,
            )

            self.assertEqual(user.email, email)

            self.assertTrue(
                user.check_password(password)
            )

            self.assertFalse(
                user.must_change_password
            )

            self.assertFalse(user.avatar)

            self.assertFalse(
                user.is_superuser
            )

        self.assertFalse(
            self.owner.check_password(
                self.OWNER_PASSWORD
            )
        )

        self.assertFalse(
            self.manager.check_password(
                self.TEMP_PASSWORD
            )
        )

        self.assertFalse(
            self.staff.check_password(
                self.TEMP_PASSWORD
            )
        )

        self.assertEqual(
            list(
                Membership.objects.filter(
                    business=self.business
                ).order_by("pk").values(
                    "pk",
                    "user_id",
                    "business_id",
                    "role",
                    "branch_id",
                    "role_config_id",
                    "all_branches",
                    "is_active",
                )
            ),
            self.memberships_before,
        )

        self.assertEqual(
            list(
                MembershipBranch.objects.filter(
                    membership__business=self.business
                ).order_by("pk").values(
                    "membership_id", "branch_id",
                )
            ),
            self.assignments_before,
        )

        self.assertEqual(
            list(
                Counter.objects.filter(
                    business=self.business
                ).order_by("pk").values(
                    "pk",
                    "branch_id",
                    "is_active",
                    "is_open",
                )
            ),
            self.counters_before,
        )

        self.assertEqual(
            Subscription.objects.filter(
                pk=self.subscription.pk
            ).values().get(),
            self.subscription_before,
        )

        self.assertEqual(
            self.avatar_files(),
            set(),
        )

        self.business.refresh_from_db()

        self.assertEqual(
            self.business.owner_id,
            self.owner.pk,
        )
