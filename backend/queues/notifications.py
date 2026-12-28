"""Consent-based external notification outbox with provider idempotency keys."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import NotificationDelivery,NotificationPreference,JourneyStage
from .providers import configured,call

def preference(customer):
    return bool(customer and NotificationPreference.objects.filter(customer=customer,enabled=True).exists())

def enqueue(customer,event_key,kind,details):
    if customer and preference(customer) and configured("notification"):
        NotificationDelivery.objects.get_or_create(event_key=event_key,defaults={
            "customer":customer,"payload":{"kind":kind,**details}})

def ticket_event(event):
    stage=JourneyStage.objects.select_related("journey__customer").filter(ticket=event.ticket).first()
    if stage:
        enqueue(stage.journey.customer,f"ticket-{event.pk}",event.to_status,
                {"journey_token":str(stage.journey.tracking_token),"display_token":event.ticket.display_token})

def appointment_event(event):
    a=event.appointment
    enqueue(a.customer,f"appointment-{event.pk}",event.kind,
            {"appointment_token":str(a.token),"starts_at":a.starts_at.isoformat(),"revision":a.revision})

def deliver():
    if not configured("notification"): return 0
    now=timezone.now()
    ids=list(NotificationDelivery.objects.filter(state__in=["PENDING","SENDING"],next_attempt__lte=now).order_by("pk").values_list("pk",flat=True)[:100])
    count=0
    for pk in ids:
        with transaction.atomic():
            row=NotificationDelivery.objects.select_for_update().select_related("customer").get(pk=pk)
            if row.state not in ("PENDING","SENDING") or row.next_attempt>timezone.now(): continue
            if not preference(row.customer):
                row.state="CANCELLED";row.save(update_fields=["state"]);continue
            if row.attempts>=8:
                row.state="FAILED";row.save(update_fields=["state"]);continue
            row.state="SENDING";row.attempts+=1
            row.next_attempt=timezone.now()+timedelta(minutes=max(2, min(60,2**row.attempts)))
            row.save(update_fields=["state","attempts","next_attempt"])
            attempt=row.attempts
        try:
            result=call("notification",{"event_id":row.event_key,"identity_ref":row.customer.phone_digest,**row.payload})
            receipt=result.get("receipt")
            if result.get("accepted") is not True or not isinstance(receipt,str) or not receipt or len(receipt)>128: raise ValueError()
        except Exception:
            NotificationDelivery.objects.filter(pk=pk,attempts=attempt,state="SENDING").update(state="PENDING" if attempt<8 else "FAILED")
        else:
            NotificationDelivery.objects.filter(pk=pk,attempts=attempt,state="SENDING").update(state="ACCEPTED",receipt=receipt)
            count+=1
    return count
