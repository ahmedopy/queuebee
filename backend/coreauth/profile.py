
import logging
import warnings
from io import BytesIO
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.http import FileResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


logger = logging.getLogger(__name__)

MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 4096
AVATAR_OUTPUT_SIZE = 512
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class DuplicateEmail(Exception):
    pass


def profile_data(user):
    avatar_url = None

    if user.avatar:
        version = user.avatar.name.rsplit("/", 1)[-1]

        avatar_url = (
            f"{reverse('auth-avatar')}?v={version}"
        )

    return {
        "id": user.id,
        "name": user.get_full_name(),
        "email": user.email,
        "avatar_url": avatar_url,
    }


def cleanup_unused_avatar(storage, name):
    if not name:
        return

    try:
        User = get_user_model()

        if not User.objects.filter(avatar=name).exists():
            storage.delete(name)

    except Exception:
        logger.exception(
            "Unable to clean up unused profile avatar."
        )


class ProfileUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=80,
        allow_blank=True,
        required=False,
        trim_whitespace=True,
    )

    email = serializers.EmailField(
        max_length=254,
        required=False,
    )

    avatar = serializers.FileField(
        required=False,
        allow_empty_file=False,
    )

    remove_avatar = serializers.BooleanField(
        required=False,
    )

    def to_internal_value(self, data):
        allowed_fields = set(self.fields.keys())
        unknown_fields = set(data.keys()) - allowed_fields

        if unknown_fields:
            raise serializers.ValidationError({
                field: ["This field is not allowed."]
                for field in sorted(unknown_fields)
            })

        return super().to_internal_value(data)

    def validate_email(self, value):
        return value.strip().lower()

    def validate_avatar(self, value):
        if value.size > MAX_AVATAR_BYTES:
            raise serializers.ValidationError(
                "The profile image must not exceed 2 MB."
            )

        try:
            with warnings.catch_warnings():
                warnings.simplefilter(
                    "error",
                    Image.DecompressionBombWarning,
                )

                value.seek(0)

                with Image.open(value) as source:
                    if source.format not in ALLOWED_IMAGE_FORMATS:
                        raise serializers.ValidationError(
                            "Only JPEG, PNG and WebP images are allowed."
                        )

                    width, height = source.size

                    if (
                        width > MAX_IMAGE_DIMENSION
                        or height > MAX_IMAGE_DIMENSION
                    ):
                        raise serializers.ValidationError(
                            "Image dimensions must not exceed "
                            "4096 x 4096 pixels."
                        )

                    source.verify()

                value.seek(0)

                with Image.open(value) as source:
                    source.load()

                    image = ImageOps.exif_transpose(source)

                    image.thumbnail(
                        (AVATAR_OUTPUT_SIZE, AVATAR_OUTPUT_SIZE),
                        Image.Resampling.LANCZOS,
                    )

                    has_alpha = (
                        "A" in image.getbands()
                        or "transparency" in image.info
                    )

                    mode = "RGBA" if has_alpha else "RGB"

                    image = image.convert(mode)

                    # Create a clean image without uploaded metadata.
                    clean_image = Image.new(mode, image.size)
                    clean_image.paste(image)

                    output = BytesIO()

                    clean_image.save(
                        output,
                        format="WEBP",
                        quality=85,
                        method=4,
                    )

                    return ContentFile(
                        output.getvalue(),
                        name=f"{uuid4().hex}.webp",
                    )

        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            OSError,
            SyntaxError,
            ValueError,
        ):
            raise serializers.ValidationError(
                "Upload a valid JPEG, PNG or WebP image."
            )

    def validate(self, attrs):
        if (
            attrs.get("avatar") is not None
            and attrs.get("remove_avatar")
        ):
            raise serializers.ValidationError({
                "avatar": [
                    "Cannot upload and remove an avatar together."
                ]
            })

        return attrs


def duplicate_email_response():
    return Response(
        {
            "code": "EMAIL_EXISTS",
            "detail": "This email address is already registered.",
            "fields": {
                "email": [
                    "This email address is already registered."
                ]
            },
        },
        status=status.HTTP_409_CONFLICT,
    )


@method_decorator(transaction.non_atomic_requests, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class ProfileUpdateView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def patch(self, request):
        serializer = ProfileUpdateSerializer(
            data=request.data,
            partial=True,
        )

        if not serializer.is_valid():
            return Response(
                {
                    "code": "VALIDATION_ERROR",
                    "detail": (
                        "Please correct your profile information."
                    ),
                    "fields": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        User = get_user_model()

        storage = User._meta.get_field("avatar").storage
        new_avatar_name = None

        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(
                    pk=request.user.pk
                )

                update_fields = []
                old_avatar_name = (
                    user.avatar.name if user.avatar else None
                )

                if "email" in data:
                    email = data["email"]

                    duplicate_exists = (
                        User.objects
                        .filter(email__iexact=email)
                        .exclude(pk=user.pk)
                        .exists()
                    )

                    if duplicate_exists:
                        raise DuplicateEmail()

                    user.email = email
                    update_fields.append("email")

                if "name" in data:
                    name_parts = data["name"].split(maxsplit=1)

                    user.first_name = (
                        name_parts[0] if name_parts else ""
                    )

                    user.last_name = (
                        name_parts[1]
                        if len(name_parts) > 1
                        else ""
                    )

                    update_fields.extend([
                        "first_name",
                        "last_name",
                    ])

                if data.get("avatar") is not None:
                    image = data["avatar"]

                    user.avatar.save(
                        image.name,
                        image,
                        save=False,
                    )

                    new_avatar_name = user.avatar.name
                    update_fields.append("avatar")

                elif data.get("remove_avatar"):
                    user.avatar = None
                    update_fields.append("avatar")

                if update_fields:
                    user.save(update_fields=update_fields)

                current_avatar_name = (
                    user.avatar.name if user.avatar else None
                )

                if (
                    old_avatar_name
                    and old_avatar_name != current_avatar_name
                ):
                    transaction.on_commit(
                        lambda name=old_avatar_name: (
                            cleanup_unused_avatar(storage, name)
                        ),
                        robust=True,
                    )

        except DuplicateEmail:
            return duplicate_email_response()

        except IntegrityError:
            cleanup_unused_avatar(storage, new_avatar_name)

            if "email" in data:
                duplicate_exists = (
                    User.objects
                    .filter(email__iexact=data["email"])
                    .exclude(pk=request.user.pk)
                    .exists()
                )

                if duplicate_exists:
                    return duplicate_email_response()

            raise

        except Exception:
            cleanup_unused_avatar(storage, new_avatar_name)
            raise

        return Response(
            profile_data(user),
            status=status.HTTP_200_OK,
        )


class ProfileAvatarView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        avatar = request.user.avatar

        if not avatar:
            return Response(
                {
                    "code": "AVATAR_NOT_FOUND",
                    "detail": "No profile image is available.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            image_file = avatar.storage.open(
                avatar.name,
                "rb",
            )

        except FileNotFoundError:
            return Response(
                {
                    "code": "AVATAR_NOT_FOUND",
                    "detail": "Profile image was not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        response = FileResponse(
            image_file,
            content_type="image/webp",
        )

        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"

        return response
