import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models


prefix_validator = RegexValidator(
    regex=r"^[A-Z]{1,3}$",
    message="Token prefix must be 1 to 3 uppercase English letters.",
)


def new_business_code():
    return f"QB-{secrets.token_hex(4).upper()}"


class Business(models.Model):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="owned_businesses",
    )
    business_code = models.CharField(
        max_length=11, unique=True, editable=False, default=new_business_code,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Branch(models.Model):
    business = models.ForeignKey(
        Business, on_delete=models.PROTECT, related_name="branches"
    )
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "slug"], name="unique_branch_slug_per_business"
            ),
        ]

    def __str__(self):
        return f"{self.business.name} / {self.name}"


class Service(models.Model):
    # A reusable business-wide service catalog; numbering is in BranchService.
    business = models.ForeignKey(
        Business, on_delete=models.PROTECT, related_name="services"
    )
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "slug"], name="unique_service_slug_per_business"
            ),
        ]

    def __str__(self):
        return f"{self.business.slug} / {self.name}"


class BranchService(models.Model):
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="branch_services"
    )
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="branch_services"
    )
    token_prefix = models.CharField(max_length=3, validators=[prefix_validator])
    is_active = models.BooleanField(default=True)
    last_issued_date = models.DateField(null=True, blank=True)
    last_issued_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "service"], name="unique_service_per_branch"
            ),
            models.UniqueConstraint(
                fields=["branch", "token_prefix"], name="unique_prefix_per_branch"
            ),
        ]

    def clean(self):
        if self.branch_id and self.service_id:
            if self.branch.business_id != self.service.business_id:
                raise ValidationError({"service": "Service belongs to another business."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.branch.name} / {self.service.name} ({self.token_prefix})"


class Counter(models.Model):
    business = models.ForeignKey(
        Business, on_delete=models.PROTECT, related_name="counters"
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="counters"
    )
    number = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    label = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    is_open = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "number"], name="unique_counter_per_branch"
            ),
        ]

    def clean(self):
        if self.archived_at and (self.is_active or self.is_open):
            raise ValidationError("Restore archived counter before activation.")
        if self.business_id and self.branch_id:
            if self.branch.business_id != self.business_id:
                raise ValidationError({"branch": "Counter branch belongs to another business."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.branch.name} / Counter {self.number}"


class CounterService(models.Model):
    counter = models.ForeignKey(
        Counter, on_delete=models.PROTECT, related_name="counter_services"
    )
    branch_service = models.ForeignKey(
        BranchService, on_delete=models.PROTECT, related_name="counter_services"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["counter", "branch_service"], name="unique_counter_branch_service"
            ),
        ]

    def clean(self):
        if self.counter_id and self.branch_service_id:
            if self.counter.branch_id != self.branch_service.branch_id:
                raise ValidationError(
                    {"branch_service": "Counter and service must be in the same branch."}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.counter} / {self.branch_service.service.name}"


class SaaSPlan(models.Model):
    class Code(models.TextChoices):
        STARTER = "STARTER", "Starter"
        BUSINESS = "BUSINESS", "Business"
        ENTERPRISE = "ENTERPRISE", "Enterprise"

    code = models.CharField(max_length=12, choices=Code.choices, unique=True)
    name = models.CharField(max_length=80)
    max_branches = models.PositiveIntegerField()
    max_counters = models.PositiveIntegerField()
    max_members = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Subscription(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"

    business = models.OneToOneField(
        Business, on_delete=models.PROTECT, related_name="subscription"
    )
    plan = models.ForeignKey(
        SaaSPlan, on_delete=models.PROTECT, related_name="subscriptions"
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.ACTIVE
    )
    started_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.business.slug} / {self.plan.code}"


