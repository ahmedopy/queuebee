"""Additive service catalog API. No changes to the legacy join or ticket contracts."""
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from accounts.permissions import resolve_access, require_permission, require_business_wide_scope, require_branch, normalize_branch_id
from .configuration_views import ConfigurationView, StaleConfiguration, branch_payload, snapshot
from .models import Business, Branch, Service, BranchService, ServiceCategory, ServiceProfile, BranchServiceProfile, ServicePackage
from .services import require_active_subscription
from .views import Conflict


class Input(serializers.Serializer):
    def to_internal_value(self, data):
        if not hasattr(data, "keys"):
            raise ValidationError("Expected an object.")
        unknown = set(data) - set(self.fields)
        if unknown:
            raise ValidationError({k: "Unknown field." for k in sorted(unknown)})
        return super().to_internal_value(data)


class CategoryInput(Input):
    name = serializers.CharField(max_length=100)
    parent_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    is_active = serializers.BooleanField(required=False)
    revision = serializers.IntegerField(min_value=0, required=False)


class ProfileInput(Input):
    revision = serializers.IntegerField(min_value=0)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), allow_null=True, required=False)
    duration_minutes = serializers.IntegerField(min_value=1, max_value=10080, allow_null=True, required=False)


class MasterProfileInput(ProfileInput):
    category_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)


class PackageInput(Input):
    name = serializers.CharField(max_length=120)
    service_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=2, max_length=100)
    branch_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=100)
    discount_type = serializers.ChoiceField(choices=("fixed", "percentage"))
    discount_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    valid_from = serializers.DateField(required=False, allow_null=True)
    valid_until = serializers.DateField(required=False, allow_null=True)
    display_order = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    highlighted = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)
    revision = serializers.IntegerField(min_value=0, required=False)

    def validate(self, attrs):
        for key in ("service_ids", "branch_ids"):
            if key in attrs and len(attrs[key]) != len(set(attrs[key])):
                raise ValidationError({key: "Duplicate IDs are not allowed."})
        return attrs


def access_for(request, action="view", global_scope=False):
    access = resolve_access(request)
    require_permission(access, "services", action)
    if global_scope:
        require_business_wide_scope(access)
    return access


def lock_business(request, global_scope=False):
    access = access_for(request, "edit", global_scope)
    business = get_object_or_404(Business.objects.select_for_update(), pk=access.business_id)
    access = access_for(request, "edit", global_scope)
    require_active_subscription(business)
    return business, access


def parsed(cls, request, partial=False):
    s = cls(data=request.data, partial=partial)
    s.is_valid(raise_exception=True)
    return s.validated_data


def revision_check(data, record):
    expected = record.revision if record else 0
    if data.pop("revision", None) != expected:
        raise StaleConfiguration()


def paginated(view, request, qs, transform):
    paginator = PageNumberPagination()
    rows = paginator.paginate_queryset(qs, request, view=view)
    return paginator.get_paginated_response([transform(row) for row in rows])


def category_data(row):
    return {"id": row.pk, "name": row.name, "parent_id": row.parent_id, "is_active": row.is_active, "revision": row.revision}


class CategoryList(ConfigurationView):
    def get(self, request):
        access = access_for(request, global_scope=True)
        return paginated(self, request, ServiceCategory.objects.filter(business_id=access.business_id), category_data)

    @transaction.atomic
    def post(self, request):
        business, _ = lock_business(request, True)
        data = parsed(CategoryInput, request)
        if "revision" in data:
            raise ValidationError({"revision": "Not accepted on create."})
        parent_id = data.get("parent_id")
        if parent_id and not ServiceCategory.objects.filter(pk=parent_id, business=business, parent__isnull=True, is_active=True).exists():
            raise ValidationError({"parent_id": "Choose an active root category in this business."})
        try:
            with transaction.atomic():
                row = ServiceCategory.objects.create(business=business, **data)
        except IntegrityError as exc:
            raise Conflict("Category already exists.") from exc
        return Response(category_data(row), status=201)


class CategoryDetail(ConfigurationView):
    def get(self, request, pk):
        access = access_for(request, global_scope=True)
        return Response(category_data(get_object_or_404(ServiceCategory, business_id=access.business_id, pk=pk)))

    @transaction.atomic
    def patch(self, request, pk):
        business, _ = lock_business(request, True)
        row = get_object_or_404(ServiceCategory, business=business, pk=pk)
        data = parsed(CategoryInput, request, partial=True)
        revision_check(data, row)
        if "parent_id" in data and data.pop("parent_id") != row.parent_id:
            raise ValidationError({"parent_id": "Parent cannot be changed after creation."})
        if data.get("is_active") is True and row.parent_id and not row.parent.is_active:
            raise ValidationError({"is_active": "Parent category is inactive."})
        if data.get("is_active") is False and row.subcategories.filter(is_active=True).exists():
            raise ValidationError({"is_active": "Pause active subcategories first."})
        if not data:
            return Response(category_data(row))
        for key, value in data.items():
            setattr(row, key, value)
        row.revision += 1
        try:
            with transaction.atomic():
                row.save()
        except IntegrityError as exc:
            raise Conflict("Category already exists.") from exc
        return Response(category_data(row))


