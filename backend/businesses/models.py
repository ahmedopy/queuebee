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

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "number"], name="unique_counter_per_branch"
            ),
        ]

    def clean(self):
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
