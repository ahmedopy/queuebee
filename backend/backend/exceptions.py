from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(response.data, dict) and "code" in response.data and "detail" in response.data:
        return response
    code = getattr(exc, "default_code", "api_error")
    detail = response.data
    if isinstance(detail, dict):
        detail = detail.get("detail", detail)
    response.data = {"code": str(code).upper(), "detail": detail}
    return response