def service_for(access, pk):
    qs = Service.objects.filter(business_id=access.business_id)
    if not access.all_branches:
        qs = qs.filter(branch_services__branch_id__in=access.branch_ids or ()).distinct()
    return get_object_or_404(qs, pk=pk)


def profile_data(service):
    p = ServiceProfile.objects.filter(service=service).first()
    return {"service_id": service.pk, "revision": p.revision if p else 0,
            "category_id": p.category_id if p else None,
            "price": str(p.price) if p and p.price is not None else None,
            "duration_minutes": p.duration_minutes if p else None}


def branch_profile_data(offering):
    base = profile_data(offering.service)
    p = BranchServiceProfile.objects.filter(branch_service=offering).first()
    overrides = {"price": str(p.price) if p and p.price is not None else None,
                 "duration_minutes": p.duration_minutes if p else None}
    return {"branch_service_id": offering.pk, "revision": p.revision if p else 0,
            "master_revision": base["revision"], "overrides": overrides,
            "effective": {k: v if v is not None else base[k] for k, v in overrides.items()}}


class MasterProfile(ConfigurationView):
    def get(self, request, pk):
        return Response(profile_data(service_for(access_for(request), pk)))

    @transaction.atomic
    def patch(self, request, pk):
        business, access = lock_business(request, True)
        service = service_for(access, pk)
        row = ServiceProfile.objects.filter(service=service).first()
        data = parsed(MasterProfileInput, request)
        revision_check(data, row)
        if data.get("category_id") is not None:
            category = ServiceCategory.objects.filter(pk=data["category_id"], business=business, is_active=True).first()
            if not category or (category.parent_id and not category.parent.is_active):
                raise ValidationError({"category_id": "Choose an active category in this business."})
        if data:
            ServiceProfile.objects.update_or_create(service=service, defaults={**data, "revision": (row.revision if row else 0)+1})
        return Response(profile_data(service))


class BranchProfile(ConfigurationView):
    def offering(self, access, pk):
        qs = BranchService.objects.filter(branch__business_id=access.business_id, service__business_id=access.business_id).select_related("service", "branch")
        if not access.all_branches:
            qs = qs.filter(branch_id__in=access.branch_ids or ())
        return get_object_or_404(qs, pk=pk)

    def get(self, request, pk):
        return Response(branch_profile_data(self.offering(access_for(request), pk)))

    @transaction.atomic
    def patch(self, request, pk):
        _, access = lock_business(request)
        offering = self.offering(access, pk)
        row = BranchServiceProfile.objects.filter(branch_service=offering).first()
        data = parsed(ProfileInput, request)
        revision_check(data, row)
        if data:
            BranchServiceProfile.objects.update_or_create(branch_service=offering, defaults={**data, "revision": (row.revision if row else 0)+1})
        return Response(branch_profile_data(offering))


def package_data(row, access):
    branches = row.branches.filter(business_id=access.business_id)
    if not access.all_branches:
        branches = branches.filter(pk__in=access.branch_ids or ())
    return {"id": row.pk, "name": row.name, "revision": row.revision,
            "service_ids": list(row.services.filter(business_id=access.business_id).order_by("pk").values_list("pk", flat=True)),
            "branch_ids": list(branches.order_by("pk").values_list("pk", flat=True)),
            "discount_type": row.discount_type, "discount_value": str(row.discount_value),
            "valid_from": row.valid_from, "valid_until": row.valid_until,
            "display_order": row.display_order, "highlighted": row.highlighted, "is_active": row.is_active}


def package_queryset(access):
    qs = ServicePackage.objects.filter(business_id=access.business_id)
    if not access.all_branches:
        qs = qs.filter(branches__pk__in=access.branch_ids or (), branches__business_id=access.business_id).distinct()
    return qs


