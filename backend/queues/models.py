import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Ticket(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        HOLD = "HOLD", "On hold"
        CALLED = "CALLED", "Called"
        SERVING = "SERVING", "Serving"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No show"
        EXPIRED = "EXPIRED", "Expired"
        TERMINATED = "TERMINATED", "Terminated"

    ACTIVE_STATUSES = (Status.WAITING, Status.CALLED, Status.SERVING, Status.HOLD)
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
                condition=Q(status__in=["WAITING", "CALLED", "SERVING", "HOLD"]),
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
    detail = models.CharField(max_length=160, blank=True, default="")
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

class CustomerJourney(models.Model):
    class State(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        BLOCKED = "BLOCKED", "Needs attention"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        ABANDONED = "ABANDONED", "Interrupted"

    business = models.ForeignKey("businesses.Business", on_delete=models.PROTECT)
    branch = models.ForeignKey("businesses.Branch", on_delete=models.PROTECT)
    browser_session_id = models.UUIDField()
    request_id = models.UUIDField(unique=True)
    tracking_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    fingerprint = models.CharField(max_length=64)
    customer = models.ForeignKey("VerifiedCustomer", on_delete=models.PROTECT, null=True, blank=True, related_name="journeys")
    special_assistance = models.BooleanField(default=False)
    admission_channel = models.CharField(max_length=8, default="walkin", choices=(("walkin","Walk in"),("remote","Remote")))
    arrival_deadline = models.DateTimeField(null=True, blank=True)
    arrived_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.ACTIVE)
    price_snapshot = models.JSONField(default=dict)
    blocked_reason = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch", "browser_session_id"],
                condition=Q(state__in=["ACTIVE", "BLOCKED"]), name="one_open_journey_per_browser_branch"),
        ]


class JourneyStage(models.Model):
    journey = models.ForeignKey(CustomerJourney, on_delete=models.PROTECT, related_name="stages")
    position = models.PositiveSmallIntegerField()
    offering = models.ForeignKey("businesses.BranchService", on_delete=models.PROTECT)
    ticket = models.OneToOneField(Ticket, null=True, blank=True, on_delete=models.PROTECT, related_name="journey_stage")
    preferred_staff = models.ForeignKey("accounts.Membership", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    assigned_staff = models.ForeignKey("accounts.Membership", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    routing_mode = models.CharField(max_length=12, choices=(("SHARED","Shared"),("INDEPENDENT","Independent")), default="SHARED")
    price = models.DecimalField(max_digits=12, decimal_places=2)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    skipped = models.BooleanField(default=False)

    class Meta:
        ordering = ("position",)
        constraints = [models.UniqueConstraint(fields=["journey", "position"], name="unique_journey_stage_position")]


class StaffChangeProposal(models.Model):
    stage = models.ForeignKey(JourneyStage, on_delete=models.PROTECT, related_name="staff_proposals")
    from_staff = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT, related_name="+")
    to_staff = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    state = models.CharField(max_length=10, choices=(("PENDING","Pending"),("ACCEPTED","Accepted"),("DECLINED","Declined"),("STALE","Stale")), default="PENDING")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["stage"], condition=Q(state="PENDING"), name="one_pending_staff_change_per_stage")]


class JourneyReview(models.Model):
    stage = models.OneToOneField(JourneyStage, on_delete=models.PROTECT, related_name="review")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="journey_review_rating_range")]


class VerifiedCustomer(models.Model):
    """Business-local pseudonymous phone identity; no raw phone is retained."""
    business = models.ForeignKey("businesses.Business", on_delete=models.PROTECT)
    phone_digest = models.CharField(max_length=64)
    verified_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["business", "phone_digest"], name="unique_verified_customer_phone")]


class PhoneChallenge(models.Model):
    business = models.ForeignKey("businesses.Business", on_delete=models.PROTECT)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    browser_session_id = models.UUIDField()
    phone_digest = models.CharField(max_length=64)
    code_digest = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    state = models.CharField(max_length=10, default="PENDING")

    class Meta:
        indexes = [models.Index(fields=["business", "phone_digest", "created_at"]),
                   models.Index(fields=["business", "browser_session_id", "created_at"])]


class FirstVisitBonusClaim(models.Model):
    journey = models.OneToOneField(CustomerJourney, on_delete=models.PROTECT, related_name="bonus_claim")
    customer = models.ForeignKey(VerifiedCustomer, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    state = models.CharField(max_length=10, default="RESERVED")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer"], condition=Q(state__in=["RESERVED", "REDEEMED"]), name="one_first_visit_bonus_per_customer")]


class BranchTransferProposal(models.Model):
    journey = models.ForeignKey(CustomerJourney, on_delete=models.PROTECT, related_name="branch_transfers")
    source = models.ForeignKey("businesses.Branch", on_delete=models.PROTECT, related_name="+")
    destination = models.ForeignKey("businesses.Branch", on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=160)
    snapshot = models.JSONField(default=dict)
    source_ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, null=True, related_name="+")
    replacement_ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, null=True, related_name="+")
    state = models.CharField(max_length=10, default="PENDING")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["journey"], condition=Q(state="PENDING"), name="one_pending_branch_transfer")]


