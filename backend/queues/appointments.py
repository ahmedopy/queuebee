"""Reservation planning and hybrid capacity protection.
All writes use the existing business-level queue lock. No ticket before check-in.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.conf import settings
from rest_framework.exceptions import ValidationError, PermissionDenied
from businesses.models import (StaffShift, StaffQualification, CounterProfile, CounterService,
    BranchLifecycle, ServicePackage)
from businesses.setup_domain import admission_allowed
from businesses.catalog_views import branch_profile_data
from .models import Appointment, AppointmentStage, AppointmentPolicy, AppointmentEvent, CustomerJourney, JourneyStage, Ticket
from .services import fail, lock_queue_configuration, today_dhaka
from .journey_domain import policy_for, member_allowed, get_offering, money, digest, activate, check_admission

LIVE_STATES = ("RESERVED","CHECKED_IN")

def policy(branch,existing=False):
    p=AppointmentPolicy.objects.filter(branch=branch).first()
    vals,_=policy_for(branch)
    if not existing:
        from businesses.entitlements import require_feature
        require_feature(branch.business,"appointments")
    if not p or not p.enabled or not getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False) or (not existing and "features" in vals and "Appointments" not in vals["features"]):
        fail("APPOINTMENTS_DISABLED","Appointments are not enabled for this branch.")
    return p

def event(a,kind,actor=None,details=None):
    row=AppointmentEvent.objects.create(appointment=a,kind=kind,actor=actor,details=details or {})
    from .notifications import appointment_event
    appointment_event(row)

def schedule_fits(offering,start,end):
    branch=offering.branch
    if not branch.is_active or not offering.is_active or not offering.service.is_active:
        return False
    from businesses.setup_domain import schedule_window
    return schedule_window(branch,at=start,finish=end,offering=offering) is None

def reservations():
    return AppointmentStage.objects.filter(appointment__state__in=LIVE_STATES).exclude(
        appointment__journey__state__in=["COMPLETED","CANCELLED","ABANDONED"]).exclude(
        journey_stage__ticket__status__in=["COMPLETED","CANCELLED","NO_SHOW","EXPIRED","TERMINATED"])

def special_appointment_staff(offering):
    """Advisory roster of qualified dedicated-counter staff within the booking horizon."""
    branch=offering.branch
    p=policy(branch)
    if not admission_allowed(branch) or not offering.is_active or not offering.service.is_active:
        return []
    profile=branch_profile_data(offering)["effective"]
    if not profile["duration_minutes"] or profile["price"] is None:
        return []
    now=timezone.now()
    earliest=now+timedelta(minutes=p.lead_minutes)
    latest=now+timedelta(days=p.horizon_days)
    duration=timedelta(minutes=profile["duration_minutes"])
    shifts=StaffShift.objects.filter(
        counter__branch=branch,counter__business=branch.business,counter__is_active=True,
        counter__counterprofile__dedicated=True,
        counter__counter_services__branch_service=offering,counter__counter_services__is_active=True,
        membership__business=branch.business,membership__is_active=True,membership__user__is_active=True,
        state__in=["SCHEDULED","WORKING"],starts_at__lte=latest,ends_at__gte=earliest+duration,
    ).select_related("counter__branch","membership__user","membership__role_config").distinct().order_by("membership_id","pk")
    from businesses.service_resources import resources_match
    members={}
    for shift in shifts:
        member=shift.membership
        if member.pk in members or max(earliest,shift.starts_at)+duration>shift.ends_at or not member_allowed(member,branch):
            continue
        if not StaffQualification.objects.filter(membership=member,offering=offering,is_active=True).exists():
            continue
        if resources_match(shift.counter,offering.pk,list(shift.resources.all())):
            members[member.pk]=member
    # Exact slot, schedule, staff, resource and reservation checks remain in planned_slots.
    return list(members.values())


def planned_slots(branch,selections,start,package_id=None,exclude=None,special_assistance=False):
    if exclude is not None:
        special_assistance=exclude.special_assistance
    p=policy(branch,existing=exclude is not None)
    now=timezone.now()
    if start<now+timedelta(minutes=p.lead_minutes) or start>now+timedelta(days=p.horizon_days):
        fail("BOOKING_WINDOW","Choose a time within the booking window.")
    tz=ZoneInfo(policy_for(branch)[1].get("timezone") or "Asia/Dhaka")
    local=timezone.localtime(start,tz)
    if (local.hour*60+local.minute)%p.slot_minutes or local.second or local.microsecond:
        fail("SLOT_ALIGNMENT","Choose a configured slot boundary.")
    if not admission_allowed(branch):
        fail("BRANCH_UNAVAILABLE","Branch is not accepting reservations.")
    if len({x["branch_service_id"] for x in selections})!=len(selections):
        raise ValidationError("Select each service only once.")
    vals,_=policy_for(branch)
    rows=[]; cursor=start; subtotal=Decimal(0)
    for choice in selections:
        o=get_offering(branch,choice["branch_service_id"])
        profile=branch_profile_data(o)["effective"]
        duration=profile["duration_minutes"]
        if not duration or profile["price"] is None:
            fail("SERVICE_UNCONFIGURED","Price and duration required for every reservation stage.")
        end=cursor+timedelta(minutes=duration)
        if not schedule_fits(o,cursor,end):
            fail("OUTSIDE_SCHEDULE","A selected service is outside its operating schedule.")
        if choice.get("preferred_staff_id") and "features" in vals and "Preferred staff" not in vals["features"]:
            fail("FEATURE_DISABLED","Preferred staff selection is disabled.")
        shifts=StaffShift.objects.filter(counter__branch=branch,counter__business=branch.business,
            membership__business=branch.business,counter__is_active=True,
            starts_at__lte=cursor,ends_at__gte=end,state__in=["SCHEDULED","WORKING"],
            counter__counter_services__branch_service=o,counter__counter_services__is_active=True
        ).select_related("counter__branch","membership__user","membership__role_config").distinct().order_by("membership_id","pk")
        if choice.get("preferred_staff_id"):
            shifts=shifts.filter(membership_id=choice["preferred_staff_id"])
        chosen=None
        for shift in shifts:
            member=shift.membership
            if not member_allowed(member,branch) or not StaffQualification.objects.filter(membership=member,offering=o,is_active=True).exists():
                continue
            cp=CounterProfile.objects.filter(counter=shift.counter,dedicated=special_assistance).first()
            if not cp: continue
            resources=list(shift.resources.all())
            from businesses.service_resources import resources_match
            if not resources_match(shift.counter, o.pk, resources): continue
            exclusive=[r.pk for r in resources if r.exclusive]
            conflicts=reservations().filter(appointment__branch__business=branch.business,starts_at__lt=end,ends_at__gt=cursor)
            if exclude: conflicts=conflicts.exclude(appointment=exclude)
            if conflicts.filter(Q(shift__counter=shift.counter)|Q(shift__membership=member)|Q(resources__pk__in=exclusive)).exists(): continue
            if Ticket.objects.filter(counter=shift.counter,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists() and cursor<=now+timedelta(minutes=duration):
                continue
            chosen=(shift,resources);break
        if not chosen:
            fail("SLOT_UNAVAILABLE","No compatible unreserved staff, counter and resources for the selected interval.")
        amount=Decimal(profile["price"])
        subtotal+=amount
        rows.append((o,chosen[0],chosen[1],cursor,end,amount))
        cursor=end
    discount=Decimal(0)
    if package_id:
        if exclude is None:
            from businesses.entitlements import require_feature
            require_feature(branch.business,"packages")
        if exclude is None and "features" in vals and "Packages & offers" not in vals["features"]:
            fail("FEATURE_DISABLED","Packages are disabled.")
        pack=ServicePackage.objects.filter(pk=package_id,business=branch.business,branches=branch,is_active=True).first()
        day=local.date()
        if not pack or (pack.valid_from and pack.valid_from>day) or (pack.valid_until and pack.valid_until<day) or set(pack.services.values_list("pk",flat=True))!={r[0].service_id for r in rows}:
            fail("PACKAGE_UNAVAILABLE","Package does not match the selected services and date.")
        discount=pack.discount_value if pack.discount_type=="fixed" else (subtotal*pack.discount_value/100).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
        if discount>subtotal: fail("DISCOUNT_EXCEEDS_TOTAL","Invalid package discount.")
    from .payments import available as enabled
    if vals.get("payment")=="before" and not enabled():
        fail("PAYMENT_NOT_AVAILABLE","Before-service payment is unavailable.")
    price={"currency":"BDT","subtotal":money(subtotal),"discount":money(discount),"bonus":"0.00",
        "total":money(subtotal-discount),"package_id":package_id,"payment_timing":vals.get("payment"),
        "stages":[{"branch_service_id":r[0].pk,"price":money(r[5]),"duration_minutes":int((r[4]-r[3]).total_seconds()/60)} for r in rows]}
    # Assignment and slot are part of the quoted contract.
    plan={"price_snapshot":price,"stages":[{"branch_service_id":r[0].pk,"staff_id":r[1].membership_id,
        "starts_at":r[3].isoformat(),"ends_at":r[4].isoformat(),"counter_id":r[1].counter_id} for r in rows]}
    if special_assistance:
        plan["special_assistance"]=True
    return p,rows,plan

def reservation_quote_hash(plan, rows):
    # Include allocated resources in the confirmation contract without exposing
    # internal equipment identifiers in the public advisory quote.
    allocations=[{"shift":r[1].pk,"resources":sorted(resource.pk for resource in r[2])} for r in rows]
    return digest({"plan":plan,"allocations":allocations})

def payload(a):
    return {"id":a.pk,"token":str(a.token),"branch_id":a.branch_id,"state":a.state,"special_assistance":a.special_assistance,
        "starts_at":a.starts_at.isoformat(),"ends_at":a.ends_at.isoformat(),"revision":a.revision,
        "price_snapshot":a.price_snapshot,"journey_token":str(a.journey.tracking_token) if a.journey_id else None,
        "stages":[{"position":r.position,"branch_service_id":r.offering_id,"service":r.offering.service.name,
        "staff_id":r.shift.membership_id,"starts_at":r.starts_at.isoformat(),"ends_at":r.ends_at.isoformat()} for r in a.stages.select_related("offering__service","shift")]}

def write_stages(a,rows):
    for i,(o,shift,resources,start,end,amount) in enumerate(rows,1):
        stage=AppointmentStage.objects.create(appointment=a,position=i,offering=o,shift=shift,starts_at=start,ends_at=end,price=amount)
        stage.resources.set(resources)

@transaction.atomic
def reserve(branch,browser,customer,d):
    lock_queue_configuration(branch.business_id)
    from businesses.models import Branch
    branch=Branch.objects.select_related("business").get(pk=branch.pk)
    if customer.business_id != branch.business_id:
        raise PermissionDenied("Customer identity is outside this business.")
    fingerprint=digest({k:v for k,v in d.items() if k!="special_assistance" or v})
    old=Appointment.objects.filter(request_id=d["request_id"]).first()
    if old:
        if old.browser_session_id!=browser or old.customer_id!=customer.pk or old.branch_id!=branch.pk or old.fingerprint!=fingerprint:
            fail("REQUEST_ID_CONFLICT","Request identifier already used.")
        return old,False
    p,rows,plan=planned_slots(branch,d["selections"],d["starts_at"],d.get("package_id"),special_assistance=d.get("special_assistance",False))
    if reservation_quote_hash(plan,rows)!=d["quote_hash"]: fail("QUOTE_CHANGED","Review the updated reservation quote.")
    if Appointment.objects.filter(customer=customer,state="RESERVED",starts_at__lt=rows[-1][4],ends_at__gt=rows[0][3]).exists():
        fail("CUSTOMER_OVERLAP","You already have a reservation during this interval.")
    a=Appointment.objects.create(branch=branch,customer=customer,browser_session_id=browser,request_id=d["request_id"],
        fingerprint=fingerprint,special_assistance=d.get("special_assistance",False),starts_at=rows[0][3],ends_at=rows[-1][4],late_minutes=p.late_minutes,price_snapshot=plan["price_snapshot"])
    write_stages(a,rows);event(a,"RESERVED")
    return a,True

@transaction.atomic
def reschedule(a,d):
    lock_queue_configuration(a.branch.business_id)
    a=Appointment.objects.select_for_update().get(pk=a.pk)
    if a.state!="RESERVED" or a.revision!=d["revision"] or a.starts_at<=timezone.now():
        fail("STALE_APPOINTMENT","Reservation changed or has already started.")
    p,rows,plan=planned_slots(a.branch,d["selections"],d["starts_at"],d.get("package_id"),exclude=a)
    if digest(plan)!=d["quote_hash"]: fail("QUOTE_CHANGED","Review the updated reservation quote.")
    if Appointment.objects.filter(customer=a.customer,state="RESERVED",starts_at__lt=rows[-1][4],ends_at__gt=rows[0][3]).exclude(pk=a.pk).exists():
        fail("CUSTOMER_OVERLAP","You already have another reservation.")
    before={k:v for k,v in payload(a).items() if k not in ("token","journey_token")}
    a.stages.all().delete()
    a.starts_at=rows[0][3];a.ends_at=rows[-1][4];a.price_snapshot=plan["price_snapshot"];a.late_minutes=p.late_minutes;a.revision+=1
    a.save();write_stages(a,rows);event(a,"RESCHEDULED",details={"previous":before,"revision":a.revision})
    return a

@transaction.atomic
def check_in(a):
    lock_queue_configuration(a.branch.business_id)
    a=Appointment.objects.select_for_update().get(pk=a.pk)
    if a.state=="CHECKED_IN": return a
    now=timezone.now()
    # No early admission: protect walk-ins until the booked interval begins.
    if a.state!="RESERVED" or not a.starts_at<=now<=a.starts_at+timedelta(minutes=a.late_minutes) or now>=a.stages.first().ends_at:
        fail("CHECKIN_WINDOW","Check in at the reserved start, within its late-arrival window.")
    policy(a.branch,existing=True)
    if CustomerJourney.objects.filter(branch=a.branch,browser_session_id=a.browser_session_id,state__in=["ACTIVE","BLOCKED"]).exists():
        fail("ACTIVE_JOURNEY_EXISTS","An active journey already exists.")
    rows=list(a.stages.select_related("offering__branch","shift__membership","shift__counter"))
    for r in rows:
        if not schedule_fits(r.offering,r.starts_at,r.ends_at) or r.shift.state not in ("SCHEDULED","WORKING") or not member_allowed(r.shift.membership,a.branch):
            fail("RESERVATION_CONFLICT","Reserved staff or service is no longer available.")
        if not StaffQualification.objects.filter(membership=r.shift.membership,offering=r.offering,is_active=True).exists():
            fail("RESERVATION_CONFLICT","Reserved qualification is unavailable.")
        from businesses.service_resources import resources_match
        if not resources_match(r.shift.counter, r.offering_id, list(r.shift.resources.all())):
            fail("RESERVATION_CONFLICT","Reserved resources are no longer available.")
        if not CounterProfile.objects.filter(counter=r.shift.counter,dedicated=a.special_assistance).exists():
            fail("RESERVATION_CONFLICT","Reserved counter routing category has changed.")
        if not CounterService.objects.filter(counter=r.shift.counter,branch_service=r.offering,is_active=True).exists():
            fail("RESERVATION_CONFLICT","Reserved counter is no longer compatible.")
    from .payments import create_payment
    import uuid
    j=CustomerJourney.objects.create(business=a.branch.business,branch=a.branch,browser_session_id=a.browser_session_id,
        request_id=uuid.uuid4(),fingerprint=digest({"appointment":a.pk}),customer=a.customer,price_snapshot=a.price_snapshot,special_assistance=a.special_assistance)
    for r in rows:
        st=JourneyStage.objects.create(journey=j,position=r.position,offering=r.offering,preferred_staff=r.shift.membership,
            assigned_staff=r.shift.membership,price=r.price,duration_minutes=int((r.ends_at-r.starts_at).total_seconds()/60))
        r.journey_stage=st;r.save(update_fields=["journey_stage"])
    a.journey=j;a.state="CHECKED_IN";a.revision+=1;a.save()
    waiting=create_payment(j)
    if not waiting:
        activate(j.stages.first())
    event(a,"CHECKED_IN")
    return a

def protects_call(counter,ticket,member=None):
    now=timezone.now()
    # If duration is unknown, do not start work against a known upcoming reservation today.
    qs=reservations().filter(appointment__branch__business_id=counter.business_id,ends_at__gt=now)
    cp=CounterProfile.objects.filter(counter=counter).first()
    resource_ids=set(cp.resources.filter(exclusive=True).values_list("pk",flat=True)) if cp else set()
    from businesses.models import OperationalResource
    from businesses.service_resources import required_ids
    resource_ids.update(OperationalResource.objects.filter(pk__in=required_ids(counter,ticket.branch_service_id),exclusive=True).values_list("pk",flat=True))
    if member:
        resource_ids.update(StaffShift.objects.filter(counter=counter,membership=member,state="WORKING",resources__exclusive=True).values_list("resources__pk",flat=True))
    qs=qs.filter(Q(shift__counter=counter)|Q(shift__membership=member) if member else Q(shift__counter=counter))
    if resource_ids:
        qs=reservations().filter(appointment__branch__business_id=counter.business_id,ends_at__gt=now).filter(
            Q(pk__in=qs.values("pk"))|Q(resources__pk__in=resource_ids))
    st=JourneyStage.objects.filter(ticket=ticket).first()
    if st:
        own=AppointmentStage.objects.filter(journey_stage=st).first()
        if own:
            if counter.pk!=own.shift.counter_id or member is None or member.pk!=own.shift.membership_id or now<own.starts_at:
                return True
            qs=qs.exclude(pk=own.pk)
    duration=st.duration_minutes if st else branch_profile_data(ticket.branch_service)["effective"]["duration_minutes"]
    end=now+timedelta(minutes=duration) if duration else now+timedelta(days=1)
    return qs.filter(starts_at__lt=end).exists()

def expire_reservations():
    count=0
    for a in Appointment.objects.filter(state="RESERVED",starts_at__lt=timezone.now()).order_by("starts_at")[:500]:
        with transaction.atomic():
            lock_queue_configuration(a.branch.business_id)
            a.refresh_from_db()
            if a.state=="RESERVED" and a.starts_at+timedelta(minutes=a.late_minutes)<timezone.now():
                a.state="NO_SHOW";a.revision+=1;a.save(update_fields=["state","revision"]);event(a,"NO_SHOW");count+=1
    return count


def reminder_events():
    now=timezone.now()
    count=0
    from django.db.models import Exists,OuterRef
    prior=AppointmentEvent.objects.filter(appointment_id=OuterRef("pk"),kind="REMINDER",details__revision=OuterRef("revision"))
    ids=list(Appointment.objects.filter(state="RESERVED",starts_at__gt=now,starts_at__lte=now+timedelta(minutes=30))
        .filter(~Exists(prior)).order_by("starts_at").values_list("pk",flat=True)[:500])
    for pk in ids:
        with transaction.atomic():
            a=Appointment.objects.get(pk=pk)
            lock_queue_configuration(a.branch.business_id)
            a.refresh_from_db()
            if a.state=="RESERVED" and now<a.starts_at<=now+timedelta(minutes=30) and not a.events.filter(kind="REMINDER",details__revision=a.revision).exists():
                event(a,"REMINDER",details={"revision":a.revision});count+=1
    return count
