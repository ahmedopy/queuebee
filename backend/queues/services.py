import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from businesses.models import BranchService, Counter, CounterService
from .models import Ticket, TicketEvent, QueueDay

DHAKA_TZ = ZoneInfo("Asia/Dhaka")


def today_dhaka():
    return timezone.localdate(timezone=DHAKA_TZ)


class QueueConflict(APIException):
    status_code = 409
    default_detail = "Queue action conflicts with the current state."
    default_code = "QUEUE_CONFLICT"


def fail(code, detail):
    raise type(code, (QueueConflict,), {"default_code": code, "default_detail": detail})()


def invalidate_queue(business_id):
    transaction.on_commit(lambda: cache.set(f"queuebee:summary:{business_id}:version", uuid.uuid4().hex, 86400))


def add_event(ticket, prev, nxt, *, actor=None, reason="STATUS_CHANGED", detail=""):
    event = TicketEvent.objects.create(
        ticket=ticket,
        actor=actor,
        from_status=prev,
        to_status=nxt,
        reason=reason,
        detail=detail,
    )
    from .notifications import ticket_event
    ticket_event(event)
    invalidate_queue(ticket.business_id)
    if nxt in ("COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED", "TERMINATED"):
        from .journey_domain import on_ticket_terminal
        on_ticket_terminal(ticket)


def ensure_browser(request):
    token = request.session.get("queuebee_browser_uuid")
    if not token:
        token = str(uuid.uuid4())
        request.session["queuebee_browser_uuid"] = token
    return uuid.UUID(token)


def lock_queue_configuration(business_id):
    """
    Serialize queue admission and configuration changes
    for the same business.

    Must be called inside transaction.atomic().

    PostgreSQL: business row lock.
    SQLite: requires IMMEDIATE write transactions.
    """
    from businesses.models import Business

    return (
        Business.objects
        .select_for_update()
        .only("pk")
        .get(pk=business_id)
    )


def eligible_counter_mappings(
    *,
    branch_id,
    business_id,
):
    """
    Return active mappings to active counters in the
    same business and branch.

    A temporarily closed counter remains eligible.
    Opening/closing counters is an operational state,
    not a service configuration state.
    """

    return CounterService.objects.filter(
        is_active=True,
        counter__is_active=True,
        counter__branch_id=branch_id,
        counter__business_id=business_id,
        branch_service__branch_id=branch_id,
        branch_service__service__business_id=business_id,
    )


