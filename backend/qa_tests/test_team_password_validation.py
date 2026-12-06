"""Regression tests for invalid temporary passwords during team provisioning."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts.models import Membership
from .test_api import PASSWORD, TEST_CACHE, SeededWorkspace


@override_settings(CACHES=TEST_CACHE)
class TeamPasswordValidationTests(SeededWorkspace, TestCase):
    def assert_invalid_then_retry(self, role, weak_password):
        email = f'password-{role.lower()}@queuebee.test'
        payload = {
            'email': email,
            'temporary_password': weak_password,
            'role': role,
            'branch': self.branch.pk,
        }
        User = get_user_model()
        before = Membership.objects.filter(business=self.business).count()
        response = self.expect(self.api('POST', 'memberships/', payload), 400)
        body = self.json_data(response)
        self.assertEqual(body['code'], 'INVALID')
        self.assertIsInstance(body['detail'], str)
        self.assertTrue(body['detail'].strip())
        self.assertFalse(User.objects.filter(email=email).exists())
        self.assertEqual(Membership.objects.filter(business=self.business).count(), before)

        payload['temporary_password'] = PASSWORD
        self.expect(self.api('POST', 'memberships/', payload), 201)
        member = Membership.objects.get(business=self.business, user__email=email)
        self.assertEqual(member.role, role)
        self.assertEqual(member.branch_id, self.branch.pk)
        self.assertTrue(member.user.must_change_password)
        self.assertTrue(member.user.check_password(PASSWORD))

    def test_weak_staff_password_returns_json_400_and_can_retry(self):
        self.assert_invalid_then_retry('STAFF', '12345678')

    def test_weak_manager_password_returns_json_400_and_can_retry(self):
        self.assert_invalid_then_retry('MANAGER', 'password')
