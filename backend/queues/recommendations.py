"""Branch selection advice, never a reservation or a fabricated travel estimate."""
import math
from django.conf import settings
from django.utils.module_loading import import_string
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import APIException,ValidationError,NotFound
from businesses.configuration_serializers import StrictSerializer
from businesses.models import Branch,BranchService
from businesses.catalog_views import branch_profile_data
from .journey_views import PublicJourneyBase,public_branch,parse
from .journey_domain import candidates,check_admission,policy_for,routing_operator,get_offering
from .remote_admission import branch_coords,coords,km_between
from .models import Ticket,JourneyStage
from .services import today_dhaka

def first_wait(offering,special_assistance=False):
    estimates=[]
    for counter,member in candidates(offering,special_assistance=special_assistance):
        if Ticket.objects.filter(counter=counter,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists():
            continue
        tickets=Ticket.objects.filter(branch=offering.branch,queue_date=today_dhaka(),status="WAITING",
            branch_service__counter_services__counter=counter,branch_service__counter_services__is_active=True).select_related("branch_service")
        minutes=0
        known=True
        for t in tickets:
            allowed,operator=routing_operator(counter,t)
            if not allowed or (operator and operator.pk!=member.pk):
                continue
            stage=JourneyStage.objects.filter(ticket=t).first()
            duration=stage.duration_minutes if stage else branch_profile_data(t.branch_service)["effective"]["duration_minutes"]
            if duration is None:
                known=False;break
            minutes+=duration
        if known:
            estimates.append(minutes)
    return min(estimates) if estimates else None

class Location(StrictSerializer):
    latitude=serializers.FloatField(min_value=-90,max_value=90)
    longitude=serializers.FloatField(min_value=-180,max_value=180)

class RecommendationsInput(StrictSerializer):
    special_assistance=serializers.BooleanField(required=False,default=False)
    branch_service_ids=serializers.ListField(child=serializers.IntegerField(min_value=1),min_length=1,max_length=10)
    location=Location(required=False)
    include_travel=serializers.BooleanField(default=False)
    sort=serializers.ChoiceField(choices=["nearest","least_wait","best_fit"],default="least_wait")
    def validate_branch_service_ids(self,ids):
        if len(ids)!=len(set(ids)):
            raise ValidationError("Duplicate services.")
        return ids

class BranchRecommendations(PublicJourneyBase):
    def post(self,request,business_slug,branch_slug):
        if not getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False):
            raise NotFound("Managed journey rollout is disabled.")
        source=public_branch(business_slug,branch_slug)
        d=parse(RecommendationsInput,request)
        services=[get_offering(source,pk).service_id for pk in d["branch_service_ids"]]
        origin=None
        if "location" in d:
            try:
                origin=coords(d["location"]["latitude"],d["location"]["longitude"])
            except ValueError:
                raise ValidationError("Invalid coordinates.")
        rows=[]
        for b in Branch.objects.filter(business_id=source.business_id,is_active=True).order_by("pk")[:100]:
            _,policy=policy_for(b)
            if b.pk!=source.pk and policy.get("visibility")!="public":
                continue
            offerings=[]
            try:
                for service in services:
                    o=BranchService.objects.filter(branch=b,service_id=service,service__business_id=b.business_id,is_active=True,service__is_active=True).select_related("service","branch__business").first()
                    if o is None or not candidates(o,special_assistance=d["special_assistance"]):
                        break
                    check_admission(o);offerings.append(o)
            except APIException:
                continue
            if len(offerings)!=len(services):
                continue
            wait=first_wait(offerings[0],d["special_assistance"])
            destination=branch_coords(b)
            distance=round(km_between(origin,destination),2) if origin and destination else None
            travel=None
            if d["include_travel"] and origin and destination and getattr(settings,"QUEUEBEE_TRAVEL_ESTIMATOR",""):
                try:
                    value=import_string(settings.QUEUEBEE_TRAVEL_ESTIMATOR)(origin=origin,destination=destination)
                    if not isinstance(value,bool) and math.isfinite(float(value)) and 0<=float(value)<=1440:
                        travel=round(float(value),1)
                except Exception:
                    pass
            rows.append({"id":b.pk,"name":b.name,"slug":b.slug,"branch_service_ids":[o.pk for o in offerings],
                "straight_line_distance_km":distance,"travel_minutes":travel,"estimated_first_service_wait_minutes":wait,
                "total_minutes":round(wait+travel,1) if wait is not None and travel is not None else None})
        fields={"nearest":"straight_line_distance_km","least_wait":"estimated_first_service_wait_minutes","best_fit":"total_minutes"}
        field=fields[d["sort"]]
        rows.sort(key=lambda x:(x[field] is None,x[field] if x[field] is not None else 0,x["id"]))
        return Response({"branches":rows,"ranking":d["sort"],"ranking_available":any(x[field] is not None for x in rows),
                         "travel_is_provider_estimate":any(x["travel_minutes"] is not None for x in rows)})
