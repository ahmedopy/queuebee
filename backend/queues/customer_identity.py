"""Phone verification and first-visit bonus domain.
No OTP or phone number is stored in plaintext. Delivery is disabled unless configured.
"""
import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.module_loading import import_string
from rest_framework.exceptions import APIException
from businesses.configuration_views import snapshot
from .models import VerifiedCustomer, PhoneChallenge, CustomerJourney, FirstVisitBonusClaim
from .services import lock_queue_configuration, fail

def configured():
    sender=getattr(settings,"QUEUEBEE_OTP_SENDER","")
    if sender=="queues.providers.send_otp":
        from .providers import configured as provider_configured
        if not provider_configured("otp"): return False
    return bool(sender and len(getattr(settings, "QUEUEBEE_IDENTITY_KEY", "")) >= 32)

def keyed(*parts):
    return hmac.new(settings.QUEUEBEE_IDENTITY_KEY.encode(), "|".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()

def issue_challenge(business, browser, phone):
    if not configured():
        fail("OTP_UNAVAILABLE", "Phone verification is not configured.")
    now = timezone.now()
    phone_hash = keyed("phone", business.pk, phone)
    with transaction.atomic():
        lock_queue_configuration(business.pk)
        recent = PhoneChallenge.objects.filter(business=business, created_at__gte=now-timedelta(minutes=15))
        if recent.filter(phone_digest=phone_hash).count() >= 3 or recent.filter(browser_session_id=browser).count() >= 5 or recent.count() >= 100:
            fail("OTP_RATE_LIMIT", "Too many requests. Try again later.")
        PhoneChallenge.objects.filter(business=business, browser_session_id=browser, state__in=["PENDING","SENT"]).update(state="REVOKED",code_digest="")
        code = f"{secrets.randbelow(1000000):06d}"
        token = uuid.uuid4()
        challenge = PhoneChallenge.objects.create(business=business, token=token, browser_session_id=browser,
            phone_digest=phone_hash, code_digest=keyed("otp", token, code), expires_at=now+timedelta(minutes=5))
    # No external network call under the business/database mutation lock.
    try:
        sender = import_string(settings.QUEUEBEE_OTP_SENDER)
        kwargs = {"phone": phone, "code": code}
        if settings.QUEUEBEE_OTP_SENDER == "queues.providers.send_otp":
            kwargs["identity_ref"] = phone_hash
        sent = sender(**kwargs)
        if sent is not True:
            raise RuntimeError("Delivery not acknowledged")
    except Exception:
        PhoneChallenge.objects.filter(pk=challenge.pk,state="PENDING").update(state="FAILED", code_digest="")
        fail("OTP_DELIVERY_FAILED", "Verification message could not be sent.")
    if not PhoneChallenge.objects.filter(pk=challenge.pk, state="PENDING").update(state="SENT"):
        fail("OTP_SUPERSEDED", "A newer verification request exists.")
    return token

@transaction.atomic
def verify_challenge(business, browser, token, code):
    if not configured():
        fail("OTP_UNAVAILABLE", "Phone verification is not configured.")
    lock_queue_configuration(business.pk)
    c = PhoneChallenge.objects.select_for_update().filter(business=business, token=token, browser_session_id=browser).first()
    if not c or c.state!="SENT":
        return None
    if c.expires_at<=timezone.now() or c.attempts>=5:
        c.state="EXPIRED"; c.code_digest=""
        c.save(update_fields=["state","code_digest"])
        return None
    c.attempts+=1
    if not hmac.compare_digest(c.code_digest, keyed("otp", c.token, code)):
        if c.attempts>=5:
            c.state="EXPIRED"; c.code_digest=""
        c.save(update_fields=["attempts","state","code_digest"])
        return None
    c.state="USED"; c.code_digest=""
    c.save(update_fields=["attempts","state","code_digest"])
    customer,_=VerifiedCustomer.objects.update_or_create(business=business, phone_digest=c.phone_digest)
    return customer

def remember(request, customer, browser):
    identities = request.session.get("verified_customers", {})
    identities[str(customer.business_id)] = {"id":customer.pk, "browser":str(browser), "until":int((timezone.now()+timedelta(hours=24)).timestamp())}
    request.session["verified_customers"] = identities

def current_customer(request, business_id, browser):
    if not configured() or browser is None:
        return None
    entry = request.session.get("verified_customers", {}).get(str(business_id), {})
    if entry.get("browser")!=str(browser) or entry.get("until",0)<=timezone.now().timestamp():
        return None
    return VerifiedCustomer.objects.filter(pk=entry.get("id"),business_id=business_id).first()

def completed_visits(customer):
    return customer.journeys.filter(stages__ticket__status="COMPLETED").distinct().count()

def bonus_amount(customer, branch, rows, subtotal, discount, package_id):
    if not customer or customer.business_id!=branch.business_id:
        return Decimal(0)
    policy = snapshot(branch.business_id)[1].get("first_time_bonus", {})
    if not policy.get("enabled") or completed_visits(customer):
        return Decimal(0)
    if FirstVisitBonusClaim.objects.filter(customer=customer,state__in=["RESERVED","REDEEMED"]).exists():
        return Decimal(0)
    from .services import today_dhaka
    day=str(today_dhaka())
    if (policy.get("valid_from") and day<policy["valid_from"]) or (policy.get("valid_until") and day>policy["valid_until"]):
        return Decimal(0)
    if branch.pk not in policy["branch_ids"] or (package_id and not policy["stacking"]):
        return Decimal(0)
    if subtotal<Decimal(policy["minimum"]):
        return Decimal(0)
    eligible=sum((price for offering,_,price,_ in rows if offering.service_id in policy["service_ids"]),Decimal(0))
    if not eligible or not subtotal:
        return Decimal(0)
    # When stacking is explicitly enabled, prorate the package discount across eligible items.
    net=(eligible*(subtotal-discount)/subtotal).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
    value=Decimal(policy["value"])
    amount=value if policy["type"]=="fixed" else (net*value/100).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
    return max(Decimal(0),min(amount,net,subtotal-discount))

def settle_bonus(journey, completed=False):
    claims=FirstVisitBonusClaim.objects.filter(journey=journey,state="RESERVED")
    if completed:
        claims.update(state="REDEEMED")
    elif journey.state not in ("ACTIVE","BLOCKED"):
        claims.update(state="RELEASED")