def save_package(business, data, row=None):
    if row:
        revision_check(data, row)
    elif "revision" in data:
        raise ValidationError({"revision": "Not accepted on create."})
    service_ids = data.pop("service_ids", None)
    branch_ids = data.pop("branch_ids", None)
    if service_ids is not None and Service.objects.filter(business=business, pk__in=service_ids).count() != len(service_ids):
        raise ValidationError({"service_ids": "One or more services are unavailable in this business."})
    if branch_ids is not None and Branch.objects.filter(business=business, pk__in=branch_ids).count() != len(branch_ids):
        raise ValidationError({"branch_ids": "One or more branches are unavailable in this business."})
    row = row or ServicePackage(business=business)
    for key, value in data.items():
        setattr(row, key, value)
    if row.discount_type == "percentage" and row.discount_value > 100:
        raise ValidationError({"discount_value": "Percentage cannot exceed 100."})
    if row.valid_from and row.valid_until and row.valid_from > row.valid_until:
        raise ValidationError({"valid_until": "End date cannot precede start date."})
    if row.pk:
        row.revision += 1
    row.save()
    if service_ids is not None:
        row.services.set(service_ids)
    if branch_ids is not None:
        row.branches.set(branch_ids)
    return row


class PackageList(ConfigurationView):
    def get(self, request):
        access = access_for(request)
        qs = package_queryset(access)
        if "branch" in request.query_params:
            branch_id = normalize_branch_id(request.query_params["branch"])
            require_branch(access, branch_id)
            qs = qs.filter(branches__pk=branch_id)
        return paginated(self, request, qs, lambda row: package_data(row, access))

    @transaction.atomic
    def post(self, request):
        business, access = lock_business(request, True)
        from .entitlements import require_feature
        require_feature(business,"packages")
        row = save_package(business, parsed(PackageInput, request))
        return Response(package_data(row, access), status=201)


class PackageDetail(ConfigurationView):
    def get(self, request, pk):
        access = access_for(request)
        return Response(package_data(get_object_or_404(package_queryset(access), pk=pk), access))

    @transaction.atomic
    def patch(self, request, pk):
        business, access = lock_business(request, True)
        row = get_object_or_404(package_queryset(access), pk=pk)
        from .entitlements import require_feature
        require_feature(business,"packages")
        return Response(package_data(save_package(business, parsed(PackageInput, request, partial=True), row), access))


class PackageQuote(ConfigurationView):
    def get(self, request, pk, branch_id):
        access = access_for(request)
        require_branch(access, branch_id)
        row = get_object_or_404(package_queryset(access), pk=pk, branches__pk=branch_id)
        branch = get_object_or_404(Branch, pk=branch_id, business_id=access.business_id)
        revision, defaults = snapshot(access.business_id)
        effective = branch_payload(branch, revision, defaults)["effective"]
        try:
            day = timezone.localdate(timezone=ZoneInfo(effective.get("timezone") or "Asia/Dhaka"))
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            raise ValidationError("Branch timezone unavailable.")
        from .entitlements import feature_map
        from .services import require_active_subscription
        reasons = []
        if not feature_map(require_active_subscription(branch.business).plan)["packages"]:
            reasons.append("PLAN_FEATURE_DISABLED")
        if not row.is_active:
            reasons.append("PACKAGE_PAUSED")
        if not branch.is_active:
            reasons.append("BRANCH_INACTIVE")
        if (row.valid_from and day < row.valid_from) or (row.valid_until and day > row.valid_until):
            reasons.append("OUTSIDE_VALIDITY")
        services = list(row.services.all())
        offerings = {o.service_id: o for o in BranchService.objects.filter(branch=branch, service_id__in=[s.pk for s in services]).select_related("service")}
        price, duration = Decimal("0"), 0
        known_price, known_duration = True, True
        if len(services) < 2:
            reasons.append("INVALID_PACKAGE_SERVICES")
            known_price = known_duration = False
        for service in services:
            offering = offerings.get(service.pk)
            if service.business_id != access.business_id or not offering:
                reasons.append("SERVICE_NOT_OFFERED")
                known_price = known_duration = False
                continue
            if not service.is_active or not offering.is_active:
                reasons.append("SERVICE_INACTIVE")
            p = branch_profile_data(offering)["effective"]
            if p["price"] is None:
                known_price = False
            else:
                price += Decimal(p["price"])
            if p["duration_minutes"] is None:
                known_duration = False
            else:
                duration += p["duration_minutes"]
        discount = None
        if known_price:
            discount = (price * row.discount_value / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP) if row.discount_type == "percentage" else row.discount_value
            if discount > price:
                reasons.append("DISCOUNT_EXCEEDS_TOTAL")
                discount = None
        else:
            reasons.append("PRICE_UNCONFIGURED")
        if not known_duration:
            reasons.append("DURATION_UNCONFIGURED")
        return Response({"package_id": row.pk, "branch_id": branch.pk, "package_revision": row.revision,
                         "subtotal": str(price.quantize(Decimal(".01"))) if known_price else None,
                         "discount": str(discount) if discount is not None else None,
                         "total": str(price-discount) if discount is not None else None,
                         "duration_minutes": duration if known_duration else None,
                         "catalog_eligible": not reasons, "reasons": sorted(set(reasons)),
                         "currency": "BDT", "join_enabled": False})
