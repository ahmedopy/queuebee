"""Authorized manual payment recording only. No gateway claims or simulated charges."""
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import JourneyPayment,CustomerJourney
from .services import fail,lock_queue_configuration

def enabled():
    return getattr(settings,"QUEUEBEE_ENABLE_MANUAL_PAYMENTS",False)

def gateway_enabled():
    from .providers import configured,https_url
    return configured("checkout") and https_url(settings.QUEUEBEE_PUBLIC_ORIGIN) and len(settings.QUEUEBEE_PAYMENT_WEBHOOK_SECRET)>=32

def available():
    return enabled() or gateway_enabled()

def eligible(j,p):
    return (j.state=="COMPLETED" if p.timing=="after" else j.state=="BLOCKED" and j.blocked_reason=="PAYMENT_REQUIRED") and not (j.admission_channel=="remote" and not j.arrived_at and j.arrival_deadline and j.arrival_deadline<=timezone.now())

def create_payment(j):
    timing=j.price_snapshot.get("payment_timing")
    if timing not in ("before","after"):
        return False
    if timing=="before" and not available():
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
        "checkout_available":gateway_enabled() and p.state=="DUE" and eligible(j,p),
        "recordable":enabled() and not p.checkout_started and p.state=="DUE" and eligible(j,p),
        "reconciliation_required":p.gateway_receipts.filter(outcome="REVIEW_REQUIRED").exclude(refund_state="REFUNDED").exists(),
        "refund_state":(p.gateway_receipts.filter(outcome="RECORDED").values_list("refund_state",flat=True).first() or "")} if p else None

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
    if p.checkout_started: fail("CHECKOUT_PENDING","Reconcile the online checkout before manual recording.")
    if not eligible(j,p): fail("PAYMENT_STATE_CONFLICT","Journey is not awaiting payment.")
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
