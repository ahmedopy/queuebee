
from rest_framework import serializers

from .models import Membership
from .permissions import is_business_owner


MAX_ID = 9223372036854775807


class MembershipAssignmentSerializer(
    serializers.Serializer
):

    role_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=MAX_ID,
    )

    role = serializers.CharField(
        required=False,
        max_length=80,
        trim_whitespace=True,
    )

    # Legacy single-branch assignment.
    branch = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=MAX_ID,
    )

    # Modern explicit branch scope.
    all_branches = serializers.BooleanField(
        required=False,
    )

    branch_ids = serializers.ListField(
        child=serializers.IntegerField(
            min_value=1,
            max_value=MAX_ID,
        ),
        required=False,
        allow_empty=True,
    )

    def to_internal_value(self, data):

        if isinstance(data, dict):

            unknown = (
                set(data.keys())
                - set(self.fields.keys())
            )

            if unknown:
                raise serializers.ValidationError({
                    field: ["This field is not allowed."]
                    for field in sorted(unknown)
                })

            for field in ("all_branches", "is_active"):

                if (
                    field in data
                    and type(data[field]) is not bool
                ):
                    raise serializers.ValidationError({
                        field: "A JSON boolean is required."
                    })

        return super().to_internal_value(data)

    def validate_role(self, value):

        value = value.strip().upper()

        if value == "OWNER":
            raise serializers.ValidationError(
                "OWNER is a protected role."
            )

        return value

    def validate_branch_ids(self, value):

        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "Duplicate branch IDs are not allowed."
            )

        return value

    def validate(self, attrs):

        modern_scope = (
            "all_branches" in attrs
            or "branch_ids" in attrs
        )

        if "branch" in attrs and modern_scope:
            raise serializers.ValidationError({
                "branch": (
                    "Use either legacy branch or "
                    "all_branches/branch_ids."
                )
            })

        if (
            attrs.get("all_branches") is True
            and attrs.get("branch_ids")
        ):
            raise serializers.ValidationError({
                "branch_ids": (
                    "Do not specify branch IDs when "
                    "all_branches is true."
                )
            })

        return attrs


class TeamCreateSerializer(
    MembershipAssignmentSerializer
):

    email = serializers.EmailField(
        max_length=254,
    )

    temporary_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=4096,
    )

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):

        attrs = super().validate(attrs)

        if not (
            attrs.get("role_id")
            or attrs.get("role")
        ):
            raise serializers.ValidationError({
                "role_id": "Select a valid role."
            })

        return attrs


class MembershipUpdateSerializer(
    MembershipAssignmentSerializer
):

    is_active = serializers.BooleanField(
        required=False,
    )

    def validate(self, attrs):

        attrs = super().validate(attrs)

        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one field to update."
            )

        if (
            "role_id" in attrs
            and attrs["role_id"] is None
            and "role" not in attrs
        ):
            raise serializers.ValidationError({
                "role_id": "Select a valid role."
            })

        return attrs


class MembershipSerializer(
    serializers.ModelSerializer
):

    email = serializers.EmailField(
        source="user.email",
        read_only=True,
    )

    role_id = serializers.IntegerField(
        source="role_config_id",
        read_only=True,
        allow_null=True,
    )

    role_code = serializers.CharField(
        read_only=True,
    )

    role_name = serializers.CharField(
        read_only=True,
    )

    all_branches = serializers.SerializerMethodField()

    branch_ids = serializers.SerializerMethodField()

    branches = serializers.SerializerMethodField()

    class Meta:

        model = Membership

        fields = (
            "id",
            "user",
            "email",
            "business",
            "role",
            "role_id",
            "role_code",
            "role_name",
            "is_active",
            "branch",
            "all_branches",
            "branch_ids",
            "branches",
        )

        read_only_fields = fields

    def get_all_branches(self, member):

        return (
            is_business_owner(member)
            or member.all_branches is True
        )

    def get_branches(self, member):

        if self.get_all_branches(member):
            return []

        return list(
            member.allowed_branches.filter(
                business_id=member.business_id,
            )
            .order_by("id")
            .values("id", "name", "slug")
        )

    def get_branch_ids(self, member):

        if self.get_all_branches(member):
            return None

        return [
            branch["id"]
            for branch in self.get_branches(member)
        ]
