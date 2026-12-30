from rest_framework import serializers
from .models import Ticket
from .services import ticket_ahead
import uuid


class JoinSerializer(serializers.Serializer):
    branch_service_id = serializers.IntegerField(min_value=1)
    request_id = serializers.UUIDField()



class TicketSerializer(serializers.ModelSerializer):
    display_token = serializers.CharField(read_only=True)
    number_ahead = serializers.SerializerMethodField()
    counter_number = serializers.IntegerField(source="counter.number", allow_null=True, read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)
    can_cancel = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ("id", "tracking_token", "display_token", "service", "service_name", "status",
                  "queue_date", "number_ahead", "counter_number", "created_at", "called_at",
                  "started_at", "completed_at", "closed_at", "can_cancel")
        read_only_fields = fields

    def get_number_ahead(self, obj):
        return ticket_ahead(obj)

    def get_can_cancel(self, obj):
        if obj.status != Ticket.Status.WAITING:
            return False

        from .models import JourneyPayment
        if JourneyPayment.objects.filter(journey__stages__ticket=obj,state="RECORDED",amount__gt=0).exists():
            return False

        request = self.context.get("request")

        if request is None:
            return False

        browser_id = request.session.get(
            "queuebee_browser_uuid"
        )

        if not browser_id:
            return False

        try:
            return (
                uuid.UUID(str(browser_id))
                == obj.browser_session_id
            )
        except (ValueError, TypeError, AttributeError):
            return False


class WorkspaceTicketSerializer(TicketSerializer):
    journey_id = serializers.SerializerMethodField()
    assigned_staff_id = serializers.SerializerMethodField()
    advanced_operations = serializers.SerializerMethodField()
    special_assistance = serializers.SerializerMethodField()

    def get_special_assistance(self, obj):
        stage = getattr(obj,"journey_stage",None)
        return bool(stage and stage.journey.special_assistance)

    def get_journey_id(self, obj):
        stage = getattr(obj,"journey_stage",None)
        return stage.journey_id if stage else None

    def get_assigned_staff_id(self, obj):
        stage = getattr(obj,"journey_stage",None)
        return (stage.assigned_staff_id or stage.preferred_staff_id) if stage else None

    def get_advanced_operations(self, obj):
        from django.conf import settings
        return getattr(settings, "QUEUEBEE_ENABLE_MANAGED_JOURNEYS", False)

    branch = serializers.IntegerField(
        source="branch_id",
        read_only=True,
    )

    counter = serializers.IntegerField(
        source="counter_id",
        read_only=True,
        allow_null=True,
    )

    local_date = serializers.DateField(
        source="queue_date",
        read_only=True,
    )

    class Meta(TicketSerializer.Meta):

        fields = TicketSerializer.Meta.fields + (
            "branch",
            "counter",
            "local_date", "journey_id", "assigned_staff_id", "advanced_operations", "special_assistance",
        )

        read_only_fields = fields