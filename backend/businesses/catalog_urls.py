from django.urls import path
from . import catalog_views as v
urlpatterns = [
    path("service-categories/", v.CategoryList.as_view()),
    path("service-categories/<int:pk>/", v.CategoryDetail.as_view()),
    path("services/<int:pk>/profile/", v.MasterProfile.as_view()),
    path("branch-services/<int:pk>/profile/", v.BranchProfile.as_view()),
    path("service-packages/", v.PackageList.as_view()),
    path("service-packages/<int:pk>/", v.PackageDetail.as_view()),
    path("service-packages/<int:pk>/branches/<int:branch_id>/quote/", v.PackageQuote.as_view()),
]
