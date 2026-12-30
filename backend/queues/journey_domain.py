"""Managed journey rules. Existing single-service tickets keep their legacy contract."""
import hashlib
import json
import uuid
from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from accounts.permissions import resolve_member_access, can_access_branch, has_permission, RBACDenied
from businesses.models import (BranchService, Counter, CounterProfile, CounterService, StaffShift,
    StaffQualification, ServicePackage, OperationalResource, BranchLifecycle, AdvancedServicePolicy, OfferingPolicy)
from businesses.configuration_views import snapshot, branch_payload
from businesses.catalog_views import branch_profile_data
from businesses.setup_domain import admission_allowed
from .models import CustomerJourney, JourneyStage, StaffChangeProposal, Ticket, QueueDay, JourneyReview
from .services import join_queue, lock_queue_configuration, fail, today_dhaka, add_event

OPEN = ("ACTIVE", "BLOCKED")

def member_allowed(member, branch):
    if not member.is_active or not member.user.is_active or member.business_id != branch.business_id:
        return False
    try:
        access = resolve_member_access(member)
        return can_access_branch(access, branch.pk) and has_permission(access, "queue", "edit")
    except RBACDenied:
        return False

def working_staff(counter, offering_id):
    """Only real qualified, checked-in operators with current required resources."""
    if not counter.is_active or not counter.is_open or not counter.branch.is_active:
        return []
    profile = CounterProfile.objects.filter(counter=counter).first()
    if not profile:
        return []
    from businesses.service_resources import resources_match
    if not CounterService.objects.filter(counter=counter, branch_service_id=offering_id, is_active=True,
        branch_service__branch_id=counter.branch_id, branch_service__service__business_id=counter.business_id).exists():
        return []
    now = timezone.now()
    shifts = StaffShift.objects.filter(counter=counter, state="WORKING", checked_in_at__isnull=False,
        starts_at__lte=now, ends_at__gt=now, membership__business_id=counter.business_id,
        membership__is_active=True, membership__user__is_active=True).select_related("membership__user","membership__business","membership__role_config")
    result = []
    for shift in shifts.order_by("membership_id", "pk"):
        member = shift.membership
        if not member_allowed(member, counter.branch):
            continue
        if not StaffQualification.objects.filter(membership=member, offering_id=offering_id, is_active=True).exists():
            continue
        assigned = list(shift.resources.all())
        if not resources_match(counter, offering_id, assigned):
            continue
        if StaffShift.objects.filter(membership=member, state__in=["WORKING","BREAK"]).exclude(pk=shift.pk).exists():
            continue
        exclusive = [r.pk for r in assigned if r.exclusive]
        if exclusive and StaffShift.objects.filter(resources__pk__in=exclusive, state__in=["WORKING","BREAK"]).exclude(pk=shift.pk).exists():
            continue
        result.append(member)
    return result

def candidates(offering, preferred_id=None, special_assistance=False):
    counters = Counter.objects.filter(branch=offering.branch, business_id=offering.branch.business_id,
        is_active=True,is_open=True,counter_services__branch_service=offering,counter_services__is_active=True).order_by("pk")
    pairs = []
    for counter in counters:
        profile=CounterProfile.objects.filter(counter=counter).first()
        if not profile or profile.dedicated != special_assistance:
            continue
        for member in working_staff(counter, offering.pk):
            if preferred_id is None or member.pk == preferred_id:
                pairs.append((counter,member))
    return pairs

