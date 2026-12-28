"""Celery Beat must run separately: celery -A backend beat -l info"""
from datetime import timedelta
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from .models import Ticket
from .services import add_event, today_dhaka, lock_queue_configuration


def _expire_tickets(*, target_status, filters):
    count = 0
    # Keep transactions small; reruns are safe because status is checked inside lock.
    if target_status == Ticket.Status.NO_SHOW:
        # Select only due tickets, so long configured timeouts cannot starve
        # shorter timeouts. Read policy once per offering, then recheck locked.
        from .journey_domain import policy_for
        policy_cache = {}
        now = timezone.now()
        ids = []
        for t in Ticket.objects.filter(**filters).select_related(
                "branch_service__branch", "branch_service__service").order_by("called_at", "pk").iterator(chunk_size=200):
            if t.branch_service_id not in policy_cache:
                policy_cache[t.branch_service_id] = policy_for(t.branch_service.branch, t.branch_service)[1].get("timeout", 5)
            if (now - t.called_at).total_seconds() >= policy_cache[t.branch_service_id] * 60:
                ids.append(t.pk)
                if len(ids) == 500:
                    break
    else:
        ids = list(Ticket.objects.filter(**filters).order_by("id").values_list("id", flat=True)[:500])
    for id in ids:
        with transaction.atomic():
            lock_queue_configuration(Ticket.objects.values_list("business_id",flat=True).get(pk=id))
            ticket = Ticket.objects.select_for_update().get(pk=id)
            if ticket.status not in (Ticket.Status.CALLED, Ticket.Status.WAITING, Ticket.Status.HOLD):
                continue
            if target_status == Ticket.Status.NO_SHOW:
                from .journey_domain import policy_for
                minutes = policy_for(ticket.branch, ticket.branch_service)[1].get("timeout", 5)
                if (ticket.status != Ticket.Status.CALLED or ticket.called_at is None or
                        (timezone.now() - ticket.called_at).total_seconds() < minutes * 60):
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
        filters={"status": Ticket.Status.CALLED, "called_at__lte": timezone.now() - timedelta(minutes=1)})


@shared_task(name="queues.tasks.expire_previous_day_tickets")
def expire_previous_day_tickets():
    return _expire_tickets(target_status=Ticket.Status.EXPIRED,
        filters={"status__in": (Ticket.Status.WAITING, Ticket.Status.CALLED, Ticket.Status.HOLD),
                 "queue_date__lt": today_dhaka()})


@shared_task(name="queues.tasks.expire_remote_arrivals")
def expire_remote_arrivals():
    from .remote_admission import expire_remote
    return expire_remote()


@shared_task(name="queues.tasks.expire_appointment_reservations")
def expire_appointment_reservations():
    from .appointments import expire_reservations
    return expire_reservations()


@shared_task(name="queues.tasks.appointment_reminders")
def appointment_reminders():
    from .appointments import reminder_events
    return reminder_events()

@shared_task(name="queues.tasks.deliver_notifications")
def deliver_notifications():
    from .notifications import deliver
    return deliver()
