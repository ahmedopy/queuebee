"""Branch-scoped operational configuration. Legacy queue semantics remain unchanged.

All mutations lock the existing Business row; the same lock protects cross-branch
staff scheduling. Direct ORM/admin writes are outside this API contract.
"""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from accounts.models import Membership
from accounts.permissions import (resolve_access, require_branch, require_permission,
                                  require_owner, resolve_member_access)
from queues.models import Ticket
from .catalog_views import Input, parsed, paginated
from .configuration_views import ConfigurationView, StaleConfiguration
from .models import (Business, Branch, BranchService, Counter, CounterService,
    OperationalRevision, StaffQualification, OperationalResource, CounterProfile,
    StaffShift, OperationalAudit)
from .services import require_active_subscription

ACTIVE = (StaffShift.State.SCHEDULED, StaffShift.State.WORKING, StaffShift.State.BREAK)
ON_DUTY = (StaffShift.State.WORKING, StaffShift.State.BREAK)

class Revision(Input):
    revision = serializers.IntegerField(min_value=0)

class SkillInput(Revision):
    offering_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=100)

class ResourceInput(Revision):
    name = serializers.CharField(max_length=100)
    kind = serializers.ChoiceField(choices=("ROOM", "EQUIPMENT"))
    exclusive = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)

class CounterInput(Revision):
    kind = serializers.ChoiceField(choices=("PHYSICAL", "VIRTUAL"))
    queue_mode = serializers.ChoiceField(choices=("SHARED", "INDEPENDENT"))
    dedicated = serializers.BooleanField()
    resource_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=100)

class ShiftItem(Input):
    membership_id = serializers.IntegerField(min_value=1)
    counter_id = serializers.IntegerField(min_value=1)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()

class ShiftBatch(Revision):
    shifts = ShiftItem(many=True, allow_empty=False, max_length=50)

class ShiftAction(Revision):
    action = serializers.ChoiceField(choices=("CHECK_IN", "BREAK", "RESUME", "CHECK_OUT", "CANCEL"))


def fail(message):
    raise ValidationError(message)

def access_branch(request, branch_id, page="counters", action="view", owner=False):
    access = resolve_access(request)
    require_permission(access, page, action)
    require_branch(access, branch_id)
    if owner:
        require_owner(access)
    return access, get_object_or_404(Branch, pk=branch_id, business_id=access.business_id)

def lock(request, branch_id, revision, page="counters", owner=False, own_transition=False):
    if revision is None:
        fail("Revision is required.")
    access, branch = access_branch(request, branch_id, page, "edit", owner)
    business = Business.objects.select_for_update().get(pk=access.business_id)
    access, branch = access_branch(request, branch_id, page, "edit", owner)
    if access.role_code == "STAFF" and not own_transition:
        raise PermissionDenied("Staff cannot change operational configuration or schedules.")
    require_active_subscription(business)
    if not own_transition:
        from .entitlements import require_feature
        require_feature(business,"resources")
    row, _ = OperationalRevision.objects.get_or_create(branch=branch)
    if row.revision != revision:
        raise StaleConfiguration()
    return branch, row

def version(branch):
    return OperationalRevision.objects.filter(branch=branch).values_list("revision", flat=True).first() or 0

def record(request, row, operation, before, after):
    row.revision += 1
    row.save(update_fields=["revision"])
    OperationalAudit.objects.create(branch=row.branch, actor=request.user, revision=row.revision,
                                    operation=operation, before=before, after=after)
    return Response({"revision": row.revision, "result": after, "routing_enforced": False})

def member_for(branch, pk):
    member = get_object_or_404(Membership.objects.select_related("user", "business", "role_config"),
                               pk=pk, business_id=branch.business_id)
    if not member.is_active or not member.user.is_active:
        fail("Staff membership is inactive.")
    scope = resolve_member_access(member)
    if not scope.all_branches and branch.pk not in (scope.branch_ids or ()):
        fail("Staff member is not assigned to this branch.")
    return member

def counter_for(branch, pk):
    return get_object_or_404(Counter, pk=pk, branch=branch, business_id=branch.business_id)

def distinct(ids):
    if len(ids) != len(set(ids)):
        fail("Duplicate IDs are not allowed.")
    return set(ids)