@transaction.atomic
def join_queue(
    *,
    business,
    branch,
    branch_service_id,
    browser_id,
    request_id,
    journey_id=None,
):
    # Serialize admission with eligibility changes.
    lock_queue_configuration(business.pk)

    # Safely handle a retried request.
    existing = Ticket.objects.filter(request_id=request_id).first()

    if existing:
        if (
            existing.business_id == business.id
            and existing.branch_id == branch.id
            and existing.branch_service_id == branch_service_id
            and existing.browser_session_id == browser_id
        ):
            return existing, False

        fail(
            "REQUEST_ID_CONFLICT",
            "This request ID has already been used.",
        )

    from .models import CustomerJourney
    if CustomerJourney.objects.filter(branch_id=branch.pk, browser_session_id=browser_id, state__in=("ACTIVE", "BLOCKED")).exclude(pk=journey_id).exists():
        fail("ACTIVE_JOURNEY_EXISTS", "This browser already has an active journey.")

    # Re-read branch under the same business lock as lifecycle writes.
    from businesses.models import Branch
    from businesses.setup_domain import admission_allowed
    branch = Branch.objects.get(pk=branch.pk)
    # Validate branch ownership and availability.
    if branch.business_id != business.id or not branch.is_active:
        raise ValidationError({"branch": "Invalid or inactive branch."})

    if not admission_allowed(branch):
        fail("BRANCH_NOT_ACCEPTING", "This branch is not accepting new tickets.")

    try:
        offering = (
            BranchService.objects
            .select_for_update()
            .select_related("service")
            .get(
                pk=branch_service_id,
                branch_id=branch.id,
                branch__business_id=business.id,
            )
        )
    except BranchService.DoesNotExist:
        raise ValidationError({
            "branch_service_id": "Invalid service for this branch."
        })

    if not offering.is_active or not offering.service.is_active:
        fail(
            "SERVICE_INACTIVE",
            "This service is not accepting new tickets.",
        )

    # Apply the configured admission policy to legacy joins as well.
    # Managed stages already run their own admission/appointment checks.
    if journey_id is None:
        from businesses.models import OfferingResourceRequirement
        if OfferingResourceRequirement.objects.filter(offering=offering).exists():
            fail("MANAGED_JOURNEY_REQUIRED", "This service requires a managed resource assignment.")
        from .journey_domain import admission_policy_conflict
        conflict = admission_policy_conflict(offering)
        if conflict:
            fail(*conflict)

    # Do not issue a new ticket unless at least one
    # active counter is configured to serve the offering.
    #
    # This validation deliberately runs after the
    # existing request_id retry check, preserving
    # idempotent ticket recovery.

    special_assistance = bool(journey_id and CustomerJourney.objects.filter(pk=journey_id,business=business,branch=branch,browser_session_id=browser_id,special_assistance=True).exists())
    mappings = eligible_counter_mappings(
        branch_id=branch.id,
        business_id=business.id,
    ).filter(
        branch_service_id=offering.id,
    )
    has_eligible_counter = (mappings.filter(counter__counterprofile__dedicated=True) if special_assistance else mappings.exclude(counter__counterprofile__dedicated=True)).exists()

    if not has_eligible_counter:
        fail(
            "SERVICE_UNAVAILABLE",
            "This service is temporarily unavailable. "
            "Please choose another service or ask reception.",
        )

    current_day = today_dhaka()

    # One active ticket per browser per branch per day.
    previous = Ticket.objects.filter(
        branch=branch,
        queue_date=current_day,
        browser_session_id=browser_id,
        status__in=Ticket.ACTIVE_STATUSES,
    ).exists()

    if previous:
        fail(
            "ACTIVE_TICKET_EXISTS",
            "This browser already has an active ticket in this branch today.",
        )

    # BranchService is already locked by select_for_update().
    # Join and Close must use the same lock order.
    initial_number = (
        offering.last_issued_number
        if offering.last_issued_date == current_day
        else 0
    )

    queue_day, _ = QueueDay.objects.select_for_update().get_or_create(
        branch_service=offering,
        local_date=current_day,
        defaults={"last_number": initial_number},
    )

    if queue_day.status == QueueDay.Status.CLOSED:
        fail(
            "QUEUE_DAY_CLOSED",
            "This queue day is closed. New tickets are not allowed.",
        )

    next_number = max(queue_day.last_number, initial_number) + 1

    offering.last_issued_date = current_day
    offering.last_issued_number = next_number
    offering.save(update_fields=["last_issued_date", "last_issued_number"])

    queue_day.last_number = next_number
    queue_day.save(update_fields=["last_number"])

    ticket = Ticket.objects.create(
        business=business,
        branch=branch,
        service=offering.service,
        branch_service=offering,
        queue_date=current_day,
        number=offering.last_issued_number,
        prefix_snapshot=offering.token_prefix,
        browser_session_id=browser_id,
        request_id=request_id,
    )

    add_event(
        ticket,
        None,
        Ticket.Status.WAITING,
        reason="JOINED",
    )

    return ticket, True


@transaction.atomic
def call_next(counter, actor, *, ticket_id=None, specific_reason=None):
    lock_queue_configuration(counter.business_id)
    counter = (
        Counter.objects
        .select_for_update()
        .select_related("branch")
        .get(pk=counter.pk)
    )

    if (
        not counter.is_active
        or not counter.is_open
        or not counter.branch.is_active
    ):
        fail(
            "COUNTER_CLOSED",
            "Counter and branch must be active and open.",
        )

    if Ticket.objects.filter(
        counter=counter,
        status__in=Ticket.COUNTER_OCCUPIED_STATUSES,
    ).exists():
        fail(
            "COUNTER_BUSY",
            "This counter is occupied.",
        )

    eligible_services = CounterService.objects.filter(
        counter=counter,
        is_active=True,
        branch_service__branch_id=counter.branch_id,
        branch_service__service__business_id=counter.business_id,
    ).values_list("branch_service_id", flat=True)

    waiting = (
        Ticket.objects
        .select_for_update()
        .filter(
            business_id=counter.business_id,
            branch_id=counter.branch_id,
            branch_service_id__in=eligible_services,
            service__business_id=counter.business_id,
            service_id=F('branch_service__service_id'),
            queue_date=today_dhaka(),
            status=Ticket.Status.WAITING,
        )
        .order_by("created_at", "id")
    )

    if ticket_id is not None:
        if not specific_reason:
            raise ValidationError("Specific calling requires a reason.")
        waiting=waiting.filter(pk=ticket_id)
    from .journey_domain import select_operator
    from .models import JourneyStage
    ticket = None
    assigned = None
    for candidate in waiting.iterator(chunk_size=100):
        allowed, member = select_operator(counter, candidate, actor)
        from .appointments import protects_call
        if allowed and not protects_call(counter,candidate,member):
            ticket, assigned = candidate, member
            break

    if ticket is None:
        fail(
            "QUEUE_EMPTY",
            "No eligible waiting tickets for this counter.",
        )

    ticket.status = Ticket.Status.CALLED
    ticket.counter = counter
    ticket.called_at = timezone.now()
    ticket.save(update_fields=["status", "counter", "called_at"])

    if assigned is not None:
        JourneyStage.objects.filter(ticket=ticket).update(assigned_staff=assigned)

    add_event(
        ticket,
        Ticket.Status.WAITING,
        Ticket.Status.CALLED,
        actor=actor,
        reason="SPECIFIC_CALL" if ticket_id is not None else "CALLED",
        detail=specific_reason or "",
    )

    return ticket


