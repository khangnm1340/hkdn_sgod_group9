"""Return errors in the shape documented in docs/database-and-api-spec.md section 4:

    {"error": {"code": "...", "message": "...", "details": {...}}}
"""

from django.http import Http404
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        code = "validation_error"
        message = "The request contains invalid data."
        details = response.data
        if not isinstance(details, dict):
            details = {"non_field_errors": details}
    else:
        if isinstance(exc, Http404):
            code = "not_found"
        else:
            code = getattr(exc, "default_code", "error")
        message = str(response.data.get("detail", "Request failed."))
        details = {}

    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response