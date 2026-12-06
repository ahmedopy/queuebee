
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from rest_framework.test import APIClient

from accounts.models import Membership
from businesses.models import Business


class ProfileApiTests(TestCase):
    PROFILE_URL = "/api/v1/auth/profile/"
    ME_URL = "/api/v1/auth/me/"
    AVATAR_URL = "/api/v1/auth/avatar/"
    PASSWORD_URL = "/api/v1/auth/change-password/"
    LOGIN_URL = "/api/v1/auth/login/"

    PASSWORD = "StrongOwnerPassword!2026"
    NEW_PASSWORD = "BetterOwnerSecret!2027"

    def setUp(self):
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)

        media_settings = override_settings(
            MEDIA_ROOT=self.media_dir.name
        )

        media_settings.enable()
        self.addCleanup(media_settings.disable)

        User = get_user_model()

        self.user = User.objects.create_user(
            email="owner@example.com",
            password=self.PASSWORD,
            first_name="Original",
            last_name="Owner",
        )

        self.other_user = User.objects.create_user(
            email="other@example.com",
            password=self.PASSWORD,
            first_name="Other",
        )

        self.business = Business.objects.create(
            name="Profile Test Business",
            slug="profile-test-business",
            owner=self.user,
        )

        self.membership = Membership.objects.create(
            user=self.user,
            business=self.business,
            role="OWNER",
        )

        self.client = APIClient()
        self.client.force_login(self.user)

        session = self.client.session
        session["business_id"] = self.business.pk
        session.save()

    def make_image(self, color="red", image_format="PNG"):
        output = BytesIO()

        Image.new(
            "RGB",
            (100, 100),
            color,
        ).save(
            output,
            format=image_format,
        )

        mime_type = {
            "PNG": "image/png",
            "JPEG": "image/jpeg",
            "WEBP": "image/webp",
        }[image_format]

        return SimpleUploadedFile(
            f"profile.{image_format.lower()}",
            output.getvalue(),
            content_type=mime_type,
        )

    def patch_profile(self, data, client=None):
        client = client or self.client

        return client.patch(
            self.PROFILE_URL,
            data,
            format="multipart",
        )

    def test_name_update_and_me_response(self):
        response = self.patch_profile({
            "name": "Updated QueueBee Owner",
            "email": self.user.email,
        })

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.first_name, "Updated"
        )

        self.assertEqual(
            self.user.last_name, "QueueBee Owner"
        )

        me = self.client.get(self.ME_URL)

        self.assertEqual(me.status_code, 200)

        self.assertEqual(
            me.data["name"], "Updated QueueBee Owner"
        )

        self.assertEqual(
            me.data["business_id"], self.business.pk
        )

        self.assertIsNone(me.data["avatar_url"])

        self.membership.refresh_from_db()

        self.assertEqual(
            self.membership.role, "OWNER"
        )

    def test_empty_name_is_allowed(self):
        response = self.patch_profile({
            "name": "",
            "email": self.user.email,
        })

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(self.user.get_full_name(), "")

    def test_email_update_and_session_continuity(self):
        response = self.patch_profile({
            "name": "Updated Owner",
            "email": "UPDATED@EXAMPLE.COM",
        })

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.email, "updated@example.com"
        )

        me = self.client.get(self.ME_URL)

        self.assertEqual(me.status_code, 200)

        self.assertEqual(
            me.data["email"], "updated@example.com"
        )

        new_client = APIClient()

        response = new_client.post(
            self.LOGIN_URL,
            {
                "email": "updated@example.com",
                "password": self.PASSWORD,
                "business_code": self.business.business_code,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

    def test_duplicate_email_does_not_partially_update(self):
        response = self.patch_profile({
            "name": "Should Not Be Saved",
            "email": "OTHER@EXAMPLE.COM",
            "avatar": self.make_image(),
        })

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            response.data["code"], "EMAIL_EXISTS"
        )

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.first_name, "Original"
        )

        self.assertEqual(
            self.user.email, "owner@example.com"
        )

        self.assertFalse(self.user.avatar)

    def test_invalid_email_is_rejected(self):
        response = self.patch_profile({
            "name": "Invalid Update",
            "email": "invalid-email",
        })

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.first_name, "Original"
        )

    def test_long_name_is_rejected(self):
        response = self.patch_profile({
            "name": "A" * 81,
        })

        self.assertEqual(response.status_code, 400)

    def test_avatar_upload_and_delivery(self):
        for image_format in ("PNG", "JPEG", "WEBP"):
            with self.subTest(image_format=image_format):
                response = self.patch_profile({
                    "name": "Profile Owner",
                    "email": self.user.email,
                    "avatar": self.make_image(
                        image_format=image_format
                    ),
                })

                self.assertEqual(
                    response.status_code, 200, response.data
                )

                self.user.refresh_from_db()

                self.assertTrue(self.user.avatar)

                me = self.client.get(self.ME_URL)

                avatar_url = me.data["avatar_url"]

                self.assertTrue(avatar_url)

                image_response = self.client.get(avatar_url)

                self.assertEqual(
                    image_response.status_code, 200
                )

                self.assertEqual(
                    image_response["Content-Type"],
                    "image/webp",
                )

                content = b"".join(
                    image_response.streaming_content
                )

                image_response.close()

                with Image.open(BytesIO(content)) as image:
                    self.assertEqual(image.format, "WEBP")

    def test_avatar_replacement_cleans_old_file(self):
        response = self.patch_profile({
            "avatar": self.make_image("red"),
        })

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        old_name = self.user.avatar.name
        storage = self.user.avatar.storage

        self.assertTrue(storage.exists(old_name))

        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_profile({
                "avatar": self.make_image("blue"),
            })

            self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertNotEqual(
            self.user.avatar.name, old_name
        )

        self.assertFalse(storage.exists(old_name))

        self.assertTrue(
            storage.exists(self.user.avatar.name)
        )

    def test_avatar_removal(self):
        response = self.patch_profile({
            "avatar": self.make_image(),
        })

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        old_name = self.user.avatar.name
        storage = self.user.avatar.storage

        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_profile({
                "remove_avatar": "true",
            })

            self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertFalse(self.user.avatar)

        self.assertFalse(storage.exists(old_name))

        me = self.client.get(self.ME_URL)

        self.assertIsNone(me.data["avatar_url"])

        self.assertEqual(
            self.client.get(self.AVATAR_URL).status_code,
            404,
        )

    def test_fake_image_is_rejected(self):
        fake_image = SimpleUploadedFile(
            "fake.png",
            b"This is not a valid image.",
            content_type="image/png",
        )

        response = self.patch_profile({
            "name": "Should Not Be Saved",
            "avatar": fake_image,
        })

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()

        self.assertFalse(self.user.avatar)

        self.assertEqual(
            self.user.first_name, "Original"
        )

    def test_oversized_avatar_is_rejected(self):
        oversized = SimpleUploadedFile(
            "large.png",
            b"x" * ((2 * 1024 * 1024) + 1),
            content_type="image/png",
        )

        response = self.patch_profile({
            "avatar": oversized,
        })

        self.assertEqual(response.status_code, 400)

    def test_upload_and_remove_conflict(self):
        response = self.patch_profile({
            "avatar": self.make_image(),
            "remove_avatar": "true",
        })

        self.assertEqual(response.status_code, 400)

    def test_sensitive_fields_are_rejected(self):
        for field, value in [
            ("user_id", self.other_user.pk),
            ("business_id", self.business.pk),
            ("role", "OWNER"),
            ("is_superuser", "true"),
            ("must_change_password", "false"),
            ("password", "InjectedPassword!2026"),
            ("avatar_data_url", "data:image/png;base64,abc"),
        ]:
            with self.subTest(field=field):
                response = self.patch_profile({
                    "name": "Unauthorized Update",
                    field: value,
                })

                self.assertEqual(
                    response.status_code, 400
                )

        self.other_user.refresh_from_db()
        self.user.refresh_from_db()

        self.assertEqual(
            self.other_user.first_name, "Other"
        )

        self.assertEqual(
            self.user.first_name, "Original"
        )

        self.assertFalse(self.user.is_superuser)

        self.assertTrue(
            self.user.check_password(self.PASSWORD)
        )

    def test_unauthenticated_access_is_rejected(self):
        anonymous = APIClient()

        response = self.patch_profile(
            {"name": "Unauthorized"},
            client=anonymous,
        )

        self.assertIn(
            response.status_code, (401, 403)
        )

        response = anonymous.get(self.AVATAR_URL)

        self.assertIn(
            response.status_code, (401, 403)
        )

    def test_csrf_protection(self):
        csrf_client = APIClient(
            enforce_csrf_checks=True
        )

        csrf_client.force_login(self.user)

        response = self.patch_profile(
            {"name": "Missing CSRF"},
            client=csrf_client,
        )

        self.assertEqual(response.status_code, 403)

        csrf_client.get("/api/v1/auth/csrf/")

        token = csrf_client.cookies["csrftoken"].value

        response = csrf_client.patch(
            self.PROFILE_URL,
            {"name": "Valid CSRF"},
            format="multipart",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

    def test_password_change_with_existing_session(self):
        response = self.client.post(
            self.PASSWORD_URL,
            {
                "current_password": self.PASSWORD,
                "new_password": self.NEW_PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(self.NEW_PASSWORD)
        )

        self.assertFalse(
            self.user.check_password(self.PASSWORD)
        )

        me = self.client.get(self.ME_URL)

        self.assertEqual(me.status_code, 200)

    def test_wrong_current_password_is_rejected(self):
        response = self.client.post(
            self.PASSWORD_URL,
            {
                "current_password": "IncorrectPassword",
                "new_password": self.NEW_PASSWORD,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(self.PASSWORD)
        )

    def test_first_login_password_change_remains_supported(self):
        self.user.must_change_password = True

        self.user.save(
            update_fields=["must_change_password"]
        )

        response = self.client.post(
            self.PASSWORD_URL,
            {
                "current_password": self.PASSWORD,
                "new_password": self.NEW_PASSWORD,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertFalse(
            self.user.must_change_password
        )

        self.assertTrue(
            self.user.check_password(self.NEW_PASSWORD)
        )

        self.assertEqual(
            self.client.get(self.ME_URL).status_code,
            200,
        )


    def test_current_password_reuse_is_rejected(self):
        original_hash = self.user.password

        response = self.client.post(
            self.PASSWORD_URL,
            {
                "current_password": self.PASSWORD,
                "new_password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.password, original_hash
        )

        self.assertTrue(
            self.user.check_password(self.PASSWORD)
        )

        self.assertEqual(
            self.client.get(self.ME_URL).status_code,
            200,
        )

    def test_first_login_password_reuse_is_rejected(self):
        self.user.must_change_password = True

        self.user.save(
            update_fields=["must_change_password"]
        )

        original_hash = self.user.password

        response = self.client.post(
            self.PASSWORD_URL,
            {
                "current_password": self.PASSWORD,
                "new_password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()

        self.assertTrue(self.user.must_change_password)

        self.assertEqual(
            self.user.password, original_hash
        )

        self.assertTrue(
            self.user.check_password(self.PASSWORD)
        )
