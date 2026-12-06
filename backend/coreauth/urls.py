
from django.urls import path
from .profile import ProfileUpdateView, ProfileAvatarView
from .workspace import SwitchBusinessView

from .views import (
    RegisterBusinessView,
    LoginView,
    LogoutView,
    MeView,
    CsrfView,
    ChangePasswordView,
)


urlpatterns = [
    path(
        "auth/register-business/",
        RegisterBusinessView.as_view(),
        name="register-business",
    ),

    path(
        "auth/login/",
        LoginView.as_view(),
        name="login",
    ),

    path(
        "auth/logout/",
        LogoutView.as_view(),
        name="logout",
    ),

    path(
        "auth/me/",
        MeView.as_view(),
        name="me",
    ),

    path(
        "auth/csrf/",
        CsrfView.as_view(),
        name="csrf",
    ),

    path(
        "auth/change-password/",
        ChangePasswordView.as_view(),
        name="change-password",
    ),
    
    path(
    "auth/profile/",
    ProfileUpdateView.as_view(),
    name="auth-profile",
    ),
    
    path(
        "auth/avatar/",
        ProfileAvatarView.as_view(),
        name="auth-avatar",
    ),
    
    path(
    "auth/switch-business/",
    SwitchBusinessView.as_view(),
    name="switch-business",
    ),
]

