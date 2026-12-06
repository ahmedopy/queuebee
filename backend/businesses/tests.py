from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from accounts.models import Membership
from .models import Business, SaaSPlan, Subscription, Counter


class PlanTests(TestCase):
    def test_subscriptions_are_per_business(self):
        user = get_user_model().objects.create_user(email="owner@example.com", password="StrongPassword!2026")
        starter = SaaSPlan.objects.create(code="STARTER", name="Starter", max_branches=1, max_counters=2, max_members=3)
        enterprise = SaaSPlan.objects.create(code="ENTERPRISE", name="Enterprise", max_branches=10, max_counters=50, max_members=100)
        a = Business.objects.create(name="A", slug="a", owner=user)
        b = Business.objects.create(name="B", slug="b", owner=user)
        Subscription.objects.create(business=a, plan=starter)
        Subscription.objects.create(business=b, plan=enterprise)
        self.assertNotEqual(a.subscription.plan.code, b.subscription.plan.code)