@transaction.atomic
def transition_ticket(ticket_id, next_status, *, actor=None, browser_id=None):
    lock_queue_configuration(Ticket.objects.values_list("business_id", flat=True).get(pk=ticket_id))
    ticket = Ticket.objects.select_for_update(of=("self",)).select_related("counter").get(pk=ticket_id)
    paths = {
        Ticket.Status.WAITING: (Ticket.Status.CANCELLED,),
        Ticket.Status.CALLED: (Ticket.Status.SERVING, Ticket.Status.NO_SHOW),
        Ticket.Status.SERVING: (Ticket.Status.COMPLETED,),
    }
    if next_status not in paths.get(ticket.status, ()):
        fail("INVALID_TRANSITION", f"Cannot change {ticket.status} to {next_status}.")
    if next_status == Ticket.Status.CANCELLED and ticket.browser_session_id != browser_id:
        raise PermissionDenied("Only the original browser can cancel this ticket.")
    if next_status == Ticket.Status.CANCELLED:
        from .models import JourneyPayment
        if JourneyPayment.objects.filter(journey__stages__ticket=ticket, state="RECORDED", amount__gt=0).exists():
            fail("PAYMENT_REVIEW_REQUIRED", "A recorded payment requires authorized reconciliation before cancellation.")
    if next_status in (Ticket.Status.SERVING, Ticket.Status.COMPLETED, Ticket.Status.NO_SHOW):
        from .journey_domain import assert_stage_operator
        assert_stage_operator(ticket, actor, starting=next_status == Ticket.Status.SERVING)
    if next_status == Ticket.Status.SERVING and ticket.called_at:
        from .journey_domain import policy_for
        minutes = policy_for(ticket.branch, ticket.branch_service)[1].get("timeout", 5)
        if ticket.called_at + timedelta(minutes=minutes) <= timezone.now():
            fail("CALL_TIMED_OUT", "The call has timed out; it must be marked no-show.")
    if next_status == Ticket.Status.SERVING:
        from .appointments import protects_call
        from .models import JourneyStage
        stage=JourneyStage.objects.filter(ticket=ticket).select_related("assigned_staff").first()
        if ticket.counter_id and protects_call(ticket.counter,ticket,stage.assigned_staff if stage else None):
            fail("RESERVED_CAPACITY","The reserved interval conflicts with starting this service now.")
    before = ticket.status
    now = timezone.now()
    ticket.status = next_status
    changed = ["status"]
    if next_status == Ticket.Status.SERVING:
        ticket.started_at = now
        changed.append("started_at")
    elif next_status == Ticket.Status.COMPLETED:
        ticket.completed_at = now
        changed.append("completed_at")
    else:
        ticket.closed_at = now
        changed.append("closed_at")
    ticket.save(update_fields=changed)
    add_event(ticket, before, next_status, actor=actor, reason=next_status)
    return ticket



def ticket_ahead(ticket):
    if ticket.status != Ticket.Status.WAITING:
        return 0

    from .models import JourneyStage
    special=JourneyStage.objects.filter(ticket=ticket,journey__special_assistance=True).exists()
    queue=Ticket.objects.filter(journey_stage__journey__special_assistance=True) if special else Ticket.objects.exclude(journey_stage__journey__special_assistance=True)
    return (
        queue
        .filter(
            business_id=ticket.business_id,
            branch_id=ticket.branch_id,
            queue_date=ticket.queue_date,
            status=Ticket.Status.WAITING,
        )
        .filter(
            Q(created_at__lt=ticket.created_at)
            | (
                Q(created_at=ticket.created_at)
                & Q(pk__lt=ticket.pk)
            )
        )
        .count()
    )
