from django.contrib import admin
from django.http import JsonResponse
from .readiness import ready
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", lambda request: JsonResponse({"status": "ok"})),
    path("ready/", ready),
    path("api/v1/", include("coreauth.urls")),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("businesses.urls")),
    path("api/v1/", include("businesses.configuration_urls")),
    path("api/v1/", include("businesses.catalog_urls")),
    path("api/v1/", include("businesses.operational_urls")),
    path("api/v1/", include("businesses.setup_urls")),
    path("api/v1/", include("queues.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
