"""Role/session and negative API tests using real persisted sessions and CSRF."""
import uuid
from django.test import TestCase, override_settings
from accounts.models import (
    BusinessRole,
    Membership,
)

from accounts.rbac_defaults import default_permissions
from queues.models import Ticket
from qa_tests.test_api import SeededWorkspace, TEST_CACHE, PASSWORD
from django.core.cache import cache

@override_settings(CACHES=TEST_CACHE)
class AccessSecurityTests(SeededWorkspace, TestCase):
    def test_R01_R06_revoke_existing_session_then_restore(self):
        member=Membership.objects.get(user=self.staff,business=self.business)
        staff=self.fresh_client(user=self.staff,business=self.business)
        self.expect(self.api('GET','tickets/',client=staff),200)
        self.expect(self.api('PATCH',f'memberships/{member.pk}/',{'is_active':False}),200)
        self.expect(self.api('GET','tickets/',client=staff),403)
        self.expect(self.api('POST',f'counters/{self.counter.pk}/open/',client=staff),403)
        self.expect(self.api('PATCH',f'memberships/{member.pk}/',{'is_active':True}),200)
        self.expect(self.api('GET','tickets/',client=staff),200)

    def test_R02_R06_reassignment_via_api_updates_existing_session(self):
        member=Membership.objects.get(user=self.staff,business=self.business)
        staff=self.fresh_client(user=self.staff,business=self.business)
        old=self.new_ticket(); new=self.new_ticket(branch=self.branch_other,offering=self.offering_other)
        self.expect(self.api('PATCH',f'memberships/{member.pk}/',{'branch':self.branch_other.pk}),200)
        member.refresh_from_db(); self.assertEqual(member.branch_id,self.branch_other.pk,'Branch reassignment must persist')
        self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/',client=staff),403)
        self.expect(self.api('POST',f'counters/{self.counter_other.pk}/call-next/',client=staff),200)
        old.refresh_from_db(); new.refresh_from_db(); self.assertEqual((old.status,new.status),('WAITING','CALLED'))


    def test_R03_demoted_manager_cannot_submit_stale_service_form(self):

        member = Membership.objects.get(
            user=self.manager,
            business=self.business,
        )

        member_path = f"memberships/{member.pk}/"

        service_path = f"services/{self.service.pk}/"

        staff_role = BusinessRole.objects.get(
            business=self.business,
            code="STAFF",
        )

        # 1. Explicitly grant business-wide scope.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": True,
                    "branch_ids": [],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertTrue(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        self.assertFalse(
            member.allowed_branches.exists()
        )

        manager = self.fresh_client(
            user=self.manager,
            business=self.business,
        )

        # 2. Manager initially has service edit access.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Before demotion"},
                client=manager,
            ),
            200,
        )

        self.service.refresh_from_db()

        self.assertEqual(
            self.service.name,
            "Before demotion",
        )

        # 3. Demote Manager without creating a new session.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {"role": "STAFF"},
            ),
            200,
        )

        member.refresh_from_db()

        self.assertEqual(
            member.role,
            Membership.Role.STAFF,
        )

        self.assertEqual(
            member.role_config_id,
            staff_role.pk,
        )

        # Role change preserves the existing scope.

        self.assertTrue(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        # 4. Existing Manager session immediately loses
        # service editing privileges.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Unauthorized"},
                client=manager,
            ),
            403,
        )

        # Default STAFF has no services.view permission.

        self.expect(
            self.api(
                "GET",
                service_path,
                client=manager,
            ),
            403,
        )

        # 5. Remove all branch assignments.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": False,
                    "branch_ids": [],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertFalse(
            member.all_branches
        )

        self.assertIsNone(
            member.branch_id
        )

        self.assertFalse(
            member.allowed_branches.exists()
        )

        # 6. Delegate read-only services permission.

        permissions = default_permissions("STAFF")

        permissions["services"]["view"] = True

        permissions["services"]["edit"] = False

        permissions["services"]["delete"] = False

        self.expect(
            self.api(
                "PATCH",
                f"roles/{staff_role.pk}/",
                {"permissions": permissions},
            ),
            200,
        )

        # Page permission must not bypass empty scope.

        rows = self.rows(
            self.expect(
                self.api(
                    "GET",
                    "services/",
                    client=manager,
                ),
                200,
            )
        )

        self.assertEqual(
            rows,
            [],
        )

        # 7. Assign the demoted member to North.

        self.expect(
            self.api(
                "PATCH",
                member_path,
                {
                    "all_branches": False,
                    "branch_ids": [
                        self.branch.pk
                    ],
                },
            ),
            200,
        )

        member.refresh_from_db()

        self.assertFalse(
            member.all_branches
        )

        self.assertEqual(
            member.branch_id,
            self.branch.pk,
        )

        self.assertEqual(
            set(
                member.allowed_branches.values_list(
                    "pk",
                    flat=True,
                )
            ),
            {
                self.branch.pk
            },
        )

        # 8. Existing session now has service read access.

        self.expect(
            self.api(
                "GET",
                service_path,
                client=manager,
            ),
            200,
        )

        # View permission does not imply Edit permission.

        self.expect(
            self.api(
                "PATCH",
                service_path,
                {"name": "Unauthorized"},
                client=manager,
            ),
            403,
        )

        # 9. Unauthorized attempts must not mutate data.

        self.service.refresh_from_db()

        self.assertEqual(
            self.service.name,
            "Before demotion",
        )


    def test_R07_required_password_reset_blocks_direct_apis(self):
        self.staff.must_change_password=True; self.staff.save(update_fields=['must_change_password'])
        staff=self.fresh_client(user=self.staff,business=self.business)
        for path in ('tickets/','counters/','branches/','memberships/'):
            self.expect(self.api('GET',path,client=staff),403)
        self.expect(self.api('POST',f'counters/{self.counter.pk}/call-next/',client=staff),403)

    def test_R08_wrong_business_code_cannot_login(self):
        guest=self.fresh_client()
        r=self.expect(self.api('POST','auth/login/',{'business_code':self.business_two.business_code,'email':self.staff.email,'password':PASSWORD},client=guest),401)
        self.assertEqual(self.json_data(r)['code'],'INVALID_CREDENTIALS')
        self.assertNotIn('business_id',guest.session)

    def test_S01_foreign_objects_and_ticket_actions(self):
        foreign=self.new_ticket(branch=self.foreign_branch,offering=self.foreign_offering,counter=self.foreign_counter,state=Ticket.Status.CALLED)
        for resource,obj in [('branches',self.foreign_branch),('services',self.service_two),('branch-services',self.foreign_offering),('counters',self.foreign_counter)]:
            self.expect(self.api('GET',f'{resource}/{obj.pk}/'),(403,404))
            self.expect(self.api('DELETE',f'{resource}/{obj.pk}/'),(403,404))
        self.expect(self.api('POST',f'tickets/{foreign.pk}/start/'),(403,404))
        foreign.refresh_from_db(); self.assertEqual(foreign.status,'CALLED')

    def test_S05_tracking_no_private_fields_or_foreign_cancel(self):
        ticket=self.new_ticket(); guest=self.fresh_client()
        path=f'public/tickets/{ticket.tracking_token}/'
        data=self.json_data(self.expect(self.api('GET',path,client=guest),200))
        for field in ('browser_session_id','request_id','email','password','actor','business_code'):
            self.assertNotIn(field,data)
        self.assertFalse(data['can_cancel'])
        self.expect(self.api('POST',path+'cancel/',client=guest),403)
        self.expect(self.api('GET',f'public/tickets/{uuid.uuid4()}/',client=guest),404)

    def test_S08_malformed_join_inputs_no_write(self):
        guest=self.fresh_client(); path=f'public/{self.business.slug}/{self.branch.slug}/join/'
        for payload in ({'branch_service_id':-1,'request_id':str(uuid.uuid4())},{'branch_service_id':self.offering.pk,'request_id':'bad-uuid'},{'branch_service_id':{},'request_id':[]},{}):
            with self.subTest(payload=payload):
                self.expect(self.api('POST',path,payload,client=guest),400)
        self.assertEqual(Ticket.objects.count(),0)


    def test_S02_login_throttled_after_repeated_invalid_credentials(self):
        guest = self.fresh_client()

        payload = {
            'business_code': self.business.business_code,
            'email': self.owner.email,
            'password': 'not-the-password'
        }

        # Obtain CSRF credentials before measuring login attempts.
        self.csrf(guest)

        # Reset isolated test throttle counters.
        cache.clear()

        codes = []

        for _ in range(11):
            response = self.api(
                'POST',
                'auth/login/',
                payload,
                client=guest
            )

            codes.append(response.status_code)

        # First ten invalid login attempts must be rejected.
        self.assertEqual(
            codes[:10],
            [401] * 10,
            f'Unexpected login response sequence: {codes}'
        )

        # The next attempt must be throttled.
        self.assertEqual(
            codes[10],
            429
        )

        # Further attempts must remain throttled.
        self.expect(
            self.api(
                'POST',
                'auth/login/',
                payload,
                client=guest
            ),
            429
        )

        # Invalid credentials must never establish a session.
        self.assertNotIn(
            'business_id',
            guest.session
        )

        self.assertNotIn(
            '_auth_user_id',
            guest.session
        )


    def test_S08_malformed_private_date_service_filters_are_controlled(self):
        # User-supplied invalid filters must never escape as a 500.
        for query in ('date=not-a-date','service=not-a-number'):
            with self.subTest(query=query):
                self.expect(self.api('GET',f'tickets/?{query}'),(400,404))
