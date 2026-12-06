from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from .profile import profile_data
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from accounts.models import Membership
from businesses.models import Business
from businesses.services import build_business
from .serializers import (
    OwnerRegistrationSerializer,
    LoginSerializer,
    ChangePasswordSerializer,
)
from django.utils.cache import patch_cache_control
from accounts.serializers import MembershipSerializer
from accounts.permissions import (
    RBACDenied,
    resolve_member_access,
)


class LoginRateLimit(AnonRateThrottle):
    rate = "10/min"


@method_decorator(csrf_protect, name="dispatch")
class RegisterBusinessView(generics.CreateAPIView):
    serializer_class = OwnerRegistrationSerializer
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateLimit]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        User = get_user_model()

        with transaction.atomic():
            if User.objects.filter(email__iexact=data["email"]).exists():
                raise ValidationError({"email": "Email already exists."})

            user = User.objects.create_user(
                email=data["email"],
                password=data["password"],
            )
            business = build_business(
                user,
                name=data["business_name"],
                slug=data["business_slug"],
                plan_code=data["plan_code"],
            )

        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session["business_id"] = business.id

        return Response(
            {
                "id": user.id,
                "email": user.email,
                "business": {
                    "id": business.id,
                    "name": business.name,
                    "slug": business.slug,
                    "business_code": business.business_code,
                    "status": "ACTIVE",
                },
                "subscription": {
                    "id": business.subscription.id,
                    "business": business.id,
                    "plan_code": data["plan_code"],
                    "status": "ACTIVE",
                },
                "plan_code": data["plan_code"],
            },
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(generics.GenericAPIView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LoginRateLimit]

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        business_code = data["business_code"].strip().upper()
        email = data["email"].strip().lower()

        business = Business.objects.filter(
            business_code__iexact=business_code
        ).first()
        user = authenticate(
            request,
            username=email,
            password=data["password"],
        )

        if (
            business is None
            or user is None
            or not user.is_active
            or not Membership.objects.filter(
                user=user,
                business=business,
                is_active=True,
            ).exists()
        ):
            return Response(
                {"code": "INVALID_CREDENTIALS", "detail": "Invalid credentials."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request, user)
        request.session["business_id"] = business.id

        return Response(
            {
                "id": user.id,
                "email": user.email,
                "business_id": business.id,
                "must_change_password": user.must_change_password,
            }
        )



class MeView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        memberships = (
            Membership.objects
            .filter(
                user=request.user,
                is_active=True,
            )
            .select_related(
                "user",
                "business",
                "role_config",
            )
            .order_by("id")
        )

        rows = []

        for member in memberships:

            try:

                access = resolve_member_access(member)

            except RBACDenied:

                # Do not expose malformed role or
                # cross-tenant configuration.
                # Personal profile access must remain available.
                continue

            row = dict(
                MembershipSerializer(member).data
            )

            # Effective scope overrides legacy fields.
            row["role_id"] = access.role_id
            row["role_code"] = access.role_code
            row["role_name"] = access.role_name
            row["all_branches"] = access.all_branches

            row["branch_ids"] = (
                None
                if access.all_branches
                else list(access.branch_ids or ())
            )

            allowed_ids = set(
                access.branch_ids or ()
            )

            row["branches"] = [
                branch
                for branch in row["branches"]
                if branch["id"] in allowed_ids
            ]

            row["branch"] = (
                next(iter(allowed_ids))
                if len(allowed_ids) == 1
                and not access.all_branches
                else None
            )

            rows.append(row)

        response = Response({
            **profile_data(request.user),

            "must_change_password": (
                request.user.must_change_password
            ),

            "business_id": request.session.get(
                "business_id"
            ),

            "memberships": rows,
        })

        patch_cache_control(
            response,
            private=True,
            no_store=True,
        )

        return response

@method_decorator(csrf_protect, name="dispatch")
class ChangePasswordView(generics.GenericAPIView):
    serializer_class = ChangePasswordSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = request.user

        # Verify current password.
        if not user.check_password(data["current_password"]):
            raise ValidationError({
                "current_password": "Current password is incorrect."
            })

        # Prevent reuse of the current password.
        if user.check_password(data["new_password"]):
            raise ValidationError({
                "new_password": (
                    "New password must be different from "
                    "your current password."
                )
            })

        with transaction.atomic():
            user.set_password(data["new_password"])
            user.must_change_password = False
            user.save(update_fields=[
                "password",
                "must_change_password",
            ])

        update_session_auth_hash(request, user)

        return Response({"detail": "Password changed."})



@method_decorator(csrf_protect, name="dispatch")
class LogoutView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({"detail": "Logged out."})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"detail": "CSRF cookie set."})
