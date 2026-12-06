"""Celery Beat must run separately: celery -A backend beat -l info"""
from datetime import timedelta
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from .models import Ticket
from .services import add_event, today_dhaka


def _expire_tickets(*, target_status, filters):
    count = 0
    # Keep transactions small; reruns are safe because status is checked inside lock.
    ids = list(Ticket.objects.filter(**filters).order_by("id").values_list("id", flat=True)[:500])
    for id in ids:
        with transaction.atomic():
            ticket = Ticket.objects.select_for_update().get(pk=id)
            if ticket.status not in (Ticket.Status.CALLED, Ticket.Status.WAITING):
                continue
            if target_status == Ticket.Status.NO_SHOW and (ticket.status != Ticket.Status.CALLED or
                ticket.called_at is None or ticket.called_at > timezone.now() - timedelta(minutes=5)):
                continue
            if target_status == Ticket.Status.EXPIRED and ticket.queue_date >= today_dhaka():
                continue
            prior = ticket.status
            ticket.status = target_status
            ticket.closed_at = timezone.now()
            ticket.save(update_fields=["status", "closed_at"])
            add_event(ticket, prior, target_status, reason="AUTO_" + target_status)
            count += 1
    return count


@shared_task(name="queues.tasks.expire_called_tickets")
def expire_called_tickets():
    return _expire_tickets(target_status=Ticket.Status.NO_SHOW,
        filters={"status": Ticket.Status.CALLED, "called_at__lte": timezone.now() - timedelta(minutes=5)})


@shared_task(name="queues.tasks.expire_previous_day_tickets")
def expire_previous_day_tickets():
    return _expire_tickets(target_status=Ticket.Status.EXPIRED,
        filters={"status__in": (Ticket.Status.WAITING, Ticket.Status.CALLED),
                 "queue_date__lt": today_dhaka()})
