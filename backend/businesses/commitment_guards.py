"""Shared guards for individual and bulk configuration changes.

Call under the business-level transaction lock, before changing active state.
"""
from queues.models import CustomerJourney, JourneyStage, Ticket
from queues.services import fail
from .models import Branch, Service, BranchService, Counter, StaffShift


def assert_deactivation_allowed(record):
    from queues.appointments import reservations
    from .operational_views import reserved

    if isinstance(record, Branch):
        if Ticket.objects.filter(branch=record, status__in=Ticket.ACTIVE_STATUSES).exists():
            fail("BRANCH_BUSY", "Finish the active queue before deactivating this branch.")
        if CustomerJourney.objects.filter(branch=record, state__in=["ACTIVE", "BLOCKED"]).exists():
            fail("JOURNEY_RESERVED", "Resolve active and blocked journeys before deactivating this branch.")
        if reservations().filter(appointment__branch=record).exists():
            fail("BRANCH_RESERVED", "Resolve current and future appointments before deactivation.")
        if reserved(StaffShift.objects.filter(counter__branch=record)).exists():
            fail("BRANCH_SHIFT_RESERVED", "Resolve scheduled and active shifts before deactivation.")
    elif isinstance(record, Counter):
        if Ticket.objects.filter(counter=record,status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists():
            fail("COUNTER_BUSY", "Occupied counters cannot be deactivated.")
        if reserved(StaffShift.objects.filter(counter=record)).exists() or reservations().filter(shift__counter=record).exists():
            fail("COUNTER_RESERVED", "Resolve active shifts and reservations before deactivation.")
    elif isinstance(record, (Service, BranchService)):
        field = "offering__service" if isinstance(record, Service) else "offering"
        if reservations().filter(**{field: record}).exists():
            fail("SERVICE_RESERVED", "Resolve appointment reservations before deactivation.")
        if JourneyStage.objects.filter(**{field: record}, journey__state__in=["ACTIVE","BLOCKED"],
                ticket__isnull=True, skipped=False).exists():
            fail("JOURNEY_STAGE_RESERVED", "Resolve future stages of active journeys before deactivation.")
