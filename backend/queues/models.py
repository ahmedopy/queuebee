import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Ticket(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        CALLED = "CALLED", "Called"
        SERVING = "SERVING", "Serving"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No show"
        EXPIRED = "EXPIRED", "Expired"

    ACTIVE_STATUSES = (Status.WAITING, Status.CALLED, Status.SERVING)
    COUNTER_OCCUPIED_STATUSES = (Status.CALLED, Status.SERVING)

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.PROTECT, related_name="tickets"
    )
    branch = models.ForeignKey(
        "businesses.Branch", on_delete=models.PROTECT, related_name="tickets"
    )
    service = models.ForeignKey(
        "businesses.Service", on_delete=models.PROTECT, related_name="tickets"
    )
    branch_service = models.ForeignKey(
        "businesses.BranchService", on_delete=models.PROTECT, related_name="tickets"
    )
    queue_date = models.DateField()
    number = models.PositiveIntegerField()
    prefix_snapshot = models.CharField(max_length=3)
    tracking_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request_id = models.UUIDField(unique=True)
    browser_session_id = models.UUIDField()
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.WAITING
    )
    counter = models.ForeignKey(
        "businesses.Counter", on_delete=models.PROTECT,
        null=True, blank=True, related_name="tickets"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    called_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch_service", "queue_date", "number"],
                name="unique_daily_branch_service_number",
            ),
            models.UniqueConstraint(
                fields=["branch", "queue_date", "browser_session_id"],
                condition=Q(status__in=["WAITING", "CALLED", "SERVING"]),
                name="unique_active_browser_branch_day",
            ),
            models.UniqueConstraint(
                fields=["counter"],
                condition=Q(status__in=["CALLED", "SERVING"]),
                name="one_active_ticket_per_counter",
            ),
        ]
        indexes = [
            models.Index(fields=["branch", "queue_date", "status", "created_at"]),
            models.Index(fields=["branch_service", "queue_date", "status"]),
            models.Index(fields=["business", "queue_date", "status"]),
        ]

    def clean(self):
        if not (self.business_id and self.branch_id and self.service_id and self.branch_service_id):
            return
        if self.branch.business_id != self.business_id:
            raise ValidationError({"branch": "Branch belongs to a different business."})
        if self.branch_service.branch_id != self.branch_id:
            raise ValidationError({"branch_service": "Offering belongs to a different branch."})
        if self.branch_service.service_id != self.service_id:
            raise ValidationError({"service": "Service does not match the branch offering."})
        if self.counter_id and self.counter.branch_id != self.branch_id:
            raise ValidationError({"counter": "Counter belongs to a different branch."})

    @property
    def display_token(self):
        return f"{self.prefix_snapshot}-{self.number:03d}"

    def __str__(self):
        return self.display_token


class TicketEvent(models.Model):
    ticket = models.ForeignKey(
        Ticket, on_delete=models.PROTECT, related_name="events"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name="ticket_events"
    )
    from_status = models.CharField(
        max_length=12, choices=Ticket.Status.choices, null=True, blank=True
    )
    to_status = models.CharField(max_length=12, choices=Ticket.Status.choices)
    reason = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.ticket_id}: {self.from_status} -> {self.to_status}"


class QueueDay(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        CLOSED = "CLOSED", "Closed"

    branch_service = models.ForeignKey(
        "businesses.BranchService",
        on_delete=models.PROTECT,
        related_name="queue_days",
    )

    local_date = models.DateField()

    status = models.CharField(
        max_length=6,
        choices=Status.choices,
        default=Status.OPEN,
    )

    last_number = models.PositiveIntegerField(
        default=0
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    closed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="closed_queue_days",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "branch_service",
                    "local_date",
                ],
                name="unique_branch_service_queue_day",
            ),
        ]

        ordering = [
            "-local_date",
            "branch_service_id",
        ]

    def __str__(self):
        return (
            f"{self.branch_service_id} / "
            f"{self.local_date} / {self.status}"
        )