def active_offerings(counter):
    return set(CounterService.objects.filter(counter=counter, is_active=True,
        branch_service__branch_id=counter.branch_id, branch_service__is_active=True,
        branch_service__service__business_id=counter.business_id,
        branch_service__service__is_active=True).values_list("branch_service_id", flat=True))

def skills(member, branch):
    return set(StaffQualification.objects.filter(membership=member, offering__branch=branch,
        is_active=True, offering__is_active=True, offering__service__is_active=True,
        offering__service__business_id=branch.business_id).values_list("offering_id", flat=True))

def resource_data(row):
    return {"id": row.pk, "name": row.name, "kind": row.kind,
            "exclusive": row.exclusive, "is_active": row.is_active}

def profile_data(counter):
    row = CounterProfile.objects.filter(counter=counter).first()
    return {"counter_id": counter.pk, "configured": row is not None,
            "kind": row.kind if row else None, "queue_mode": row.queue_mode if row else None,
            "dedicated": row.dedicated if row else None,
            "resource_ids": list(row.resources.filter(branch_id=counter.branch_id).order_by("pk").values_list("pk", flat=True)) if row else []}

def shift_data(row):
    return {"id": row.pk, "membership_id": row.membership_id, "counter_id": row.counter_id,
            "starts_at": row.starts_at.isoformat(), "ends_at": row.ends_at.isoformat(),
            "state": row.state, "resource_ids": list(row.resources.order_by("pk").values_list("pk", flat=True)),
            "checked_in_at": row.checked_in_at.isoformat() if row.checked_in_at else None,
            "checked_out_at": row.checked_out_at.isoformat() if row.checked_out_at else None}

def busy(counter):
    return Ticket.objects.filter(counter=counter, status__in=Ticket.COUNTER_OCCUPIED_STATUSES).exists()

def reserved(qs):
    return qs.filter(Q(state__in=ON_DUTY) | Q(state=StaffShift.State.SCHEDULED, ends_at__gt=timezone.now()))

def resources_for(counter):
    return list(OperationalResource.objects.filter(counterresource__profile__counter=counter).order_by("pk"))

def usable(counter, member):
    if not counter.is_active or not counter.branch.is_active:
        fail("Counter or branch inactive.")
    if not CounterProfile.objects.filter(counter=counter).exists():
        fail("Configure the counter profile before assigning shifts.")
    if not active_offerings(counter) & skills(member, counter.branch):
        fail("Staff has no active qualification matching the counter.")
    from .service_resources import requirements_for_shift
    resources = requirements_for_shift(counter, active_offerings(counter) & skills(member, counter.branch))
    if any(not r.is_active or r.branch_id != counter.branch_id for r in resources):
        fail("Required resource is inactive or outside this branch.")
    return resources

def check_overlap(member, counter, resources, start, end, exclude=None):
    # An unfinished actual shift blocks overlapping future shifts even if its planned end passed.
    qs = StaffShift.objects.filter(counter__business_id=counter.business_id, state__in=ACTIVE)
    if exclude:
        qs = qs.exclude(pk=exclude)
    overlap = qs.filter(starts_at__lt=end).filter(Q(ends_at__gt=start) | Q(state__in=ON_DUTY, ends_at__lte=timezone.now()))
    if overlap.filter(Q(membership=member) | Q(counter=counter)).exists():
        fail("Staff or counter schedule overlaps an existing shift.")
    exclusive = [r.pk for r in resources if r.exclusive]
    if overlap.filter(resources__pk__in=exclusive).exists():
        fail("Exclusive resource schedule overlaps an existing shift.")

class Overview(ConfigurationView):
    def get(self, request, branch_id):
        _, branch = access_branch(request, branch_id)
        return Response({"branch_id": branch.pk, "revision": version(branch),
                         "routing_enforced": False})

