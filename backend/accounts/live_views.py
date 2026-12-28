"""Atomic team management and scoped, recorded staff performance."""
import hashlib
import json
from datetime import timedelta

from django.db import transaction
from django.db.models import Avg, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from businesses.configuration_serializers import StrictSerializer
from businesses.models import StaffQualification, StaffShift
from queues.models import JourneyReview, JourneyStage, Ticket, TicketEvent
from .models import Membership
from .permissions import require_permission, resolve_access
from .rbac_views import RBACAPIView, RoleConflict
from .serializers import MembershipSerializer, MembershipUpdateSerializer
from .services import update_team_member


class SelectionInput(StrictSerializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=100)
    apply = serializers.BooleanField(default=False)
    expected = serializers.CharField(required=False, max_length=64)

    def validate_ids(self, value):
        if len(value) != len(set(value)):
            raise ValidationError("Duplicate IDs are not allowed.")
        return sorted(value)


class TeamBulkInput(SelectionInput):
    changes = MembershipUpdateSerializer()


def fingerprint(data, snapshot):
    return hashlib.sha256(json.dumps([data, snapshot], sort_keys=True, default=str).encode()).hexdigest()


def verify_review(data, snapshot):
    token = fingerprint({k: v for k, v in data.items() if k not in ("apply", "expected")}, snapshot)
    if data["apply"] and data.get("expected") != token:
        raise RoleConflict("STALE_BULK_REVIEW", "Review the current selection again before applying.")
    return token


class TeamBulk(RBACAPIView):
    serializer_class = TeamBulkInput

    @transaction.atomic
    def post(self, request):
        business, _ = self.locked_owner_access()
        serializer = TeamBulkInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data["changes"]:
            raise ValidationError("Choose a change to apply.")
        members = list(Membership.objects.select_for_update().filter(business=business, pk__in=data["ids"]).order_by("pk"))
        if len(members) != len(data["ids"]):
            raise ValidationError("One or more memberships are unavailable.")
        snapshot = MembershipSerializer(members, many=True).data
        expected = verify_review(data, snapshot)
        for member in members:
            update_team_member(owner=request.user, business_id=business.pk, member_id=member.pk, **data["changes"])
        if not data["apply"]:
            transaction.set_rollback(True)
        return Response({"applied": data["apply"], "count": len(members), "expected": expected})


class RoleBulkDelete(RBACAPIView):
    serializer_class = SelectionInput

    @transaction.atomic
    def post(self, request):
        _, access = self.locked_owner_access()
        serializer = SelectionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        roles = [self.get_role(access, pk, lock=True) for pk in data["ids"]]
        snapshot = [{"id": role.pk, "name": role.name, "code": role.code, "permissions": role.permissions} for role in roles]
        expected = verify_review(data, snapshot)
        for role in roles:
            if role.is_system or role.code in ("OWNER", "MANAGER", "STAFF"):
                raise RoleConflict("SYSTEM_ROLE_PROTECTED", "System roles cannot be deleted.")
            if Membership.objects.filter(role_config=role).exists():
                raise RoleConflict("ROLE_IN_USE", "A selected role is assigned to one or more memberships.")
        count = len(roles)
        try:
            for role in roles:
                role.delete()
        except ProtectedError as exc:
            raise RoleConflict("ROLE_IN_USE", "A selected role is assigned to existing records.") from exc
        if not data["apply"]:
            transaction.set_rollback(True)
        return Response({"applied": data["apply"], "count": count, "expected": expected})


class StaffPerformance(RBACAPIView):
    """Past 30 days: separate recorded completions from assigned-stage feedback."""
    serializer_class = serializers.Serializer

    def get(self, request, member_id):
        access = resolve_access(request)
        require_permission(access, "team", "view")
        members = Membership.objects.filter(business_id=access.business_id)
        if access.branch_ids is not None:
            members = members.filter(Q(all_branches=True) | Q(allowed_branches__id__in=access.branch_ids) | Q(pk=access.membership.pk)).distinct()
        member = get_object_or_404(members, pk=member_id)
        since = timezone.now() - timedelta(days=30)
        events = TicketEvent.objects.filter(ticket__business_id=access.business_id, actor_id=member.user_id,
                                            created_at__gte=since, to_status=Ticket.Status.COMPLETED)
        stages = JourneyStage.objects.filter(journey__business_id=access.business_id, assigned_staff=member,
                                              ticket__status=Ticket.Status.COMPLETED, ticket__completed_at__gte=since)
        reviews = JourneyReview.objects.filter(stage__journey__business_id=access.business_id,
                                               stage__assigned_staff=member, created_at__gte=since)
        skills = StaffQualification.objects.filter(membership=member, offering__branch__business_id=access.business_id,
                                                    is_active=True, offering__is_active=True, offering__service__is_active=True)
        shifts = StaffShift.objects.filter(membership=member, counter__business_id=access.business_id,
                                          state__in=("WORKING", "BREAK"))
        if access.branch_ids is not None:
            events = events.filter(ticket__branch_id__in=access.branch_ids)
            stages = stages.filter(journey__branch_id__in=access.branch_ids)
            reviews = reviews.filter(stage__journey__branch_id__in=access.branch_ids)
            skills = skills.filter(offering__branch_id__in=access.branch_ids)
            shifts = shifts.filter(counter__branch_id__in=access.branch_ids)
        return Response({
            "period_days": 30, "completed_tickets": events.values("ticket_id").distinct().count(),
            "completed_assigned_stages": stages.count(), "review_count": reviews.count(),
            "average_rating": reviews.aggregate(average=Avg("rating"))["average"],
            "qualified_offerings": skills.count(),
            "current_shifts": list(shifts.values("counter_id", "counter__label", "counter__branch_id", "state", "starts_at", "ends_at")),
        })
