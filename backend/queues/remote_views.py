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
