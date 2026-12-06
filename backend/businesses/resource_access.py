from django.shortcuts import get_object_or_404
from django.db.models import F
from django.utils.cache import patch_cache_control

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication

from accounts.permissions import (
    WorkspaceAccess,
    resolve_access,
    has_permission,
    require_permission,
    action_for_method,
    scoped_queryset,
)

from .models import (
    Business,
    Branch,
    Service,
    Counter,
    BranchService,
)


class BranchLookupSerializer(serializers.ModelSerializer):

    class Meta:
        model = Branch
        fields = ("id", "name", "slug", "is_active")
        read_only_fields = fields


class CounterLookupSerializer(serializers.ModelSerializer):

    class Meta:
        model = Counter
        fields = ("id", "number", "label", "branch")
        read_only_fields = fields


class OperationalCounterSerializer(serializers.ModelSerializer):

    class Meta:
        model = Counter

        fields = (
            "id",
            "number",
            "label",
            "branch",
            "is_active",
            "is_open",
        )

        read_only_fields = fields


class ResourceScopeMixin:

    authentication_classes = [SessionAuthentication]
    permission_classes = [WorkspaceAccess]

    lookup_url_kwarg = "object_id"

    permission_page = None
    lookup_kind = None

    def initial(self, request, *args, **kwargs):

        super().initial(request, *args, **kwargs)

        self._rbac_access = resolve_access(request)
        self._read_mode = None

        access = self._rbac_access

        action = (
            "view"
            if request.method == "OPTIONS"
            else action_for_method(request.method)
        )

        if has_permission(
            access,
            self.permission_page,
            action,
        ):
            return

        # Read-only dependencies for existing UI pages.
        # These never authorize mutations.

        if request.method in ("GET", "HEAD"):

            if self.lookup_kind == "branch":

                allowed = any(
                    has_permission(access, page, "view")
                    for page in (
                        "queue",
                        "services",
                        "counters",
                        "reports",
                        "team",
                    )
                )

                if allowed:
                    self._read_mode = "branch_lookup"
                    return

            if self.lookup_kind == "counter":

                if has_permission(access, "queue", "view"):

                    self._read_mode = "operational_counter"
                    return

                if has_permission(access, "services", "view"):

                    self._read_mode = "counter_lookup"
                    return

        require_permission(
            access,
            self.permission_page,
            action,
        )

    def workspace(self):

        access = self._rbac_access

        business = get_object_or_404(
            Business,
            pk=access.business_id,
        )

        return business, access

    def restrict_branch(self, queryset, access, path):

        business_paths = {
            "id": "business_id",
            "branch_id": "branch__business_id",
            "counter__branch_id": "counter__business_id",
        }

        return scoped_queryset(
            queryset,
            access,
            business_path=business_paths[path],
            branch_path=path,
        )

    def restrict_catalog(self, queryset, access):

        queryset = queryset.filter(
            business_id=access.business_id,
        )

        if access.branch_ids == ():
            return queryset.none()

        return queryset

    def get_serializer_class(self):

        mode = getattr(self, "_read_mode", None)

        if mode == "branch_lookup":
            return BranchLookupSerializer

        if mode == "counter_lookup":
            return CounterLookupSerializer

        if mode == "operational_counter":
            return OperationalCounterSerializer

        return super().get_serializer_class()

    def get_serializer(self, *args, **kwargs):

        serializer = super().get_serializer(
            *args, **kwargs
        )

        access = getattr(self, "_rbac_access", None)

        if access is None:
            return serializer

        fields = getattr(serializer, "fields", {})

        # Restrict writable relational lookups BEFORE
        # serializer validation. Foreign-tenant IDs
        # never become valid referenced objects.

        if "branch" in fields:

            field = fields["branch"]

            if (
                not field.read_only
                and hasattr(field, "queryset")
            ):
                field.queryset = scoped_queryset(
                    Branch.objects.all(),
                    access,
                    business_path="business_id",
                    branch_path="pk",
                )

        if "service" in fields:

            field = fields["service"]

            if (
                not field.read_only
                and hasattr(field, "queryset")
            ):
                field.queryset = self.restrict_catalog(
                    Service.objects.all(),
                    access,
                )

        if "counter" in fields:

            field = fields["counter"]

            if (
                not field.read_only
                and hasattr(field, "queryset")
            ):
                queryset = Counter.objects.filter(
                    business_id=access.business_id,
                )

                field.queryset = scoped_queryset(
                    queryset,
                    access,
                    business_path="business_id",
                    branch_path="branch_id",
                )

        if "branch_service" in fields:

            field = fields["branch_service"]

            if (
                not field.read_only
                and hasattr(field, "queryset")
            ):
                queryset = BranchService.objects.filter(
                    service__business_id=access.business_id,
                )

                field.queryset = scoped_queryset(
                    queryset,
                    access,
                    business_path="branch__business_id",
                    branch_path="branch_id",
                )

        return serializer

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