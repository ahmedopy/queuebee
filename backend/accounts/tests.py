from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from businesses.models import Business, SaaSPlan, Subscription
from .models import Membership


class TeamTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(email="owner@example.com", password="OwnerPassword!2026")
        self.business = Business.objects.create(name="Glow Salon", slug="glow-salon", owner=self.owner)
        Membership.objects.create(user=self.owner, business=self.business, role="OWNER")
        plan = SaaSPlan.objects.create(code="STARTER", name="Starter", max_branches=1, max_counters=2, max_members=3)
        Subscription.objects.create(business=self.business, plan=plan)
        self.client = APIClient()
        self.client.force_login(self.owner)
        session = self.client.session
        session["business_id"] = self.business.id
        session.save()

    def test_owner_provisions_staff_with_mandatory_password_change(self):
        res = self.client.post(f"/api/v1/memberships/?business={self.business.id}", {
            "email": "staff@example.com", "temporary_password": "TemporaryPass!2026", "role": "STAFF", "branch": None}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        user = get_user_model().objects.get(email="staff@example.com")
        self.assertTrue(user.must_change_password)
        self.assertNotIn("temporary_password", res.data)
        self.assertTrue(user.check_password("TemporaryPass!2026"))

    def test_cannot_create_owner_via_team_api(self):
        res = self.client.post(f"/api/v1/memberships/?business={self.business.id}", {
            "email": "hijack@example.com", "temporary_password": "TemporaryPass!2026", "role": "OWNER"}, format="json")
        self.assertEqual(res.status_code, 400)
