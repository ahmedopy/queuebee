import uuid
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

@require_GET
def ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            if cursor.fetchone()[0]!=1: raise RuntimeError()
        key="queuebee:ready:"+uuid.uuid4().hex
        cache.set(key,1,10)
        if cache.get(key)!=1: raise RuntimeError()
        cache.delete(key)
    except Exception:
        return JsonResponse({"status":"not_ready"},status=503)
    return JsonResponse({"status":"ready"})
