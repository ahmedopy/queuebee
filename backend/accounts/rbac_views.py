
from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control

from rest_framework import status
from rest_framework.authentication import (
    SessionAuthentication,
)
from rest_framework.exceptions import (
    APIException,
    ValidationError,
)
from rest_framework.pagination import (
    PageNumberPagination,
)
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from businesses.models import Business

from .models import BusinessRole, Membership

from .permissions import (
    WorkspaceAccess,
    RBACDenied,
    resolve_access,
    require_owner,
    effective_access_payload,
)

from .rbac_serializers import (
    RoleSerializer,
    RoleWriteSerializer,
)

from .rbac_services import generate_role_code


# =========================================================
# 1. Standard conflict responses
# =========================================================

class RoleConflict(APIException):

    status_code = status.HTTP_409_CONFLICT

    def __init__(self, code, message):

        super().__init__(
            detail={
                "code": code,
                "detail": message,
                "fields": {},
            },
            code=code,
        )


# =========================================================
# 2. Pagination
# =========================================================

class RolePagination(PageNumberPagination):

    page_size = 100

    page_size_query_param = "page_size"

    max_page_size = 100


# =========================================================
# 3. Shared API foundation
# =========================================================

class RBACAPIView(APIView):

    authentication_classes = [
        SessionAuthentication,
    ]

    permission_classes = [
        WorkspaceAccess,
    ]

    parser_classes = [
        JSONParser,
    ]

    def finalize_response(
        self,
        request,
        response,
        *args,
        **kwargs,
    ):

        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )

        patch_cache_control(
            response,
            private=True,
            no_store=True,
        )

        return response

    def handle_exception(self, exc):

        response = super().handle_exception(exc)

        if response.status_code not in (
            400, 401, 403, 404, 409
        ):
            return response

        data = response.data

        # Preserve an already normalized error envelope.
        if (
            isinstance(data, dict)
            and "code" in data
            and "detail" in data
        ):
            data.setdefault("fields", {})
            return response

        codes = {
            400: "VALIDATION_ERROR",
            401: "AUTHENTICATION_REQUIRED",
            403: "PERMISSION_DENIED",
            404: "NOT_FOUND",
            409: "CONFLICT",
        }

        if isinstance(data, dict):

            detail = data.get("detail")

            fields = {
                key: value
                for key, value in data.items()
                if key != "detail"
            }

            if detail is None:
                detail = "Please correct the submitted information."

        else:

            detail = (
                "Please correct the submitted information."
                if response.status_code == 400
                else "Unable to complete the request."
            )

            fields = (
                {"non_field_errors": data}
                if response.status_code == 400
                else {}
            )

        response.data = {
            "code": codes[response.status_code],
            "detail": detail,
            "fields": fields,
        }

        return response

    def owner_access(self):

        return require_owner(
            resolve_access(self.request)
        )

    def locked_owner_access(self):
        """
        Caller must be inside transaction.atomic().

        Lock the selected business, then recheck
        ownership and active membership.
        """

        access = self.owner_access()

        business = get_object_or_404(
            Business.objects.select_for_update(),
            pk=access.business_id,
        )

        access = require_owner(
            resolve_access(
                self.request,
                business_id=business.pk,
            )
        )

        return business, access

    def get_role(self, access, role_id, lock=False):

        queryset = BusinessRole.objects.filter(
            business_id=access.business_id,
        )

        if lock:
            queryset = queryset.select_for_update()

        return get_object_or_404(
            queryset,
            pk=role_id,
        )


def save_role(role, **kwargs):

    try:
        role.save(**kwargs)

    except DjangoValidationError as exc:

        detail = (
            exc.message_dict
            if hasattr(exc, "message_dict")
            else exc.messages
        )

        raise ValidationError(detail) from exc


# =========================================================
# 4. List and create business roles
# =========================================================

class RoleListCreate(RBACAPIView):

    def get(self, request):

        access = self.owner_access()

        queryset = BusinessRole.objects.filter(
            business_id=access.business_id,
        ).order_by("id")

        paginator = RolePagination()

        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        serializer = RoleSerializer(
            page,
            many=True,
        )

        return paginator.get_paginated_response(
            serializer.data
        )

    def post(self, request):

        # Authorize before processing submitted data.
        self.owner_access()

        serializer = RoleWriteSerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        data = serializer.validated_data

        try:

            with transaction.atomic():

                business, access = (
                    self.locked_owner_access()
                )

                role = BusinessRole(
                    business=business,
                    code=generate_role_code(
                        business.pk,
                        data["name"],
                    ),
                    name=data["name"],
                    permissions=data["permissions"],
                    is_system=False,
                )

                save_role(role)

        except IntegrityError as exc:

            raise RoleConflict(
                "ROLE_CONFLICT",
                "Unable to create this role because "
                "of a conflicting record.",
            ) from exc

        return Response(
            RoleSerializer(role).data,
            status=status.HTTP_201_CREATED,
        )


# =========================================================
# 5. Retrieve, update and delete business roles
# =========================================================

class RoleDetail(RBACAPIView):

    def get(self, request, role_id):

        access = self.owner_access()

        role = self.get_role(
            access,
            role_id,
        )

        return Response(
            RoleSerializer(role).data
        )

    def patch(self, request, role_id):

        access = self.owner_access()

        # Tenant-scoped lookup before validation.
        self.get_role(
            access,
            role_id,
        )

        serializer = RoleWriteSerializer(
            data=request.data,
            partial=True,
        )

        serializer.is_valid(
            raise_exception=True
        )

        data = serializer.validated_data

        with transaction.atomic():

            business, access = (
                self.locked_owner_access()
            )

            role = self.get_role(
                access,
                role_id,
                lock=True,
            )

            if role.code == "OWNER":
                raise RBACDenied(
                    "OWNER permissions cannot be changed."
                )

            update_fields = ["updated_at"]

            if "name" in data:

                role.name = data["name"]

                update_fields.append("name")

            if "permissions" in data:

                role.permissions = data["permissions"]

                update_fields.append("permissions")

            save_role(
                role,
                update_fields=update_fields,
            )

        return Response(
            RoleSerializer(role).data
        )

    def delete(self, request, role_id):

        self.owner_access()

        try:

            with transaction.atomic():

                business, access = (
                    self.locked_owner_access()
                )

                role = self.get_role(
                    access,
                    role_id,
                    lock=True,
                )

                if role.is_system or role.code in (
                    "OWNER",
                    "MANAGER",
                    "STAFF",
                ):
                    raise RoleConflict(
                        "SYSTEM_ROLE_PROTECTED",
                        "System roles cannot be deleted.",
                    )

                # Includes both active and inactive
                # memberships.
                assigned = Membership.objects.filter(
                    role_config_id=role.pk,
                ).exists()

                if assigned:
                    raise RoleConflict(
                        "ROLE_IN_USE",
                        "This role is assigned to one or "
                        "more memberships.",
                    )

                role.delete()

        except ProtectedError as exc:

            raise RoleConflict(
                "ROLE_IN_USE",
                "This role is assigned to one or "
                "more memberships.",
            ) from exc

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# =========================================================
# 6. Effective permissions for current membership
# =========================================================

class EffectivePermissions(RBACAPIView):

    def get(self, request):

        access = resolve_access(request)

        return Response(
            effective_access_payload(access)
        )