class Skills(ConfigurationView):
    def get(self, request, branch_id, pk):
        _, branch = access_branch(request, branch_id, "team")
        member = member_for(branch, pk)
        ids = StaffQualification.objects.filter(membership=member, offering__branch=branch,
              offering__service__business_id=branch.business_id, is_active=True).order_by("offering_id").values_list("offering_id", flat=True)
        return Response({"membership_id": pk, "offering_ids": list(ids), "revision": version(branch)})

    @transaction.atomic
    def patch(self, request, branch_id, pk):
        data = parsed(SkillInput, request)
        branch, rev = lock(request, branch_id, data["revision"], "team", owner=True)
        member = member_for(branch, pk)
        ids = distinct(data["offering_ids"])
        valid = BranchService.objects.filter(branch=branch, service__business_id=branch.business_id,
                  service__is_active=True, is_active=True, pk__in=ids)
        if valid.count() != len(ids):
            fail("Choose active offerings in this branch.")
        from queues.appointments import reservations
        if reservations().filter(appointment__branch=branch,shift__membership=member).exclude(offering_id__in=ids).exists():
            fail("Qualification change would invalidate an appointment reservation.")
        for shift in reserved(StaffShift.objects.filter(membership=member, counter__branch=branch)).select_related("counter"):
            if not active_offerings(shift.counter) & ids:
                fail("Qualification change would invalidate an existing shift.")
            from .service_resources import requirements_for_shift
            required = {r.pk for r in requirements_for_shift(shift.counter, active_offerings(shift.counter) & ids)}
            if not required <= set(shift.resources.values_list("pk",flat=True)):
                fail("Reschedule the shift with required service resources first.")
        before = list(StaffQualification.objects.filter(membership=member, offering__branch=branch,
            is_active=True).order_by("offering_id").values_list("offering_id", flat=True))
        StaffQualification.objects.filter(membership=member, offering__branch=branch).exclude(offering_id__in=ids).update(is_active=False)
        for offering_id in sorted(ids):
            StaffQualification.objects.update_or_create(membership=member, offering_id=offering_id, defaults={"is_active": True})
        return record(request, rev, "SKILLS", {"membership_id": pk, "offering_ids": before},
                      {"membership_id": pk, "offering_ids": sorted(ids)})

class ResourceList(ConfigurationView):
    def get(self, request, branch_id):
        _, branch = access_branch(request, branch_id)
        return paginated(self, request, OperationalResource.objects.filter(branch=branch).order_by("pk"), resource_data)

    @transaction.atomic
    def post(self, request, branch_id):
        data = parsed(ResourceInput, request)
        branch, rev = lock(request, branch_id, data.pop("revision"))
        if OperationalResource.objects.filter(branch=branch, name__iexact=data["name"]).exists():
            fail("Resource name already exists.")
        row = OperationalResource.objects.create(branch=branch, **data)
        response = record(request, rev, "RESOURCE_CREATE", {}, resource_data(row))
        response.status_code = 201
        return response

class ResourceDetail(ConfigurationView):
    def get(self, request, branch_id, pk):
        _, branch = access_branch(request, branch_id)
        return Response(resource_data(get_object_or_404(OperationalResource, branch=branch, pk=pk)))

    @transaction.atomic
    def patch(self, request, branch_id, pk):
        data = parsed(ResourceInput, request, partial=True)
        branch, rev = lock(request, branch_id, data.pop("revision", None))
        row = get_object_or_404(OperationalResource, branch=branch, pk=pk)
        before = resource_data(row)
        if "name" in data and OperationalResource.objects.filter(branch=branch, name__iexact=data["name"]).exclude(pk=pk).exists():
            fail("Resource name already exists.")
        if (data.get("is_active") is False or ("exclusive" in data and data["exclusive"] != row.exclusive)) and reserved(StaffShift.objects.filter(resources=row)).exists():
            fail("Resource is reserved by a current or upcoming shift.")
        if data.get("is_active") is False:
            from .models import OfferingResourceRequirement
            if OfferingResourceRequirement.objects.filter(resource=row,offering__is_active=True,
                    offering__service__is_active=True).exists():
                fail("Remove active service requirements before deactivating this resource.")
        for key, value in data.items():
            setattr(row, key, value)
        row.save()
        return record(request, rev, "RESOURCE_EDIT", before, resource_data(row))

class CounterConfiguration(ConfigurationView):
    def get(self, request, branch_id, pk):
        _, branch = access_branch(request, branch_id)
        return Response({**profile_data(counter_for(branch, pk)), "revision": version(branch)})

    @transaction.atomic
    def patch(self, request, branch_id, pk):
        data = parsed(CounterInput, request)
        branch, rev = lock(request, branch_id, data.pop("revision"))
        counter = counter_for(branch, pk)
        ids = distinct(data.pop("resource_ids"))
        if OperationalResource.objects.filter(branch=branch, is_active=True, pk__in=ids).count() != len(ids):
            fail("Choose active resources in this branch.")
        if busy(counter) or reserved(StaffShift.objects.filter(counter=counter)).exists():
            fail("Counter has an active ticket or reserved shift.")
        from .queue_protection import serviceable_waiting_offerings, ensure_waiting_customers_protected
        protected = serviceable_waiting_offerings(branch.business_id)
        before = profile_data(counter)
        row, _ = CounterProfile.objects.update_or_create(counter=counter, defaults=data)
        row.resources.set(sorted(ids))
        ensure_waiting_customers_protected(branch.business_id, protected)
        return record(request, rev, "COUNTER_PROFILE", before, profile_data(counter))

