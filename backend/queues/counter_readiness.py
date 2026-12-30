"""
Counter-level queue readiness for authorized operators.

This module is read-only.
The call-next transaction remains authoritative.
"""

from functools import wraps
from collections import defaultdict

from django.db.models import Count

from rest_framework.exceptions import ValidationError

from businesses.models import Counter, CounterProfile
from queues.models import Ticket

from queues.services import (
    eligible_counter_mappings,
    today_dhaka,
)


def get_counter_readiness(*, business_id, branch_id, actor=None):

    counters = list(
        Counter.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
        ).values(
            "id",
            "is_active",
            "is_open",
            "branch__is_active",
        )
    )

    mappings = eligible_counter_mappings(
        branch_id=branch_id,
        business_id=business_id,
    ).values(
        "counter_id",
        "branch_service_id",
        "branch_service__service__name",
    )

    offering_ids = defaultdict(set)
    service_names = defaultdict(set)

    for mapping in mappings:

        counter_id = mapping["counter_id"]

        offering_ids[counter_id].add(
            mapping["branch_service_id"]
        )

        service_names[counter_id].add(
            mapping["branch_service__service__name"]
        )

    waiting_counts = dict(
        Ticket.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
            queue_date=today_dhaka(),
            status=Ticket.Status.WAITING,
        )
        .values("branch_service_id")
        .annotate(total=Count("id"))
        .values_list(
            "branch_service_id",
            "total",
        )
    )

    occupied_counters = set(
        Ticket.objects.filter(
            business_id=business_id,
            branch_id=branch_id,
            status__in=(
                Ticket.COUNTER_OCCUPIED_STATUSES
            ),
            counter_id__isnull=False,
        ).values_list(
            "counter_id",
            flat=True,
        )
    )

    from django.conf import settings
    managed = getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False)
    managed_waiting = []
    counter_objects = {}
    if managed:
        from .models import JourneyStage
        managed_waiting = list(Ticket.objects.filter(business_id=business_id,branch_id=branch_id,
            queue_date=today_dhaka(),status="WAITING",journey_stage__isnull=False).select_related("branch_service"))
        counter_objects = {c.pk:c for c in Counter.objects.filter(business_id=business_id,branch_id=branch_id).select_related("branch")}

    dedicated_ids=set(CounterProfile.objects.filter(counter_id__in=[c["id"] for c in counters],dedicated=True).values_list("counter_id",flat=True))
    result = {}

    for counter in counters:

        counter_id = counter["id"]

        assigned = offering_ids[counter_id]

        waiting = sum(
            waiting_counts.get(offering_id, 0)
            for offering_id in assigned
        )

        if counter_id in dedicated_ids:
            waiting=0
            if managed:
                from .journey_domain import routing_operator
                waiting=sum(routing_operator(counter_objects[counter_id],t,actor,enforce_actor=actor is not None)[0] for t in managed_waiting if t.branch_service_id in assigned)
        elif managed and managed_waiting:
            from .journey_domain import routing_operator
            relevant=[t for t in managed_waiting if t.branch_service_id in assigned]
            waiting -= len(relevant)
            waiting += sum(routing_operator(counter_objects[counter_id],t,actor,enforce_actor=actor is not None)[0] for t in relevant)
        occupied = counter_id in occupied_counters

        active = (
            counter["is_active"]
            and counter["branch__is_active"]
        )

        opened = counter["is_open"]

        if not active:

            state = "INACTIVE"

        elif occupied:

            state = "BUSY"

        elif not opened:

            state = "CLOSED"

        elif not assigned:

            state = "UNCONFIGURED"

        elif waiting == 0:

            state = "NO_ELIGIBLE_TICKETS"

        else:

            state = "READY"

        result[str(counter_id)] = {
            "counter_id": counter_id,
            "state": state,
            "eligible_waiting_count": waiting,
            "has_eligible_mapping": bool(assigned),
            "eligible_services": sorted(
                service_names[counter_id]
            ),
            "occupied": occupied,
            "can_call_next": state == "READY",
        }

    return result


def with_counter_readiness(original_get):
    """
    Extend the existing QueueSummary response.

    Existing authentication, RBAC and branch scope
    checks run before any readiness data is calculated.
    """

    @wraps(original_get)
    def wrapped(self, request, *args, **kwargs):

        response = original_get(
            self,
            request,
            *args,
            **kwargs,
        )

        if response.status_code != 200:
            return response

        if (
            request.query_params.get(
                "counter_readiness"
            ) != "1"
        ):
            return response

        requested_branch = request.query_params.get(
            "branch"
        )

        requested_business = request.query_params.get(
            "business"
        )

        # Only use the scope returned by the
        # authorized QueueSummary implementation.
        # Never trust request parameters alone.

        business_id = response.data.get(
            "business_id"
        )

        branch_id = response.data.get(
            "branch_id"
        )

        if (
            business_id is None
            or branch_id is None
            or requested_branch is None
            or str(branch_id) != requested_branch
            or (
                requested_business is not None
                and str(business_id)
                != requested_business
            )
        ):
            raise ValidationError(
                "A verified branch scope is required "
                "for counter readiness."
            )

        response.data["counter_readiness"] = (
            get_counter_readiness(
                business_id=business_id,
                branch_id=branch_id,
                actor=request.user,
            )
        )

        response["Cache-Control"] = (
            "private, no-store"
        )

        return response

    return wrapped
