from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User
from .forms import QueueBeeUserChangeForm, QueueBeeUserCreationForm


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = QueueBeeUserChangeForm
    add_form = QueueBeeUserCreationForm
    list_display = ("email", "first_name", "last_name", "is_active", "must_change_password")
    ordering = ("email",)
    search_fields = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "must_change_password", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "password1", "password2")}),)
