import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import Membership
from businesses.models import Branch, BranchService, Counter, CounterService, Service, SaaSPlan, PlanFeaturePolicy
from businesses.services import build_business
from queues.models import CustomerJourney, JourneyStage, Ticket
from queues.services import today_dhaka

@override_settings(ALLOWED_HOSTS=["testserver"], PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   QUEUEBEE_ENABLE_MANAGED_JOURNEYS=False)
class QueueBeeIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_plans", verbosity=0)
        cls.owner=get_user_model().objects.create_user(email="owner@example.test",password="SecurePass!123")
        cls.biz=build_business(cls.owner,name="Test",slug="test-biz",plan_code="BUSINESS")
        cls.branch=Branch.objects.create(business=cls.biz,name="Main",slug="main")
        cls.other=Branch.objects.create(business=cls.biz,name="Second",slug="second")
        cls.service=Service.objects.create(business=cls.biz,name="Haircut",slug="haircut")
        cls.offering=BranchService.objects.create(branch=cls.branch,service=cls.service,token_prefix="A")
        cls.counter=Counter.objects.create(branch=cls.branch,business=cls.biz,number=1,label="One",is_open=True)
        CounterService.objects.create(counter=cls.counter,branch_service=cls.offering)
        cls.foreign_owner=get_user_model().objects.create_user(email="foreign@example.test",password="SecurePass!123")
        cls.foreign=build_business(cls.foreign_owner,name="Other",slug="other-biz",plan_code="STARTER")
        cls.foreign_branch=Branch.objects.create(business=cls.foreign,name="Other",slug="other")
    def setUp(self):
        self.client=APIClient()
        self.client.force_login(self.owner)
        session=self.client.session
        session["business_id"]=self.biz.pk
        session.save()
        self.params={"business":self.biz.pk}
    def post(self,path,data):
        return self.client.post("/api/v1/"+path+"?business="+str(self.biz.pk),data,format="json")
    def patch(self,path,data):
        return self.client.patch("/api/v1/"+path+"?business="+str(self.biz.pk),data,format="json")
    def activate(self,ids,kind,active,apply=False,expected=None):
        body={"kind":kind,"ids":ids,"is_active":active,"apply":apply}
        if expected is not None:body["expected"]=expected
        return self.post("configuration/bulk-activation/",body)
    def test_branch_bulk_review_and_apply(self):
        ids=[self.branch.pk,self.other.pk]
        r=self.activate(ids,"branches",False)
        self.assertEqual(r.status_code,200,r.data)
        self.branch.refresh_from_db();self.assertTrue(self.branch.is_active)
        self.counter.refresh_from_db();self.assertTrue(self.counter.is_open)
        r=self.activate(ids,"branches",False,True,r.data["expected"])
        self.assertEqual(r.status_code,200,r.data)
        self.branch.refresh_from_db();self.other.refresh_from_db();self.counter.refresh_from_db()
        self.assertFalse(self.branch.is_active);self.assertFalse(self.other.is_active);self.assertFalse(self.counter.is_open)
    def test_branch_bulk_rejects_foreign_id(self):
        r=self.activate([self.branch.pk,self.foreign_branch.pk],"branches",False)
        self.assertEqual(r.status_code,400,r.data)
        self.branch.refresh_from_db();self.assertTrue(self.branch.is_active)
    def test_branch_bulk_rejects_stale(self):
        r=self.activate([self.other.pk],"branches",False,True,{str(self.other.pk):False})
        self.assertEqual(r.status_code,409,r.data)
    def test_branch_bulk_rejects_over_quota(self):
        self.biz.subscription.plan=SaaSPlan.objects.get(code="STARTER")
        self.biz.subscription.save()
        self.other.is_active=False;self.other.save()
        r=self.activate([self.other.pk],"branches",True)
        self.assertEqual(r.status_code,409,r.data)
    def test_bulk_open_close_review_apply(self):
        body={"changes":[{"counter_id":self.counter.pk,"is_open":False}],"apply":False}
        r=self.post("configuration/bulk-counters/",body)
        self.assertEqual(r.status_code,200,r.data)
        self.counter.refresh_from_db();self.assertTrue(self.counter.is_open)
        expected=r.data["expected"]
        r=self.post("configuration/bulk-counters/",{**body,"apply":True,"expected":expected})
        self.assertEqual(r.status_code,200,r.data)
        self.counter.refresh_from_db();self.assertFalse(self.counter.is_open)
        r=self.post("configuration/bulk-counters/",{**body,"apply":True,"expected":expected})
        self.assertEqual(r.status_code,409,r.data)
    def test_blocked_journey_protects_branch_service_and_offering(self):
        j=CustomerJourney.objects.create(business=self.biz,branch=self.branch,browser_session_id=uuid.uuid4(),
            request_id=uuid.uuid4(),fingerprint="test",state="BLOCKED")
        JourneyStage.objects.create(journey=j,position=1,offering=self.offering,price=10)
        for path in (f"branches/{self.branch.pk}/",f"services/{self.service.pk}/",f"branch-services/{self.offering.pk}/"):
            with self.subTest(path=path):
                r=self.patch(path,{"is_active":False})
                self.assertEqual(r.status_code,409,r.data)
        r=self.activate([self.other.pk,self.branch.pk],"branches",False)
        self.assertEqual(r.status_code,409,r.data)
        self.other.refresh_from_db();self.assertTrue(self.other.is_active)
    def test_advanced_records_enforces_entitlement(self):
        PlanFeaturePolicy.objects.create(plan=self.biz.subscription.plan,allowed=[])
        r=self.client.get("/api/v1/reports/records/",self.params)
        self.assertEqual(r.status_code,403,r.data)
    def test_excel_template_download(self):
        r=self.client.get("/api/v1/configuration/import-template/",self.params)
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.content.startswith(b"PK"))
    def test_public_customer_join_and_owner_call_flow(self):
        public=APIClient()
        base="/api/v1/public/test-biz/main/"
        r=public.get(base+"services/")
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data["services"][0]["id"],self.offering.pk)
        req={"branch_service_id":self.offering.pk,"request_id":str(uuid.uuid4())}
        r=public.post(base+"join/",req,format="json")
        self.assertEqual(r.status_code,201,r.data)
        t=Ticket.objects.get(request_id=req["request_id"])
        again=public.post(base+"join/",req,format="json")
        self.assertIn(again.status_code,(200,201),again.data)
        self.assertEqual(Ticket.objects.filter(request_id=req["request_id"]).count(),1)
        stranger=APIClient()
        r=stranger.post(f"/api/v1/public/tickets/{t.tracking_token}/cancel/",{},format="json")
        self.assertIn(r.status_code,(403,404,409),r.data)
        for path in (f"counters/{self.counter.pk}/call-next/",f"tickets/{t.pk}/start/",f"tickets/{t.pk}/complete/"):
            r=self.post(path,{})
            self.assertEqual(r.status_code,200,r.data)
        t.refresh_from_db();self.assertEqual(t.status,"COMPLETED")
    def test_owner_registration_csrf_and_business_session(self):
        client=APIClient(enforce_csrf_checks=True)
        data={"email":"new@example.test","password":"SecuredPassword!123","business_name":"New","business_slug":"new-biz","plan_code":"STARTER"}
        r=client.post("/api/v1/auth/register-business/",data,format="json")
        self.assertEqual(r.status_code,403)
        client.get("/api/v1/auth/csrf/")
        r=client.post("/api/v1/auth/register-business/",data,format="json",HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(client.get("/api/v1/auth/me/").status_code,200)

    def test_ticket_history_scoped_and_branding_visible(self):
        from businesses.models import BusinessConfiguration
        BusinessConfiguration.objects.create(business=self.biz,values={"brand":"Custom brand","instructions":"Ask reception"})
        public=APIClient();base="/api/v1/public/test-biz/main/"
        r=public.get(base+"services/")
        self.assertEqual(r.data["business"]["display_name"],"Custom brand")
        self.assertEqual(r.data["business"]["instructions"],"Ask reception")
        r=public.post(base+"join/",{"branch_service_id":self.offering.pk,"request_id":str(uuid.uuid4())},format="json")
        self.assertEqual(r.status_code,201,r.data)
        t=Ticket.objects.get(branch=self.branch)
        r=self.client.get(f"/api/v1/tickets/{t.pk}/history/",self.params)
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(len(r.data["events"]),1)
        foreign=APIClient();foreign.force_login(self.foreign_owner)
        session=foreign.session;session["business_id"]=self.foreign.pk;session.save()
        r=foreign.get(f"/api/v1/tickets/{t.pk}/history/")
        self.assertEqual(r.status_code,404,r.data)

    def test_paid_managed_ticket_cannot_cancel_through_legacy_route(self):
        from queues.models import JourneyPayment
        from decimal import Decimal
        public=APIClient();base="/api/v1/public/test-biz/main/"
        r=public.post(base+"join/",{"branch_service_id":self.offering.pk,"request_id":str(uuid.uuid4())},format="json")
        self.assertEqual(r.status_code,201,r.data)
        t=Ticket.objects.get(branch=self.branch)
        j=CustomerJourney.objects.create(business=self.biz,branch=self.branch,browser_session_id=t.browser_session_id,
            request_id=uuid.uuid4(),fingerprint="test",state="ACTIVE")
        JourneyStage.objects.create(journey=j,position=1,offering=self.offering,price=10,ticket=t)
        JourneyPayment.objects.create(journey=j,amount=Decimal("10"),currency="BDT",timing="before",state="RECORDED")
        r=public.post(f"/api/v1/public/tickets/{t.tracking_token}/cancel/",{},format="json")
        self.assertEqual(r.status_code,409,r.data)
        t.refresh_from_db();self.assertEqual(t.status,"WAITING")

    def test_bulk_delete_review_and_protected_rollback(self):
        unused=Service.objects.create(business=self.biz,name="Unused",slug="unused")
        r=self.post("configuration/bulk-service-delete/",{"ids":[unused.pk,self.service.pk]})
        self.assertEqual(r.status_code,409,r.data)
        self.assertTrue(Service.objects.filter(pk=unused.pk).exists())
        r=self.post("configuration/bulk-service-delete/",{"ids":[unused.pk]})
        self.assertEqual(r.status_code,200,r.data)
        self.assertTrue(Service.objects.filter(pk=unused.pk).exists())
        r=self.post("configuration/bulk-service-delete/",{"ids":[unused.pk],"apply":True,"expected":r.data["expected"]})
        self.assertEqual(r.status_code,200,r.data)
        self.assertFalse(Service.objects.filter(pk=unused.pk).exists())
    def test_bulk_mapping_review_apply_and_stale(self):
        c=Counter.objects.create(branch=self.branch,business=self.biz,number=2,label="Two")
        body={"changes":[{"counter_id":c.pk,"offering_id":self.offering.pk,"is_active":True}]}
        r=self.post("configuration/bulk-mappings/",body)
        self.assertEqual(r.status_code,200,r.data)
        self.assertFalse(CounterService.objects.filter(counter=c,branch_service=self.offering).exists())
        expected=r.data["expected"]
        r=self.post("configuration/bulk-mappings/",{**body,"expected":expected,"apply":True})
        self.assertEqual(r.status_code,200,r.data)
        self.assertTrue(CounterService.objects.filter(counter=c,branch_service=self.offering,is_active=True).exists())
        r=self.post("configuration/bulk-mappings/",{**body,"expected":expected,"apply":True})
        self.assertEqual(r.status_code,409,r.data)

    def test_staff_cannot_configure_counter_but_can_close(self):
        from accounts.services import create_team_member
        member=create_team_member(owner=self.owner,business_id=self.biz.pk,email="staff@example.test",
            temporary_password="StrongSecret!123",role="STAFF",all_branches=False,branch_ids=[self.branch.pk])
        member.user.must_change_password=False;member.user.save()
        staff=APIClient();staff.force_login(member.user)
        sess=staff.session;sess["business_id"]=self.biz.pk;sess.save()
        r=staff.post("/api/v1/counters/",{"branch":self.branch.pk,"number":3,"label":"New"},format="json")
        self.assertEqual(r.status_code,403,r.data)
        r=staff.patch(f"/api/v1/counters/{self.counter.pk}/",{"label":"Modified"},format="json")
        self.assertEqual(r.status_code,403,r.data)
        r=staff.patch(f"/api/v1/counters/{self.counter.pk}/",{"is_open":False},format="json")
        self.assertEqual(r.status_code,200,r.data)

    def test_scoped_team_list_omits_other_branch_members(self):
        from accounts.models import BusinessRole
        from accounts.rbac_defaults import empty_permissions
        from accounts.services import create_team_member
        permissions=empty_permissions();permissions["team"]["view"]=True
        role=BusinessRole.objects.create(business=self.biz,code="TEAM_VIEWER",name="Team viewer",permissions=permissions)
        viewer=create_team_member(owner=self.owner,business_id=self.biz.pk,email="viewer@example.test",
            temporary_password="SecurePwd!123",role_id=role.pk,all_branches=False,branch_ids=[self.branch.pk])
        other=create_team_member(owner=self.owner,business_id=self.biz.pk,email="otherstaff@example.test",
            temporary_password="SecurePwd!123",role="STAFF",all_branches=False,branch_ids=[self.other.pk])
        shared=create_team_member(owner=self.owner,business_id=self.biz.pk,email="shared@example.test",
            temporary_password="SecurePwd!123",role="STAFF",all_branches=False,branch_ids=[self.branch.pk,self.other.pk])
        viewer.user.must_change_password=False;viewer.user.save()
        c=APIClient();c.force_login(viewer.user)
        se=c.session;se["business_id"]=self.biz.pk;se.save()
        r=c.get("/api/v1/memberships/")
        self.assertEqual(r.status_code,200,r.data)
        by_id={row["id"]:row for row in r.data}
        self.assertNotIn(other.pk,by_id)
        self.assertEqual(by_id[shared.pk]["branch_ids"],[self.branch.pk])
    def test_worker_expiry_is_idempotent(self):
        from queues.tasks import expire_called_tickets
        from queues.services import join_queue, call_next
        t,_=join_queue(business=self.biz,branch=self.branch,branch_service_id=self.offering.pk,
            browser_id=uuid.uuid4(),request_id=uuid.uuid4())
        call_next(self.counter,self.owner)
        Ticket.objects.filter(pk=t.pk).update(called_at=timezone.now()-timedelta(minutes=10))
        self.assertEqual(expire_called_tickets(),1)
        self.assertEqual(expire_called_tickets(),0)
        t.refresh_from_db()
        self.assertEqual(t.status,"NO_SHOW")
        self.assertEqual(t.events.filter(to_status="NO_SHOW").count(),1)
    def test_plan_downgrade_rejects_excess_active_branches(self):
        r=self.post("subscription/change-plan/",{"plan_code":"STARTER","business_id":self.biz.pk})
        self.assertEqual(r.status_code,409,r.data)
        self.biz.subscription.refresh_from_db()
        self.assertEqual(self.biz.subscription.plan.code,"BUSINESS")
