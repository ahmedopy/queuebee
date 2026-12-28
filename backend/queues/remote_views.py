from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import APIException
from businesses.configuration_serializers import StrictSerializer
from .journey_views import PublicJourneyBase,public_branch,get_journey,parse,browser_id
from .services import ensure_browser
from .journey_domain import payload
from .remote_admission import remote_policy,proof_claims,confirm_arrival

class RemoteCapability(PublicJourneyBase):
    def get(self,request,business_slug,branch_slug):
        from django.conf import settings
        branch=public_branch(business_slug,branch_slug)
        if not getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False):
            return Response({"available":False})
        try:
            policy=remote_policy(branch)
        except APIException:
            return Response({"available":False})
        # A provider integration may use this opaque browser identity to bind its
        # proof. It does not grant access without the actual session cookie.
        return Response({"available":True,"policy":policy,"browser_id":str(ensure_browser(request))})

class ArrivalInput(StrictSerializer):
    location_proof=serializers.CharField(max_length=4096)

class RemoteArrival(PublicJourneyBase):
    def post(self,request,token):
        j=get_journey(token,request)
        d=parse(ArrivalInput,request)
        if j.arrived_at:
            return Response(payload(j,browser_id(request)))
        claims=proof_claims(j.branch,browser_id(request),d["location_proof"],"arrival")
        with transaction.atomic():
            j=get_journey(token,request,True)
            confirm_arrival(j,claims)
            return Response(payload(j,browser_id(request)))

class LocationSession(PublicJourneyBase):
    def post(self,request,business_slug=None,branch_slug=None,token=None):
        from .providers import location_link
        from .services import fail
        if token:
            j=get_journey(token,request)
            if j.admission_channel!="remote" or j.arrived_at or j.state not in ("ACTIVE","BLOCKED"):
                fail("INVALID_TRANSITION","No remote arrival to verify.")
            branch=j.branch; purpose="arrival"; browser=browser_id(request)
        else:
            from django.conf import settings
            if not settings.QUEUEBEE_ENABLE_MANAGED_JOURNEYS: fail("REMOTE_DISABLED","Managed journeys are disabled.")
            branch=public_branch(business_slug,branch_slug)
            remote_policy(branch)
            purpose="join"; browser=ensure_browser(request)
        try:
            url=location_link(branch,browser,purpose)
        except Exception:
            fail("LOCATION_UNAVAILABLE","Verification service unavailable.")
        if not url: fail("LOCATION_UNAVAILABLE","Verification service unavailable.")
        return Response({"url":url})
