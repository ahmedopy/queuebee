"""
Protect waiting customers from losing their final
eligible counter during configuration changes.
"""

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from businesses.models import Counter, CounterService
from queues.models import Ticket

from queues.services import (
    eligible_counter_mappings,
    lock_queue_configuration,
    fail,
)


def waiting_tickets(business_id):
    """
    Existing waiting customers must remain serviceable.

    Do not filter by service/offering active status:
    disabling new admissions must not strand existing
    waiting customers.
    """

    return Ticket.objects.filter(
        business_id=business_id,
        status__in=(Ticket.Status.WAITING, Ticket.Status.HOLD),
    )


def eligible_mapping_exists(business_id):

    return Exists(
        eligible_counter_mappings(
            branch_id=OuterRef("branch_id"),
            business_id=business_id,
        ).filter(
            branch_service_id=OuterRef(
                "branch_service_id"
            ),
        ).exclude(counter__counterprofile__dedicated=True)
    )


def serviceable_waiting_offerings(business_id):
    """
    Record offerings whose waiting customers currently
    have at least one valid eligible counter.

    Pre-existing orphaned queues must not prevent
    unrelated configuration changes or recovery.
    """

    return ProtectedOfferings(
        waiting_tickets(business_id)
        .filter(
            eligible_mapping_exists(business_id)
        )
        .values_list(
            "branch_service_id",
            flat=True,
        )
        .distinct(),
        protected_reservations(business_id),
    )


class ProtectedOfferings(set):
    def __init__(self, offerings, reservations):
        super().__init__(offerings)
        self.reservations = reservations


def protected_reservations(business_id):
    from queues.appointments import reservations
    from django.utils import timezone
    return set(reservations().filter(appointment__branch__business_id=business_id, ends_at__gt=timezone.now(),
        shift__counter__is_active=True).filter(Exists(CounterService.objects.filter(
        counter_id=OuterRef("shift__counter_id"), branch_service_id=OuterRef("offering_id"), is_active=True)))
        .values_list("pk", flat=True))


def ensure_waiting_customers_protected(
    business_id,
    previously_serviceable,
):
    """
    Reject a change if a previously serviceable waiting
    queue has lost every valid eligible counter.

    Raising a conflict inside the surrounding atomic
    transaction rolls the configuration change back.
    """

    before_reservations = getattr(previously_serviceable, "reservations", set())
    if before_reservations - protected_reservations(business_id):
        fail("RESERVED_CAPACITY_PROTECTED", "Resolve affected appointment reservations before changing this counter or mapping.")
    if not previously_serviceable:
        return

    stranded = (
        waiting_tickets(business_id)
        .filter(
            branch_service_id__in=(
                previously_serviceable
            )
        )
        .filter(
            ~eligible_mapping_exists(business_id)
        )
    )

    if stranded.exists():
        fail(
            "WAITING_CUSTOMERS_PROTECTED",
            "Customers are still waiting for this service. "
            "Complete their tickets or configure another "
            "active eligible counter before removing "
            "this assignment.",
        )


class ProtectedCounterConfigurationMixin:
    """
    Wrap the existing update/delete implementations.

    Original serializers, permissions, scope validation,
    subscription checks and occupied-counter protection
    remain authoritative.
    """

    def _protected_business_id(self):

        instance = self.get_object()

        if isinstance(instance, Counter):
            return instance.business_id

        if isinstance(instance, CounterService):
            return instance.counter.business_id

        raise RuntimeError(
            "Unsupported protected configuration model."
        )


    @transaction.atomic
    def update(self, request, *args, **kwargs):

        business_id = self._protected_business_id()

        lock_queue_configuration(business_id)

        before = serviceable_waiting_offerings(
            business_id
        )

        # DRF re-fetches the object and runs the
        # original serializer and permission checks.

        response = super().update(
            request,
            *args,
            **kwargs,
        )

        if 200 <= response.status_code < 300:

            ensure_waiting_customers_protected(
                business_id,
                before,
            )

        return response


    @transaction.atomic
    def destroy(self, request, *args, **kwargs):

        business_id = self._protected_business_id()

        lock_queue_configuration(business_id)

        before = serviceable_waiting_offerings(
            business_id
        )

        response = super().destroy(
            request,
            *args,
            **kwargs,
        )

        if 200 <= response.status_code < 300:

            ensure_waiting_customers_protected(
                business_id,
                before,
            )

        return response
