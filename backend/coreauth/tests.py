from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from accounts.models import Membership
from businesses.models import Business, SaaSPlan, Subscription


class AuthFlowTests(TestCase):
    def setUp(self):
        SaaSPlan.objects.create(code="STARTER", name="Starter", max_branches=1,
                                max_counters=2, max_members=3)
        self.client = APIClient()

    def test_owner_signup_is_atomic_and_receives_business_code(self):
        resp = self.client.post("/api/v1/auth/register-business/", {
            "email": "owner@example.com", "password": "VeryStrongPass!2026",
            "business_name": "Glow Salon", "business_slug": "glow-salon",
            "plan_code": "STARTER"}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        b = Business.objects.get(slug="glow-salon")
        self.assertRegex(b.business_code, r"^QB-[0-9A-F]{8}$")
        self.assertTrue(Membership.objects.filter(user=b.owner, business=b, role="OWNER").exists())
        self.assertEqual(b.subscription.plan.code, "STARTER")

    def test_public_staff_signup_is_unavailable(self):
        response = self.client.post("/api/v1/auth/register/", {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_login_requires_correct_business_code(self):
        user = get_user_model().objects.create_user(email="owner@example.com", password="StrongPassword!2026")
        b = Business.objects.create(name="Glow Salon", slug="glow-salon", owner=user)
        Membership.objects.create(user=user, business=b, role="OWNER")
        invalid = self.client.post("/api/v1/auth/login/", {
            "email": user.email, "business_code": "QB-FFFFFFFF", "password": "StrongPassword!2026"}, format="json")
        self.assertEqual(invalid.status_code, 401)
        good = self.client.post("/api/v1/auth/login/", {
            "email": user.email, "business_code": b.business_code, "password": "StrongPassword!2026"}, format="json")
        self.assertEqual(good.status_code, 200)
