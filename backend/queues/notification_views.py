from rest_framework import serializers
from rest_framework.response import Response
from businesses.configuration_serializers import StrictSerializer
from .journey_views import PublicJourneyBase,get_journey,parse
from .models import NotificationPreference
from .notifications import preference
from .providers import configured
from .services import fail
from .appointment_views import own

class PreferenceInput(StrictSerializer):
    enabled=serializers.BooleanField()

class Preference(PublicJourneyBase):
    def customer(self,request,token,appointment=False):
        return (own(request,token) if appointment else get_journey(token,request)).customer
    def get(self,request,token,appointment=False):
        c=self.customer(request,token,appointment)
        return Response({"available":bool(c and configured("notification")),"enabled":preference(c)})
    def post(self,request,token,appointment=False):
        c=self.customer(request,token,appointment)
        d=parse(PreferenceInput,request)
        if not c or (d["enabled"] and not configured("notification")):
            fail("NOTIFICATIONS_UNAVAILABLE","External notifications are unavailable.")
        NotificationPreference.objects.update_or_create(customer=c,defaults={"enabled":d["enabled"]})
        return Response({"available":configured("notification"),"enabled":d["enabled"]})
