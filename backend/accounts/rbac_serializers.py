from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)

from rest_framework import serializers

from .models import BusinessRole
from .rbac_defaults import validate_permission_matrix


class RoleSerializer(serializers.ModelSerializer):

    class Meta:
        model = BusinessRole

        fields = (
            "id",
            "business",
            "code",
            "name",
            "is_system",
            "permissions",
        )

        read_only_fields = fields


class RoleWriteSerializer(serializers.Serializer):

    name = serializers.CharField(
        max_length=80,
        trim_whitespace=True,
        allow_blank=False,
    )

    permissions = serializers.JSONField()

    def to_internal_value(self, data):

        unknown_fields = (
            set(data.keys()) - set(self.fields.keys())
            if isinstance(data, dict)
            else set()
        )

        if unknown_fields:
            raise serializers.ValidationError({
                field: ["This field is not allowed."]
                for field in sorted(unknown_fields)
            })

        if (
            isinstance(data, dict)
            and "name" in data
            and not isinstance(data["name"], str)
        ):
            raise serializers.ValidationError({
                "name": "Role name must be a string."
            })

        return super().to_internal_value(data)

    def validate_name(self, value):

        value = value.strip()

        if value.casefold() == "owner":
            raise serializers.ValidationError(
                "OWNER is a protected role."
            )

        return value

    def validate_permissions(self, value):

        try:
            validate_permission_matrix(value)

        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.messages
            ) from exc

        return value

    def validate(self, attrs):

        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one field to update."
            )

        return attrs