class RemoteProofUse(models.Model):
    digest = models.CharField(max_length=64, unique=True)
    journey = models.ForeignKey(CustomerJourney, on_delete=models.PROTECT)
    purpose = models.CharField(max_length=12)
    created_at = models.DateTimeField(auto_now_add=True)


class AppointmentPolicy(models.Model):
    branch = models.OneToOneField("businesses.Branch", on_delete=models.PROTECT)
    enabled = models.BooleanField(default=False)
    horizon_days = models.PositiveSmallIntegerField(default=14)
    slot_minutes = models.PositiveSmallIntegerField(default=15)
    lead_minutes = models.PositiveSmallIntegerField(default=30)
    late_minutes = models.PositiveSmallIntegerField(default=10)
    revision = models.PositiveBigIntegerField(default=0)


class Appointment(models.Model):
    special_assistance = models.BooleanField(default=False)
    branch = models.ForeignKey("businesses.Branch", on_delete=models.PROTECT)
    customer = models.ForeignKey(VerifiedCustomer, on_delete=models.PROTECT)
    browser_session_id = models.UUIDField()
    request_id = models.UUIDField(unique=True)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    fingerprint = models.CharField(max_length=64)
    state = models.CharField(max_length=12, default="RESERVED", choices=[(s,s) for s in
        ("RESERVED","CHECKED_IN","CANCELLED","NO_SHOW")])
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    late_minutes = models.PositiveSmallIntegerField()
    price_snapshot = models.JSONField()
    journey = models.OneToOneField(CustomerJourney, null=True, blank=True, on_delete=models.PROTECT)
    revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(starts_at__lt=models.F("ends_at")), name="appointment_valid_interval")]
        indexes = [models.Index(fields=["branch","state","starts_at"])]


class AppointmentStage(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="stages")
    position = models.PositiveSmallIntegerField()
    offering = models.ForeignKey("businesses.BranchService", on_delete=models.PROTECT)
    shift = models.ForeignKey("businesses.StaffShift", on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    price = models.DecimalField(max_digits=12, decimal_places=2)
    resources = models.ManyToManyField("businesses.OperationalResource", blank=True)
    journey_stage = models.OneToOneField(JourneyStage, null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["appointment","position"], name="appointment_stage_position"),
            models.CheckConstraint(condition=Q(starts_at__lt=models.F("ends_at")), name="appointment_stage_interval")]
        indexes = [models.Index(fields=["shift","starts_at","ends_at"])]
        ordering = ("position",)


class AppointmentEvent(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=32)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)


class JourneyPayment(models.Model):
    journey = models.OneToOneField(CustomerJourney, on_delete=models.PROTECT, related_name="payment")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    timing = models.CharField(max_length=8, choices=[("before","Before"),("after","After")])
    state = models.CharField(max_length=12, default="DUE", choices=[("DUE","Due"),("RECORDED","Recorded")])
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(null=True)
    reference = models.CharField(max_length=100, blank=True)
    request_id = models.UUIDField(null=True, unique=True)
    checkout_started = models.BooleanField(default=False)


class AppointmentChangeProposal(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="change_proposals")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    base_revision = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=160)
    proposed_request = models.JSONField()
    plan = models.JSONField()
    quote_hash = models.CharField(max_length=64)
    state = models.CharField(max_length=10, default="PENDING",
        choices=[(s,s) for s in ("PENDING","ACCEPTED","DECLINED","STALE")])
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["appointment"],condition=Q(state="PENDING"),name="one_pending_appointment_change")]


class PaymentGatewayReceipt(models.Model):
    payment = models.ForeignKey(JourneyPayment, on_delete=models.PROTECT, related_name="gateway_receipts")
    event_id = models.CharField(max_length=128, unique=True)
    transaction_id = models.CharField(max_length=128, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    outcome = models.CharField(max_length=24)
    refund_state = models.CharField(max_length=12, blank=True)
    refund_event_id = models.CharField(max_length=128, null=True, unique=True)
    refund_requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class NotificationDelivery(models.Model):
    event_key = models.CharField(max_length=120, unique=True)
    customer = models.ForeignKey(VerifiedCustomer, on_delete=models.PROTECT)
    payload = models.JSONField(default=dict)
    state = models.CharField(max_length=12, default="PENDING")
    attempts = models.PositiveIntegerField(default=0)
    next_attempt = models.DateTimeField(default=timezone.now)
    receipt = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class NotificationPreference(models.Model):
    customer = models.OneToOneField(VerifiedCustomer, on_delete=models.CASCADE)
    enabled = models.BooleanField(default=False)