class Shifts(ConfigurationView):
    def get(self, request, branch_id):
        access, branch = access_branch(request, branch_id)
        qs = StaffShift.objects.filter(counter__branch=branch, counter__business_id=branch.business_id,
                                       membership__business_id=branch.business_id)
        if access.role_code == "STAFF":
            qs = qs.filter(membership=access.membership)
        return paginated(self, request, qs.order_by("-starts_at", "-pk"), shift_data)

    @transaction.atomic
    def post(self, request, branch_id):
        data = parsed(ShiftBatch, request)
        branch, rev = lock(request, branch_id, data["revision"])
        result = []
        for item in data["shifts"]:
            member = member_for(branch, item["membership_id"])
            counter = counter_for(branch, item["counter_id"])
            start, end = item["starts_at"], item["ends_at"]
            if start >= end or end <= timezone.now() or end-start > timedelta(days=1):
                fail("Choose a valid non-expired shift of at most 24 hours.")
            resources = usable(counter, member)
            check_overlap(member, counter, resources, start, end)
            row = StaffShift.objects.create(membership=member, counter=counter, starts_at=start, ends_at=end)
            row.resources.set([r.pk for r in resources])
            result.append(shift_data(row))
        response = record(request, rev, "SHIFT_BATCH_CREATE", {}, {"shifts": result})
        response.status_code = 201
        return response

class ShiftRescheduleInput(Revision):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    membership_id = serializers.IntegerField(min_value=1)
    counter_id = serializers.IntegerField(min_value=1)


class ShiftReschedule(ConfigurationView):
    @transaction.atomic
    def post(self, request, branch_id, pk):
        data = parsed(ShiftRescheduleInput, request)
        branch, rev = lock(request, branch_id, data["revision"])
        row = get_object_or_404(StaffShift.objects.select_for_update(),
            pk=pk, counter__branch=branch, counter__business_id=branch.business_id,
            membership__business_id=branch.business_id)
        if row.state != StaffShift.State.SCHEDULED or row.starts_at <= timezone.now():
            fail("Only future scheduled shifts can be rescheduled.")
        member = member_for(branch, data["membership_id"])
        counter = counter_for(branch, data["counter_id"])
        start, end = data["starts_at"], data["ends_at"]
        if start < timezone.now() or end <= start or end-start > timedelta(days=1):
            fail("Choose a future shift interval of at most 24 hours.")
        resources = usable(counter, member)
        from queues.appointments import reservations
        # A reservation's frozen time and staff cannot be silently reassigned.
        if reservations().filter(shift=row).exists():
            fail("Resolve the linked appointment reservations before rescheduling this shift.")
        check_overlap(member, counter, resources, start, end, exclude=row.pk)
        before = shift_data(row)
        row.membership, row.counter = member, counter
        row.starts_at, row.ends_at = start, end
        row.save(update_fields=["membership", "counter", "starts_at", "ends_at"])
        row.resources.set([r.pk for r in resources])
        return record(request, rev, "SHIFT_RESCHEDULE", before, shift_data(row))


