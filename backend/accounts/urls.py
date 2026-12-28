from django.urls import path

from .views import (
    MembershipListCreate,
    MembershipDetail,
)

from .rbac_views import (
    RoleListCreate,
    RoleDetail,
    EffectivePermissions,
)


from .live_views import TeamBulk, RoleBulkDelete, StaffPerformance

urlpatterns = [
    path("memberships/bulk/", TeamBulk.as_view()),
    path("memberships/<int:member_id>/performance/", StaffPerformance.as_view()),
    path("roles/bulk-delete/", RoleBulkDelete.as_view()),

    # Existing membership endpoints.
    path(
        "memberships/",
        MembershipListCreate.as_view(),
    ),

    path(
        "memberships/<int:member_id>/",
        MembershipDetail.as_view(),
    ),

    # New v9 role endpoints.
    path(
        "roles/",
        RoleListCreate.as_view(),
        name="role-list-create",
    ),

    path(
        "roles/<int:role_id>/",
        RoleDetail.as_view(),
        name="role-detail",
    ),
    # ধরো Owner একটি Branch Supervisor role তৈরি করেছেন এবং সেই member-কে দুইটি branch assign করেছেন।
    # GET /api/v1/permissions/effective/?business=7
    path(
        "permissions/effective/",
        EffectivePermissions.as_view(),
        name="effective-permissions",
    ),
]