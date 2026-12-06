from django.utils.cache import patch_cache_control

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Membership

from accounts.permissions import (
    RBACDenied,
    resolve_member_access,
    effective_access_payload,
)


class SwitchBusinessSerializer(serializers.Serializer):

    business_id = serializers.IntegerField(
        min_value=1,
        max_value=9223372036854775807,
    )

    def to_internal_value(self, data):

        if isinstance(data, dict):

            unknown = set(data) - {"business_id"}

            if unknown:

                raise serializers.ValidationError({
                    field: "This field is not allowed."
                    for field in sorted(unknown)
                })

            if isinstance(data.get("business_id"), bool):

                raise serializers.ValidationError({
                    "business_id": "Invalid business ID."
                })

        return super().to_internal_value(data)


class SwitchBusinessView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):

        if not request.user.is_active:

            raise RBACDenied(
                "This account is inactive."
            )

        if request.user.must_change_password:

            raise RBACDenied(
                "Change your temporary password first.",
                code="PASSWORD_CHANGE_REQUIRED",
            )

        serializer = SwitchBusinessSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        business_id = serializer.validated_data[
            "business_id"
        ]

        member = (
            Membership.objects
            .select_related(
                "business",
                "role_config",
            )
            .filter(
                user=request.user,
                business_id=business_id,
                is_active=True,
            )
            .first()
        )

        if member is None:

            raise RBACDenied(
                "You are not authorized for this business.",
                code="TENANT_FORBIDDEN",
            )

        # Resolve the TARGET membership.
        # Never reuse the role of the current business.
        access = resolve_member_access(member)

        # Only change the session after successful checks.
        request.session["business_id"] = member.business_id

        return Response({
            "business_id": member.business_id,
            **effective_access_payload(access),
        })

    def finalize_response(
        self,
        request,
        response,
        *args,
        **kwargs,
    ):

        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        patch_cache_control(
            response,
            private=True,
            no_store=True,
        )

        return response