class BusinessConfiguration(models.Model):
    """Explicitly configured values only; no migration of frontend sample values."""
    business = models.OneToOneField(Business, on_delete=models.PROTECT, related_name="configuration")
    values = models.JSONField(default=dict, blank=True)
    revision = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class BranchConfiguration(models.Model):
    branch = models.OneToOneField(Branch, on_delete=models.PROTECT, related_name="configuration")
    overrides = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class ConfigurationAudit(models.Model):
    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name="configuration_audits")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="configuration_audits")
    revision = models.PositiveBigIntegerField()
    operation = models.CharField(max_length=32)
    changes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-revision",)
        constraints = [models.UniqueConstraint(fields=("business", "revision"), name="unique_configuration_revision")]


class ServiceCategory(models.Model):
    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name="service_categories")
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="subcategories")
    is_active = models.BooleanField(default=True)
    revision = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("business", "name"), condition=models.Q(parent__isnull=True), name="unique_root_service_category"),
            models.UniqueConstraint(fields=("business", "parent", "name"), condition=models.Q(parent__isnull=False), name="unique_child_service_category"),
        ]
        ordering = ("name", "pk")


class ServiceProfile(models.Model):
    service = models.OneToOneField(Service, on_delete=models.PROTECT, related_name="profile")
    category = models.ForeignKey(ServiceCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="service_profiles")
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    duration_minutes = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    revision = models.PositiveBigIntegerField(default=1)


class BranchServiceProfile(models.Model):
    branch_service = models.OneToOneField(BranchService, on_delete=models.PROTECT, related_name="profile")
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    duration_minutes = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    revision = models.PositiveBigIntegerField(default=1)


class ServicePackage(models.Model):
    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name="service_packages")
    name = models.CharField(max_length=120)
    services = models.ManyToManyField(Service, related_name="service_packages", through="PackageService")
    branches = models.ManyToManyField(Branch, related_name="service_packages", through="PackageBranch")
    discount_type = models.CharField(max_length=10, choices=(("fixed", "Fixed amount"), ("percentage", "Percentage")))
    discount_value = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    display_order = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    highlighted = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    revision = models.PositiveBigIntegerField(default=1)

    class Meta:
        ordering = ("-highlighted", "display_order", "name", "pk")
        constraints = [
            models.CheckConstraint(condition=models.Q(discount_value__gte=0), name="package_nonnegative_discount"),
            models.CheckConstraint(condition=~models.Q(discount_type="percentage") | models.Q(discount_value__lte=100), name="package_percent_limit"),
            models.CheckConstraint(condition=models.Q(valid_from__isnull=True) | models.Q(valid_until__isnull=True) | models.Q(valid_from__lte=models.F("valid_until")), name="package_valid_date_range"),
        ]


class PackageService(models.Model):
    package = models.ForeignKey(ServicePackage, on_delete=models.PROTECT, related_name="service_links")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="package_links")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("package", "service"), name="unique_package_service")]


class PackageBranch(models.Model):
    package = models.ForeignKey(ServicePackage, on_delete=models.PROTECT, related_name="branch_links")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="package_links")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("package", "branch"), name="unique_package_branch")]


# Batch 01: operational configuration, not yet enforced by legacy queue routing.
class OperationalRevision(models.Model):
    branch = models.OneToOneField(Branch, on_delete=models.PROTECT)
    revision = models.PositiveBigIntegerField(default=0)


class StaffQualification(models.Model):
    membership = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    offering = models.ForeignKey(BranchService, on_delete=models.PROTECT)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("membership", "offering"), name="unique_staff_offering_skill")]


class OperationalResource(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=12, choices=(("ROOM", "Room"), ("EQUIPMENT", "Equipment")))
    exclusive = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("branch", "name"), name="unique_branch_resource_name")]


class CounterProfile(models.Model):
    counter = models.OneToOneField(Counter, on_delete=models.PROTECT)
    kind = models.CharField(max_length=12, choices=(("PHYSICAL", "Physical"), ("VIRTUAL", "Virtual")), default="PHYSICAL")
    queue_mode = models.CharField(max_length=12, choices=(("SHARED", "Shared"), ("INDEPENDENT", "Independent")), default="SHARED")
    dedicated = models.BooleanField(default=False)
    resources = models.ManyToManyField(OperationalResource, through="CounterResource")


