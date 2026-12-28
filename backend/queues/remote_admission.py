"""Remote queue admission with explicit, trusted location-provider boundary."""
import math
import hashlib
from datetime import timedelta, datetime
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.module_loading import import_string
from businesses.models import BranchLifecycle
from .models import CustomerJourney, RemoteProofUse, Ticket
from .services import fail, lock_queue_configuration, add_event

def radius():
    try:
        value=float(getattr(settings,"QUEUEBEE_REMOTE_ARRIVAL_RADIUS_METRES",""))
        return value if math.isfinite(value) and 0<value<=1000 else None
    except (TypeError,ValueError):
        return None

def verifier_configured():
    verifier=getattr(settings,"QUEUEBEE_LOCATION_VERIFIER","")
    if verifier=="queues.providers.verify_location":
        from .providers import configured
        if not configured("location"): return False
    return bool(verifier and radius() is not None)

def coords(lat,lon):
    if isinstance(lat,bool) or isinstance(lon,bool):
        raise ValueError("Invalid coordinates")
    lat,lon=float(lat),float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
        raise ValueError("Invalid coordinates")
    return lat,lon

def km_between(a,b):
    lat1,lon1=map(math.radians,a)
    lat2,lon2=map(math.radians,b)
    v=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371.0088*2*math.asin(math.sqrt(min(1,max(0,v))))

def branch_coords(branch):
    data=BranchLifecycle.objects.filter(branch=branch).values("latitude","longitude").first()
    if not data or data["latitude"] is None or data["longitude"] is None:
        return None
    try:
        return coords(data["latitude"],data["longitude"])
    except ValueError:
        return None

def remote_policy(branch):
    from .journey_domain import policy_for
    values,policy=policy_for(branch)
    if "Remote joining" not in values.get("features",[]) or policy.get("remote") is not True:
        fail("REMOTE_DISABLED","Remote joining is disabled.")
    if not verifier_configured() or branch_coords(branch) is None:
        fail("LOCATION_UNAVAILABLE","Verified location or branch coordinates are not configured.")
    if not all(policy.get(k) for k in ("distance","arrival","remoteLimit")):
        fail("REMOTE_UNCONFIGURED","Remote distance, arrival allowance and capacity are required.")
    # Configuration serializer allows large generic values; bound remote allowance to one day.
    if not 1<=policy["arrival"]<=1440:
        fail("REMOTE_UNCONFIGURED","Configure an arrival allowance of 1–1440 minutes.")
    return {"distance_km":policy["distance"],"arrival_minutes":policy["arrival"],"remote_limit":policy["remoteLimit"],"arrival_radius_metres":radius()}

def proof_claims(branch,browser,proof,purpose):
    if not verifier_configured() or not proof:
        fail("LOCATION_PROOF_REQUIRED","A trusted location proof is required.")
    try:
        claims=import_string(settings.QUEUEBEE_LOCATION_VERIFIER)(proof=proof,browser_id=str(browser),
            business_id=branch.business_id,branch_id=branch.pk,purpose=purpose)
        if not isinstance(claims,dict) or claims.get("verified") is not True or str(claims.get("browser_id"))!=str(browser) or claims.get("business_id")!=branch.business_id or claims.get("branch_id")!=branch.pk or claims.get("purpose")!=purpose:
            raise ValueError("Invalid verification scope")
        location=coords(claims["latitude"],claims["longitude"])
        observed=claims["observed_at"]
        if not isinstance(observed,datetime) or timezone.is_naive(observed) or abs((timezone.now()-observed).total_seconds())>120:
            raise ValueError("Stale proof")
    except Exception:
        fail("LOCATION_PROOF_INVALID","Location proof is invalid or expired.")
    return {"location":location,"observed_at":observed,"digest":hashlib.sha256(proof.encode()).hexdigest()}

def consume(journey,claims,purpose,max_km):
    loc=branch_coords(journey.branch)
    if not claims or not loc or abs((timezone.now()-claims["observed_at"]).total_seconds())>120:
        fail("LOCATION_PROOF_INVALID","Location proof is invalid or expired.")
    if km_between(loc,claims["location"])>max_km:
        fail("OUTSIDE_ALLOWED_DISTANCE","Verified location is outside the permitted radius.")
    if RemoteProofUse.objects.filter(digest=claims["digest"]).exists():
        fail("LOCATION_PROOF_REPLAY","Use a fresh location proof.")
    RemoteProofUse.objects.create(journey=journey,digest=claims["digest"],purpose=purpose)

def admit_remote(j,claims,policy):
    count=CustomerJourney.objects.filter(branch=j.branch,admission_channel="remote",arrived_at__isnull=True,state__in=["ACTIVE","BLOCKED"]).exclude(pk=j.pk).count()
    if count>=policy["remote_limit"]:
        fail("REMOTE_CAPACITY_REACHED","Remote queue capacity is reached.")
    consume(j,claims,"join",policy["distance_km"])
    j.arrival_deadline=timezone.now()+timedelta(minutes=policy["arrival_minutes"])
    j.save(update_fields=["arrival_deadline"])

def can_call(stage):
    return stage.journey.admission_channel!="remote" or stage.journey.arrived_at is not None

def confirm_arrival(j,claims):
    if j.admission_channel!="remote" or j.state not in ("ACTIVE","BLOCKED"):
        fail("INVALID_TRANSITION","No active remote arrival to confirm.")
    if j.arrived_at is not None:
        return
    if not j.arrival_deadline or j.arrival_deadline<=timezone.now():
        fail("ARRIVAL_EXPIRED","Arrival deadline has passed.")
    configured_radius=radius()
    if configured_radius is None:
        fail("LOCATION_UNAVAILABLE","Verified arrival is not configured.")
    # Preserve admission-time radius against policy changes.
    max_km=min(configured_radius,j.price_snapshot.get("remote_policy",{}).get("arrival_radius_metres",configured_radius))/1000
    consume(j,claims,"arrival",max_km)
    j.arrived_at=timezone.now()
    j.save(update_fields=["arrived_at","updated_at"])

def expire_remote():
    count=0
    ids=list(CustomerJourney.objects.filter(admission_channel="remote",arrived_at__isnull=True,state__in=["ACTIVE","BLOCKED"],
        arrival_deadline__lte=timezone.now()).order_by("pk").values_list("pk",flat=True)[:500])
    for pk in ids:
        with transaction.atomic():
            business_id=CustomerJourney.objects.values_list("business_id",flat=True).get(pk=pk)
            lock_queue_configuration(business_id)
            j=CustomerJourney.objects.select_for_update().get(pk=pk)
            if j.state not in ("ACTIVE","BLOCKED") or j.arrived_at or not j.arrival_deadline or j.arrival_deadline>timezone.now():
                continue
            stage=j.stages.filter(ticket__status__in=["WAITING","HOLD"]).select_related("ticket").first()
            if not stage:
                from .journey_domain import set_state
                j.stages.filter(ticket__isnull=True).update(skipped=True)
                set_state(j,"ABANDONED","REMOTE_ARRIVAL_TIMEOUT")
                count+=1
                continue
            t=Ticket.objects.select_for_update().get(pk=stage.ticket_id)
            previous=t.status
            t.status="NO_SHOW";t.closed_at=timezone.now()
            t.save(update_fields=["status","closed_at"])
            add_event(t,previous,"NO_SHOW",reason="REMOTE_ARRIVAL_TIMEOUT")
            count+=1
    return count
