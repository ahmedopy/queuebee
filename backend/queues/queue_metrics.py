from collections import Counter as Counts
from businesses.models import StaffShift
from django.utils import timezone
from .models import Ticket,JourneyStage
from .services import today_dhaka

def managed_queue_counts(business_id,branch_id):
    waiting=Ticket.objects.filter(business_id=business_id,branch_id=branch_id,queue_date=today_dhaka(),status="WAITING")
    stages=list(JourneyStage.objects.filter(ticket__in=waiting).select_related("journey"))
    shared=Counts();staff=Counts();counter=Counts()
    remote=0
    now=timezone.now()
    for stage in stages:
        if stage.journey.admission_channel=="remote" and stage.journey.arrived_at is None:
            remote+=1
            continue
        fixed=stage.assigned_staff_id or stage.preferred_staff_id
        if fixed:
            staff[fixed]+=1
            assignments=list(StaffShift.objects.filter(membership_id=fixed,counter__branch_id=branch_id,
                state="WORKING",starts_at__lte=now,ends_at__gt=now).values_list("counter_id",flat=True)[:2])
            if len(assignments)==1:
                counter[assignments[0]]+=1
        else:
            shared[stage.offering_id]+=1
    return {"unique_branch_waiting":waiting.count(),"legacy_waiting":waiting.count()-len(stages),
        "remote_awaiting_arrival":remote,
        "shared_by_offering":dict(shared),"assigned_by_staff":dict(staff),"assigned_by_counter":dict(counter)}
