
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .rbac_defaults import (
    SYSTEM_ROLE_CODES,
    empty_permissions,
    validate_permission_matrix,
)


class BusinessRole(models.Model):
    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.PROTECT,
        related_name="roles",
    )

    code = models.CharField(max_length=80)
    name = models.CharField(max_length=80)

    permissions = models.JSONField(
        default=empty_permissions,
        validators=[validate_permission_matrix],
    )

    is_system = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("id",)

        constraints = [
            models.UniqueConstraint(
                fields=["business", "code"],
                name="unique_business_role_code",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if not self.name.strip():
            errors["name"] = "Role name is required."

        if self.name.strip().casefold() == "owner":
            errors["name"] = "OWNER is a protected role."

        if not self.code or not (
            self.code.isascii()
            and self.code.replace("_", "").isalnum()
        ):
            errors["code"] = (
                "Use letters, numbers and underscores only."
            )

        if self.code == "OWNER":
            errors["code"] = "OWNER is a protected role."

        if self.is_system:
            if self.code not in SYSTEM_ROLE_CODES:
                errors["code"] = "Invalid system role code."

        elif self.code in SYSTEM_ROLE_CODES:
            errors["code"] = "This role code is reserved."

        if self.pk:
            original = BusinessRole.objects.filter(
                pk=self.pk
            ).values(
                "code",
                "business_id",
                "is_system",
            ).first()

            if original:
                if original["code"] != self.code:
                    errors["code"] = (
                        "Role code cannot be changed."
                    )

                if original["business_id"] != self.business_id:
                    errors["business"] = (
                        "Role cannot be moved to another business."
                    )

                if original["is_system"] != self.is_system:
                    errors["is_system"] = (
                        "System role status cannot be changed."
                    )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.name = self.name.strip()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.business_id} / {self.name}"


class Membership(models.Model):

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        MANAGER = "MANAGER", "Manager"
        STAFF = "STAFF", "Staff"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    # Preserve legacy role for backward compatibility.
    role = models.CharField(
        max_length=10,
        choices=Role.choices,
    )

    is_active = models.BooleanField(default=True)

    # Preserve legacy single-branch field.
    branch = models.ForeignKey(
        "businesses.Branch",
        on_delete=models.PROTECT,
        related_name="memberships",
        null=True,
        blank=True,
    )

    # New authoritative role configuration.
    role_config = models.ForeignKey(
        BusinessRole,
        on_delete=models.PROTECT,
        related_name="memberships",
        null=True,
        blank=True,
    )

    # False by default for EVERY non-owner role.
    # All-branch access requires an explicit grant.
    all_branches = models.BooleanField(
        default=False,
    )

    allowed_branches = models.ManyToManyField(
        "businesses.Branch",
        through="MembershipBranch",
        related_name="rbac_memberships",
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "business"],
                name="unique_business_membership",
            ),
        ]

        indexes = [
            models.Index(
                fields=["business", "is_active", "role"]
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if self.branch_id and self.business_id:
            if self.branch.business_id != self.business_id:
                errors["branch"] = (
                    "Branch must belong to this business."
                )

        if self.role_config_id and self.business_id:
            if (
                self.role_config.business_id
                != self.business_id
            ):
                errors["role_config"] = (
                    "Role must belong to this business."
                )

            if self.role_config.code == "OWNER":
                errors["role_config"] = (
                    "OWNER is a protected role."
                )

        if self.role == self.Role.OWNER:

            if self.branch_id:
                errors["branch"] = (
                    "Owner must have business-wide access."
                )

            if self.role_config_id:
                errors["role_config"] = (
                    "Owner permissions cannot be replaced."
                )

        if (
            self.all_branches
            and self.branch_id is not None
        ):
            errors["branch"] = (
                "All-branch access cannot have "
                "a single-branch restriction."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()

        return super().save(*args, **kwargs)

    @property
    def role_code(self):
        if self.role == self.Role.OWNER:
            return "OWNER"

        if self.role_config_id:
            return self.role_config.code

        return self.role

    @property
    def role_name(self):
        if self.role == self.Role.OWNER:
            return "Owner"

        if self.role_config_id:
            return self.role_config.name

        return self.get_role_display()

    def __str__(self):
        return (
            f"{self.user.email} / "
            f"{self.business.slug} ({self.role_code})"
        )


class MembershipBranch(models.Model):
    membership = models.ForeignKey(
        Membership,
        on_delete=models.CASCADE,
        related_name="branch_assignments",
    )

    branch = models.ForeignKey(
        "businesses.Branch",
        on_delete=models.PROTECT,
        related_name="membership_assignments",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "branch"],
                name="unique_membership_branch",
            ),
        ]

    def clean(self):
        super().clean()

        if not (
            self.membership_id
            and self.branch_id
        ):
            return

        if (
            self.membership.business_id
            != self.branch.business_id
        ):
            raise ValidationError({
                "branch": (
                    "Branch must belong to "
                    "the membership's business."
                )
            })

        if (
            self.membership.role == Membership.Role.OWNER
            or self.membership.all_branches
        ):
            raise ValidationError({
                "membership": (
                    "Explicit branch assignments are not "
                    "required for all-branch access."
                )
            })

    def save(self, *args, **kwargs):
        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.membership_id} / {self.branch_id}"
        )