class ShiftTransition(ConfigurationView):
    @transaction.atomic
    def post(self, request, branch_id, pk):
        data = parsed(ShiftAction, request)
        branch, rev = lock(request, branch_id, data["revision"], own_transition=True)
        row = get_object_or_404(StaffShift.objects.select_related("counter", "membership"),
              pk=pk, counter__branch=branch, counter__business_id=branch.business_id,
              membership__business_id=branch.business_id)
        action = data["action"]
        access = resolve_access(request)
        if access.role_code == "STAFF" and (row.membership_id != access.membership.pk or action == "CANCEL"):
            raise PermissionDenied("Staff may only operate their own scheduled shift.")
        now = timezone.now()
        before = shift_data(row)
        transitions = {"CHECK_IN": ("SCHEDULED", "WORKING"), "BREAK": ("WORKING", "BREAK"),
                       "RESUME": ("BREAK", "WORKING"), "CHECK_OUT": ("WORKING", "ENDED"),
                       "CANCEL": ("SCHEDULED", "CANCELLED")}
        old, new = transitions[action]
        if row.state != old and not (action == "CHECK_OUT" and row.state == "BREAK"):
            fail("Invalid shift transition.")
        if action in ("CHECK_IN", "RESUME"):
            member = member_for(branch, row.membership_id)
            resources = usable(row.counter, member)
            if not {r.pk for r in resources} <= set(row.resources.values_list("pk", flat=True)):
                fail("Scheduled resources no longer satisfy the current service requirements; reschedule first.")
            if not row.starts_at <= now < row.ends_at:
                fail("Current time is outside the scheduled shift.")
            others = StaffShift.objects.filter(counter__business_id=branch.business_id, state__in=ON_DUTY).exclude(pk=pk)
            if others.filter(Q(counter=row.counter) | Q(membership=member) | Q(resources__pk__in=[r.pk for r in resources if r.exclusive])).exists():
                fail("Staff, counter or exclusive resource is already occupied.")
            if busy(row.counter):
                fail("Counter is serving an existing ticket.")
            if action == "CHECK_IN":
                row.checked_in_at = now
        if action in ("BREAK", "CHECK_OUT") and busy(row.counter):
            fail("Resolve the active ticket before leaving the counter.")
        if action in ("CANCEL","CHECK_OUT"):
            from queues.appointments import reservations
            if reservations().filter(shift=row,ends_at__gt=now).exists():
                fail("Resolve reserved appointments before cancelling or ending this shift.")
        if action == "BREAK":
            from queues.appointments import reservations
            if reservations().filter(shift=row,starts_at__lte=now,ends_at__gt=now).exists():
                fail("A reserved appointment requires this operator.")
        if action == "CHECK_OUT":
            row.checked_out_at = now
        row.state = new
        row.save()
        return record(request, rev, "SHIFT_"+action, before, shift_data(row))

class Readiness(ConfigurationView):
    def get(self, request, branch_id, pk):
        _, branch = access_branch(request, branch_id)
        counter = counter_for(branch, pk)
        now = timezone.now()
        profile = profile_data(counter)
        reasons = []
        current = StaffShift.objects.filter(counter=counter, state__in=ON_DUTY)
        if not counter.is_active or not branch.is_active:
            reasons.append("INACTIVE")
        if not counter.is_open:
            reasons.append("CLOSED")
        if busy(counter):
            reasons.append("BUSY")
        if not profile["configured"]:
            reasons.append("PROFILE_UNCONFIGURED")
        if current.count() != 1:
            reasons.append("NO_UNIQUE_OPERATOR")
        else:
            row = current.get()
            if row.state != "WORKING":
                reasons.append("ON_BREAK")
            if not row.starts_at <= now < row.ends_at:
                reasons.append("OUTSIDE_SHIFT")
            try:
                member = member_for(branch, row.membership_id)
                usable(counter, member)
            except (ValidationError, Http404, PermissionDenied):
                reasons.append("OPERATOR_OR_RESOURCE_UNAVAILABLE")
        if not active_offerings(counter):
            reasons.append("NO_ELIGIBLE_SERVICE")
        operators = list(current.select_related("membership__user").order_by("pk"))
        return Response({"counter_id": pk, "revision": version(branch), "ready": not reasons,
                         "reasons": reasons, "routing_enforced": False,
                         "operators": [{"membership_id": row.membership_id, "state": row.state,
                                        "display_name": row.membership.user.first_name.strip() or f"Staff {row.membership_id}",
                                        "starts_at": row.starts_at, "ends_at": row.ends_at}
                                       for row in operators],
                         "resources": [resource_data(row) for row in resources_for(counter)]})

class Audit(ConfigurationView):
    def get(self, request, branch_id):
        _, branch = access_branch(request, branch_id, "team", owner=True)
        return paginated(self, request, OperationalAudit.objects.filter(branch=branch),
            lambda row: {"revision": row.revision, "operation": row.operation,
                         "actor_id": row.actor_id, "before": row.before, "after": row.after,
                         "created_at": row.created_at.isoformat()})
