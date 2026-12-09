"""Authorized manual payment recording only. No gateway claims or simulated charges."""
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import JourneyPayment,CustomerJourney
from .services import fail,lock_queue_configuration

def enabled():
    return getattr(settings,"QUEUEBEE_ENABLE_MANUAL_PAYMENTS",False)

def create_payment(j):
    timing=j.price_snapshot.get("payment_timing")
    if timing not in ("before","after"):
        return False
    if timing=="before" and not enabled():
        fail("PAYMENT_NOT_AVAILABLE","Before-service payment integration is not enabled.")
    p,_=JourneyPayment.objects.get_or_create(journey=j,defaults={
        "amount":Decimal(j.price_snapshot["total"]),"currency":j.price_snapshot["currency"],"timing":timing})
    if p.amount==0:
        p.state="RECORDED";p.recorded_at=timezone.now();p.reference="ZERO_TOTAL";p.save(update_fields=["state","recorded_at","reference"])
    if timing=="before" and p.state!="RECORDED":
        j.state="BLOCKED";j.blocked_reason="PAYMENT_REQUIRED";j.save(update_fields=["state","blocked_reason","updated_at"])
        return True
    return False

def data(j):
    p=JourneyPayment.objects.filter(journey=j).first()
    return {"amount":str(p.amount),"currency":p.currency,"timing":p.timing,"state":p.state,
        "recordable":enabled() and (j.state=="COMPLETED" if p.timing=="after" else j.state=="BLOCKED" and j.blocked_reason=="PAYMENT_REQUIRED")} if p else None

@transaction.atomic
def record(j,actor,d):
    if not enabled(): fail("PAYMENT_NOT_AVAILABLE","Manual recording is disabled.")
    lock_queue_configuration(j.business_id)
    j=CustomerJourney.objects.select_for_update().get(pk=j.pk)
    p=JourneyPayment.objects.select_for_update().filter(journey=j).first()
    if not p: fail("PAYMENT_UNAVAILABLE","No confirmed payment requirement.")
    if p.state=="RECORDED":
        if p.request_id==d["request_id"] and p.amount==d["amount"] and p.reference==d["reference"]:
            return p
        fail("PAYMENT_ALREADY_RECORDED","Payment is already recorded.")
    if JourneyPayment.objects.filter(request_id=d["request_id"]).exists(): fail("REQUEST_ID_CONFLICT","Payment request identifier already used.")
    if p.amount!=d["amount"]: fail("PAYMENT_AMOUNT_MISMATCH","Amount must match the confirmed total.")
    if p.timing=="before" and not (j.state=="BLOCKED" and j.blocked_reason=="PAYMENT_REQUIRED"):
        fail("PAYMENT_STATE_CONFLICT","Journey is not awaiting payment.")
    if p.timing=="after" and j.state!="COMPLETED":
        fail("PAYMENT_STATE_CONFLICT","Complete the visit before recording after-service payment.")
    p.state="RECORDED";p.recorded_at=timezone.now();p.recorded_by=actor;p.reference=d["reference"];p.request_id=d["request_id"];p.save()
    # Record receipt independently of current operational availability; retry stage admission if needed.
    if p.timing=="before":
        from .journey_domain import activate,next_stage,set_state
        from rest_framework.exceptions import APIException
        try:
            with transaction.atomic():
                activate(next_stage(j))
        except APIException as exc:
            set_state(j,"BLOCKED",str(exc.get_codes())[:80])
    return p
