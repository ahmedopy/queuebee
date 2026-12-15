from django.contrib import admin
from django.http import JsonResponse
from django.db import connection
from django.core.cache import cache
from django.views.decorators.http import require_GET
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        cache.set("deployment-health", "ok", timeout=15)
        if cache.get("deployment-health") != "ok":
            raise RuntimeError("cache unavailable")
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health),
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