def best_fit(offering, preferred_id=None, special_assistance=False):
    pairs=candidates(offering,preferred_id,special_assistance)
    if not pairs:
        return None
    scores=[]
    for counter,member in pairs:
        profile=CounterProfile.objects.get(counter=counter)
        queued=JourneyStage.objects.filter(assigned_staff=member,ticket__status__in=Ticket.ACTIVE_STATUSES)
        count=queued.count()
        known_minutes=sum(queued.exclude(duration_minutes__isnull=True).values_list("duration_minutes",flat=True))
        unknown=queued.filter(duration_minutes__isnull=True).count()
        occupied=Ticket.objects.filter(counter=counter,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exclude(pk__in=queued.values("ticket_id")).exists()
        shared=0
        if profile.queue_mode=="SHARED":
            compatible=StaffQualification.objects.filter(membership=member,is_active=True,offering__counter_services__counter=counter,offering__counter_services__is_active=True).values("offering_id")
            shared=JourneyStage.objects.filter(offering_id__in=compatible,ticket__status="WAITING",
                assigned_staff__isnull=True,preferred_staff__isnull=True,routing_mode="SHARED",journey__special_assistance=special_assistance).count()
        # Workload is primary. No priority queue or arbitrary skipping of FIFO.
        scores.append(((count+int(occupied)+shared,unknown,known_minutes,member.pk,counter.pk),counter,member))
    _,counter,member=min(scores,key=lambda row:row[0])
    return counter,member

def actor_can_operate(actor, member, branch):
    if actor is None:
        return False
    if actor.pk == member.user_id:
        return True
    from accounts.models import Membership
    m = Membership.objects.filter(user=actor, business_id=branch.business_id, is_active=True).first()
    if not m or not member_allowed(m, branch):
        return False
    access = resolve_member_access(m)
    return access.is_owner or access.role_code == "MANAGER"

def routing_operator(counter, ticket, actor=None, enforce_actor=False):
    stage = JourneyStage.objects.filter(ticket=ticket).select_related("assigned_staff","preferred_staff").first()
    if not stage:
        from businesses.models import OfferingResourceRequirement
        if CounterProfile.objects.filter(counter=counter,dedicated=True).exists() or OfferingResourceRequirement.objects.filter(offering_id=ticket.branch_service_id).exists():
            return (False,None)
        return (True,None)
    from .remote_admission import can_call
    if not can_call(stage):
        return (False,None)
    fixed = stage.assigned_staff_id or stage.preferred_staff_id
    profile=CounterProfile.objects.filter(counter=counter).first()
    if not profile or profile.dedicated != stage.journey.special_assistance or (not fixed and stage.routing_mode=="SHARED" and profile.queue_mode!="SHARED"):
        return (False,None)
    for member in working_staff(counter, ticket.branch_service_id):
        if (fixed is None or member.pk == fixed) and (not enforce_actor or actor_can_operate(actor, member, counter.branch)):
            return (True,member)
    return (False,None)

def select_operator(counter,ticket,actor):
    return routing_operator(counter,ticket,actor,enforce_actor=True)

def assert_stage_operator(ticket, actor, starting=False):
    stage = JourneyStage.objects.filter(ticket=ticket).select_related("assigned_staff").first()
    if not stage:
        return
    if not stage.assigned_staff_id or not actor_can_operate(actor, stage.assigned_staff, ticket.branch):
        raise PermissionDenied("Only the assigned operator or an authorized manager can perform this action.")
    if starting and not any(m.pk == stage.assigned_staff_id for m in working_staff(ticket.counter,ticket.branch_service_id)):
        fail("STAFF_UNAVAILABLE", "Assigned staff or required resources are unavailable.")

def policy_for(branch, offering=None):
    rev, vals = snapshot(branch.business_id)
    policy = branch_payload(branch,rev,vals)["effective"]
    if offering:
        base = AdvancedServicePolicy.objects.filter(service_id=offering.service_id).values_list("values",flat=True).first() or {}
        override = OfferingPolicy.objects.filter(offering=offering).values_list("overrides",flat=True).first() or {}
        policy = {**policy,**base,**override}
    return vals,policy

def admission_policy_conflict(offering):
    """Read-only effective schedule, holiday and capacity guard for all admissions."""
    branch=offering.branch
    _, policy = policy_for(branch,offering)
    from businesses.setup_domain import schedule_window
    reason=schedule_window(branch,offering=offering)
    if reason:
        return (reason,"Branch is closed for a holiday." if reason=="BRANCH_HOLIDAY" else "Outside configured admission hours.")
    capacity = policy.get("capacity")
    if capacity is not None and Ticket.objects.filter(branch=branch,branch_service=offering,status__in=Ticket.ACTIVE_STATUSES).count() >= capacity:
        return ("CAPACITY_REACHED","Service capacity has been reached.")
    return None

def check_admission(offering):
    branch=offering.branch
    from businesses.services import require_active_subscription
    require_active_subscription(branch.business)
    if not admission_allowed(branch) or not offering.is_active or not offering.service.is_active:
        fail("SERVICE_UNAVAILABLE","Branch or service is not accepting admissions.")
    conflict=admission_policy_conflict(offering)
    if conflict: fail(*conflict)
    if QueueDay.objects.filter(branch_service=offering,local_date=today_dhaka(),status="CLOSED").exists():
        fail("QUEUE_DAY_CLOSED","Queue day is closed.")

def get_offering(branch,pk):
    row=BranchService.objects.filter(pk=pk,branch=branch,service__business_id=branch.business_id).select_related("service","branch__business").first()
    if row is None:
        raise ValidationError("Invalid service for this branch.")
    return row

def money(value):
    return str(value.quantize(Decimal(".01"),rounding=ROUND_HALF_UP))

def build_quote(branch, selections, package_id=None, customer=None, channel="walkin", special_assistance=False):
    vals,_=policy_for(branch)
    features=vals.get("features")
    if package_id:
        from businesses.entitlements import require_feature
        require_feature(branch.business,"packages")
        if features is not None and "Packages & offers" not in features:
            fail("FEATURE_DISABLED","Packages are not enabled.")
        package=ServicePackage.objects.filter(pk=package_id,business_id=branch.business_id,is_active=True,branches=branch).first()
        day=today_dhaka()
        if not package or (package.valid_from and package.valid_from>day) or (package.valid_until and package.valid_until<day):
            fail("PACKAGE_UNAVAILABLE","Package is unavailable.")
        ids=list(package.services.order_by("pk").values_list("pk",flat=True))
        if len(ids)<2 or set(ids)!=set(BranchService.objects.filter(branch=branch,pk__in=[s["branch_service_id"] for s in selections]).values_list("service_id",flat=True)):
            raise ValidationError("Select all package services exactly once.")
    else:
        package=None
    rows=[]
    total=Decimal(0)
    for item in selections:
        offering=get_offering(branch,item["branch_service_id"])
        check_admission(offering)
        staff=item.get("preferred_staff_id")
        if staff and features is not None and "Preferred staff" not in features:
            fail("FEATURE_DISABLED","Preferred staff selection is disabled.")
        if not candidates(offering,staff,special_assistance):
            fail("STAFF_UNAVAILABLE","No eligible dedicated staff for a selected service. Please ask reception." if special_assistance else "No eligible working staff for a selected service.")
        profile=branch_profile_data(offering)["effective"]
        if profile["price"] is None:
            fail("PRICE_UNCONFIGURED","Price must be configured before joining a managed journey.")
        price=Decimal(profile["price"])
        total+=price
        rows.append((offering,staff,price,profile["duration_minutes"]))
    discount=Decimal(0)
    if package:
        discount=package.discount_value if package.discount_type=="fixed" else (total*package.discount_value/100).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
        if discount>total:
            fail("DISCOUNT_EXCEEDS_TOTAL","Invalid package discount.")
    from .customer_identity import bonus_amount
    bonus=bonus_amount(customer,branch,rows,total,discount,package_id)
    price={"currency":"BDT","subtotal":money(total),"discount":money(discount),"total":money(total-discount-bonus),
        "bonus":money(bonus),"package_id":package_id,"payment_timing":vals.get("payment"),
        "stages":[{"branch_service_id":o.pk,"price":money(p),"duration_minutes":d} for o,_,p,d in rows]}
    if special_assistance:
        price["special_assistance"]=True
    if channel=="remote":
        from .remote_admission import remote_policy
        price["remote_policy"]=remote_policy(branch)
    return rows,price

def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()

def set_state(journey,state,reason=""):
    journey.state=state
    journey.blocked_reason=reason
    journey.save(update_fields=["state","blocked_reason","updated_at"])
    from .customer_identity import settle_bonus
    settle_bonus(journey)

def activate(stage):
    j=stage.journey
    if j.admission_channel=="remote" and not j.arrived_at and j.arrival_deadline and j.arrival_deadline<=timezone.now():
        fail("ARRIVAL_EXPIRED","Arrival deadline has passed.")
    from .models import JourneyPayment
    if JourneyPayment.objects.filter(journey=j,timing="before",state="DUE").exists():
        fail("PAYMENT_REQUIRED","Confirmed payment must be recorded before service.")
    check_admission(stage.offering)
    pair=best_fit(stage.offering,stage.assigned_staff_id or stage.preferred_staff_id,j.special_assistance)
    if pair is None:
        fail("STAFF_UNAVAILABLE","No eligible working staff for the next stage.")
    counter,member=pair
    mode=CounterProfile.objects.get(counter=counter).queue_mode
    stage.routing_mode=mode
    # Shared, no-preference customers stay in the common FIFO until called.
    # Independent customers and preferred staff are confirmed immediately.
    if stage.assigned_staff_id or stage.preferred_staff_id or mode=="INDEPENDENT":
        stage.assigned_staff=member
    stage.save(update_fields=["routing_mode","assigned_staff"])
    ticket,_=join_queue(business=j.business,branch=j.branch,branch_service_id=stage.offering_id,
        browser_id=j.browser_session_id,request_id=uuid.uuid4(),journey_id=j.pk)
    stage.ticket=ticket
    stage.save(update_fields=["ticket"])
    set_state(j,"ACTIVE")
    return ticket

@transaction.atomic
def create_journey(branch,browser,request_id,selections,package_id,expected_quote,customer=None,channel="walkin",location_claims=None,special_assistance=False):
    lock_queue_configuration(branch.business_id)
    fingerprint=digest({"selections":selections,"package_id":package_id,"quote":expected_quote,**({"channel":channel} if channel!="walkin" else {}),**({"special_assistance":True} if special_assistance else {})})
    old=CustomerJourney.objects.filter(request_id=request_id).first()
    if old:
        if old.branch_id!=branch.pk or old.browser_session_id!=browser or old.fingerprint!=fingerprint:
            fail("REQUEST_ID_CONFLICT","Request ID already used.")
        return old,False
    if CustomerJourney.objects.filter(branch=branch,browser_session_id=browser,state__in=OPEN).exists():
        fail("ACTIVE_JOURNEY_EXISTS","This browser already has an open journey.")
    if customer and customer.business_id!=branch.business_id:
        raise ValidationError("Invalid verified customer.")
    rows,price=build_quote(branch,selections,package_id,customer,channel,special_assistance)
    if digest(price)!=expected_quote:
        fail("QUOTE_CHANGED","Review the updated quote before joining.")
    from .payments import available as enabled, create_payment
    if price["payment_timing"]=="before" and not enabled():
        fail("PAYMENT_NOT_AVAILABLE","Before-service payment integration is not enabled.")
    j=CustomerJourney.objects.create(business=branch.business,branch=branch,browser_session_id=browser,request_id=request_id,
        fingerprint=fingerprint,price_snapshot=price,customer=customer,admission_channel=channel,special_assistance=special_assistance)
    if channel=="remote":
        from .remote_admission import admit_remote
        admit_remote(j,location_claims,price["remote_policy"])
    if customer and Decimal(price["bonus"])>0:
        from .models import FirstVisitBonusClaim
        FirstVisitBonusClaim.objects.create(journey=j,customer=customer,amount=price["bonus"])
    for index,(offering,staff,amount,duration) in enumerate(rows,1):
        JourneyStage.objects.create(journey=j,position=index,offering=offering,preferred_staff_id=staff,price=amount,duration_minutes=duration)
    if not create_payment(j):
        activate(j.stages.first())
    return j,True

def next_stage(journey):
    return journey.stages.filter(ticket__isnull=True,skipped=False).order_by("position").first()

def on_ticket_terminal(ticket):
    stage=JourneyStage.objects.filter(ticket=ticket).select_related("journey").first()
    if not stage:
        return
    j=stage.journey
    StaffChangeProposal.objects.filter(stage=stage,state="PENDING").update(state="STALE",decided_at=timezone.now())
    j.branch_transfers.filter(state="PENDING").update(state="STALE",decided_at=timezone.now())
    if ticket.status=="COMPLETED":
        from .customer_identity import settle_bonus
        settle_bonus(j,completed=True)
        upcoming=next_stage(j)
        if not upcoming:
            set_state(j,"COMPLETED")
        else:
            try:
                with transaction.atomic():
                    activate(upcoming)
            except APIException as exc:
                # Preserve completed stage even if next admission is temporarily unavailable.
                set_state(j,"BLOCKED",str(exc.get_codes())[:80])
    elif ticket.status in ("CANCELLED","NO_SHOW","EXPIRED","TERMINATED"):
        j.stages.filter(ticket__isnull=True).update(skipped=True)
        set_state(j,"CANCELLED" if ticket.status=="CANCELLED" else "ABANDONED")

def payload(journey, browser=None):
    values,_=policy_for(journey.branch)
    feedback_enabled="features" not in values or "Customer feedback" in values["features"]
    rows=[]
    for stage in journey.stages.select_related("offering__service","ticket","ticket__counter").all():
        t=stage.ticket
        rows.append({"position":stage.position,"branch_service_id":stage.offering_id,"service_name":stage.offering.service.name,
            "status":t.status if t else ("CANCELLED" if stage.skipped else "PENDING"),
            "display_token":t.display_token if t else None,"tracking_token":str(t.tracking_token) if t else None,
            "counter_number":t.counter.number if t and t.counter_id else None,
            "preferred_staff_id":stage.preferred_staff_id,"assigned_staff_id":stage.assigned_staff_id,"routing_mode":stage.routing_mode,
            "price":money(stage.price),"duration_minutes":stage.duration_minutes,
            "reviewed":JourneyReview.objects.filter(stage=stage).exists(),
            "review_available":feedback_enabled and browser==journey.browser_session_id and bool(t and t.status=="COMPLETED"),
            "estimate":position_estimate(t) if t and t.status=="WAITING" else None,
            "staff_change":[{"id":p.pk,"from_staff_id":p.from_staff_id,"to_staff_id":p.to_staff_id,"replacement_name":p.to_staff.user.first_name.strip() or f"Staff {p.to_staff_id}"}
                for p in stage.staff_proposals.filter(state="PENDING")] if browser==journey.browser_session_id else []})
    from .branch_transfers import public_transfers
    from .payments import data as payment_data
    return {"payment":payment_data(journey),"transfer_proposals":public_transfers(journey) if browser==journey.browser_session_id else [],
        "tracking_token":str(journey.tracking_token),"state":journey.state,"blocked_reason":journey.blocked_reason,
        "branch_id":journey.branch_id,"stages":rows,"price_snapshot":journey.price_snapshot,
        "special_assistance":journey.special_assistance,"admission_channel":journey.admission_channel,"arrival_deadline":journey.arrival_deadline.isoformat() if journey.arrival_deadline else None,
        "arrived_at":journey.arrived_at.isoformat() if journey.arrived_at else None,
        "can_manage":browser==journey.browser_session_id}

def browser_owns(journey,browser):
    if browser is None or journey.browser_session_id!=browser:
        raise PermissionDenied("Original browser required.")

def position_estimate(ticket):
    if ticket.status!="WAITING":
        return {"number_ahead":0,"estimated_wait_minutes":None}
    stage=JourneyStage.objects.filter(ticket=ticket).first()
    fixed=(stage.assigned_staff_id or stage.preferred_staff_id) if stage else None
    from .remote_admission import can_call
    if stage and not can_call(stage):
        return {"number_ahead":None,"estimated_wait_minutes":None}
    pairs=candidates(ticket.branch_service,fixed,stage.journey.special_assistance if stage else False)
    if stage and not fixed and stage.routing_mode=="SHARED":
        pairs=[(c,m) for c,m in pairs if CounterProfile.objects.get(counter=c).queue_mode=="SHARED"]
    if not pairs:
        return {"number_ahead":None,"estimated_wait_minutes":None}
    earlier=list(Ticket.objects.filter(branch=ticket.branch,queue_date=ticket.queue_date,status="WAITING")
        .filter(Q(created_at__lt=ticket.created_at)|Q(created_at=ticket.created_at,pk__lt=ticket.pk))
        .select_related("branch_service"))
    estimates=[]
    for counter,member in pairs:
        allowed_ids=set(CounterService.objects.filter(counter=counter,is_active=True).values_list("branch_service_id",flat=True))
        count=0
        minutes=0
        known=True
        occupied=Ticket.objects.filter(counter=counter,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).first()
        if occupied:
            known=False  # no reliable remaining-service time yet
        for other in earlier:
            if other.branch_service_id not in allowed_ids:
                continue
            st=JourneyStage.objects.filter(ticket=other).first()
            if st:
                if st.journey.special_assistance != CounterProfile.objects.get(counter=counter).dedicated:
                    continue
                if not can_call(st):
                    continue
                if not (st.assigned_staff_id or st.preferred_staff_id) and st.routing_mode=="SHARED" and CounterProfile.objects.get(counter=counter).queue_mode!="SHARED":
                    continue
                if (st.assigned_staff_id or st.preferred_staff_id) not in (None,member.pk):
                    continue
                if not any(m.pk==member.pk for m in working_staff(counter,other.branch_service_id)):
                    continue
            if not st and CounterProfile.objects.get(counter=counter).dedicated:
                continue
            duration=st.duration_minutes if st else branch_profile_data(other.branch_service)["effective"]["duration_minutes"]
            if duration is None:
                known=False
            else:
                minutes+=duration
            count+=1
        estimates.append((count,minutes if known else None))
    count=min(x[0] for x in estimates)
    durations=[m for c,m in estimates if c==count and m is not None]
    return {"number_ahead":count,"estimated_wait_minutes":min(durations) if durations else None}
