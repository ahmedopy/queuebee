"""Hosted checkout and authenticated settlement callback."""
import hashlib,hmac,json
from decimal import Decimal,InvalidOperation
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.exceptions import APIException
from .journey_views import PublicJourneyBase,get_journey
from .models import JourneyPayment,PaymentGatewayReceipt
from .services import fail,lock_queue_configuration
from .payments import gateway_enabled,eligible
from .providers import call,https_url,configured

class Checkout(PublicJourneyBase):
    def post(self,request,token):
        if not gateway_enabled(): fail("PAYMENT_NOT_AVAILABLE","Online checkout is not configured.")
        with transaction.atomic():
            j=get_journey(token,request,True)
            p=JourneyPayment.objects.select_for_update().filter(journey=j).first()
            if not p or p.state!="DUE" or not eligible(j,p): fail("PAYMENT_STATE_CONFLICT","No payable balance.")
            p.checkout_started=True
            p.save(update_fields=["checkout_started"])
            payload={"payment_id":str(j.tracking_token),"amount":str(p.amount),"currency":p.currency,
                     "return_url":settings.QUEUEBEE_PUBLIC_ORIGIN.rstrip("/")+"/journey/"+str(j.tracking_token)}
        try:
            result=call("checkout",payload)
            url=result.get("url")
            if not isinstance(url,str) or not https_url(url): raise ValueError()
        except Exception:
            fail("CHECKOUT_UNAVAILABLE","Checkout unavailable. Retry using the same payment.")
        return Response({"url":url})

@csrf_exempt
@require_POST
def webhook(request):
    if not gateway_enabled(): return JsonResponse({"error":"Unavailable"},status=503)
    raw=request.body
    if len(raw)>16384: return JsonResponse({"error":"Invalid payload"},status=400)
    expected=hmac.new(settings.QUEUEBEE_PAYMENT_WEBHOOK_SECRET.encode(),raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,request.headers.get("X-QueueBee-Signature","")):
        return JsonResponse({"error":"Invalid signature"},status=403)
    try:
        d=json.loads(raw)
        event_id=d["event_id"]; tx=d["transaction_id"]; currency=d["currency"]
        amount=Decimal(str(d["amount"]))
        if d["status"] not in ("paid","refunded") or not all(isinstance(v,str) and 0<len(v)<=128 for v in (event_id,tx)) or not isinstance(currency,str) or len(currency)!=3 or not amount.is_finite() or amount<0 or amount>=Decimal("10000000000") or amount!=amount.quantize(Decimal(".01")): raise ValueError()
        p=JourneyPayment.objects.select_related("journey").get(journey__tracking_token=d["payment_id"])
    except (ValueError,TypeError,KeyError,InvalidOperation,ValidationError,JourneyPayment.DoesNotExist):
        return JsonResponse({"error":"Invalid payment event"},status=400)
    try:
        with transaction.atomic():
            lock_queue_configuration(p.journey.business_id)
            p=JourneyPayment.objects.select_for_update().get(pk=p.pk)
            if d["status"]=="refunded":
                r=PaymentGatewayReceipt.objects.select_for_update().filter(payment=p,transaction_id=tx).first()
                if not r or r.amount!=amount or r.currency!=currency or r.refund_state not in ("REQUESTED","REFUNDED"):
                    return JsonResponse({"error":"Refund conflict"},status=409)
                if r.refund_state=="REFUNDED":
                    return JsonResponse({"outcome":"REFUNDED"})
                r.refund_state="REFUNDED";r.refund_event_id=event_id
                r.save(update_fields=["refund_state","refund_event_id"])
                return JsonResponse({"outcome":"REFUNDED"})
            existing=PaymentGatewayReceipt.objects.filter(event_id=event_id).first() or PaymentGatewayReceipt.objects.filter(transaction_id=tx).first()
            if existing:
                if existing.payment_id!=p.pk or existing.transaction_id!=tx or existing.amount!=amount or existing.currency!=currency:
                    return JsonResponse({"error":"Receipt conflict"},status=409)
                return JsonResponse({"outcome":existing.outcome})
            j=p.journey
            outcome="RECORDED" if p.checkout_started and p.state=="DUE" and p.amount==amount and p.currency==currency and eligible(j,p) else "REVIEW_REQUIRED"
            PaymentGatewayReceipt.objects.create(payment=p,event_id=event_id,transaction_id=tx,amount=amount,currency=currency,outcome=outcome)
            if outcome=="RECORDED":
                p.state="RECORDED";p.recorded_at=timezone.now();p.reference="GATEWAY:"+tx[:92];p.save(update_fields=["state","recorded_at","reference"])
                if p.timing=="before":
                    from .journey_domain import activate,next_stage,set_state
                    try:
                        with transaction.atomic(): activate(next_stage(j))
                    except APIException as exc: set_state(j,"BLOCKED",str(exc.get_codes())[:80])
    except IntegrityError:
        return JsonResponse({"error":"Concurrent receipt; retry"},status=409)
    return JsonResponse({"outcome":outcome})


from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from .rbac_access import PrivateQueueMixin,get_queue_scope,require_target_branch
from .appointment_views import manager

class Refund(PrivateQueueMixin,APIView):
    """Explicit full refund only, not an automatic business cancellation policy."""
    def post(self,request,pk):
        if not gateway_enabled() or not configured("refund"):
            fail("REFUND_UNAVAILABLE","The payment provider has no configured refund contract.")
        access,branch=get_queue_scope(request,action="edit");manager(access)
        with transaction.atomic():
            r=get_object_or_404(PaymentGatewayReceipt,payment__journey__business_id=access.business_id,pk=pk)
            require_target_branch(access,branch,r.payment.journey.branch_id)
            lock_queue_configuration(access.business_id)
            r=PaymentGatewayReceipt.objects.select_for_update().get(pk=pk)
            if r.outcome=="RECORDED" and r.payment.journey.state not in ("COMPLETED","CANCELLED","ABANDONED"):
                fail("REFUND_STATE_CONFLICT","Resolve the active visit before refunding its confirmed payment.")
            if r.refund_state=="REFUNDED":return Response({"state":"REFUNDED"})
            r.refund_state="REQUESTED";r.refund_requested_by=request.user
            r.save(update_fields=["refund_state","refund_requested_by"])
            data={"refund_id":str(r.pk),"payment_id":str(r.payment.journey.tracking_token),
                  "transaction_id":r.transaction_id,"amount":str(r.amount),"currency":r.currency}
        try:
            if call("refund",data).get("accepted") is not True:raise ValueError()
        except Exception:
            fail("REFUND_PROVIDER_UNAVAILABLE","Refund confirmation is pending. Retry with the same receipt.")
        return Response({"state":"REQUESTED"})