class CounterResource(models.Model):
    profile = models.ForeignKey(CounterProfile, on_delete=models.PROTECT)
    resource = models.ForeignKey(OperationalResource, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("profile", "resource"), name="unique_counter_resource")]


class StaffShift(models.Model):
    class State(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        WORKING = "WORKING", "Working"
        BREAK = "BREAK", "On break"
        ENDED = "ENDED", "Ended"
        CANCELLED = "CANCELLED", "Cancelled"

    membership = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    counter = models.ForeignKey(Counter, on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.SCHEDULED)
    resources = models.ManyToManyField(OperationalResource, through="ShiftResource")
    checked_in_at = models.DateTimeField(null=True)
    checked_out_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(starts_at__lt=models.F("ends_at")), name="staff_shift_valid_interval")]
        indexes = [models.Index(fields=("membership", "starts_at", "ends_at")),
                   models.Index(fields=("counter", "starts_at", "ends_at"))]


class ShiftResource(models.Model):
    shift = models.ForeignKey(StaffShift, on_delete=models.PROTECT)
    resource = models.ForeignKey(OperationalResource, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("shift", "resource"), name="unique_shift_resource")]


class OperationalAudit(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    revision = models.PositiveBigIntegerField()
    operation = models.CharField(max_length=32)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("branch", "revision"), name="unique_branch_operational_revision")]
        ordering = ("-revision",)


class OnboardingDraft(models.Model):
    business = models.OneToOneField(Business, on_delete=models.PROTECT)
    step = models.PositiveSmallIntegerField(default=1)
    values = models.JSONField(default=dict)
    records = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class BranchLifecycle(models.Model):
    class State(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        READY = "READY", "Ready"
        OPEN = "OPEN", "Open"
        CLOSED = "CLOSED", "Closed"
        PAUSED = "PAUSED", "Paused"
        EMERGENCY = "EMERGENCY", "Emergency"
        ARCHIVED = "ARCHIVED", "Archived"

    branch = models.OneToOneField(Branch, on_delete=models.PROTECT)
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT)
    region = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=100, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    holidays = models.JSONField(default=list, blank=True)
    revision = models.PositiveBigIntegerField(default=0)


class SetupAudit(models.Model):
    business = models.ForeignKey(Business, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    operation = models.CharField(max_length=32)
    changes = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)


class AdvancedServicePolicy(models.Model):
    service = models.OneToOneField(Service, on_delete=models.PROTECT)
    values = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=0)


class OfferingPolicy(models.Model):
    offering = models.OneToOneField(BranchService, on_delete=models.PROTECT)
    overrides = models.JSONField(default=dict)


PLAN_FEATURES = (
    "multi_branch", "appointments", "advanced_analytics", "export",
    "branch_clone", "bulk_import", "packages", "resources",
)


class PlanFeaturePolicy(models.Model):
    """Optional explicit allow-list. No policy row preserves existing access."""
    plan = models.OneToOneField(SaaSPlan, on_delete=models.PROTECT, related_name="feature_policy")
    allowed = models.JSONField(default=list, blank=True)

    def clean(self):
        values = self.allowed
        if (not isinstance(values, list) or any(not isinstance(v, str) or v not in PLAN_FEATURES for v in values)
                or len(set(values)) != len(values)):
            raise ValidationError({"allowed": "Use unique supported feature keys: " + ", ".join(PLAN_FEATURES)})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class BranchTemplate(models.Model):
    """Immutable, tenant-owned configuration snapshot, never operational history."""
    business = models.ForeignKey(Business, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("business", "name"), name="unique_business_branch_template")]


class OfferingResourceRequirement(models.Model):
    """A branch offering may require resources in addition to its counter profile."""
    offering = models.ForeignKey(BranchService, on_delete=models.PROTECT)
    resource = models.ForeignKey(OperationalResource, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("offering", "resource"), name="unique_offering_resource_requirement")]
