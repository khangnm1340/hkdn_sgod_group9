"""Map DRF errors onto the documented error shape (spec section 4).

The database (PostgreSQL) being unreachable or the storage folder not being
writable becomes a clear 503 instead of a 500 page.
"""

import errno
import logging
import os

from django.conf import settings
from django.db import OperationalError
from rest_framework.response import Response
from rest_framework.views import exception_handler

log = logging.getLogger(__name__)


def _storage_error(exc) -> str | None:
    """Name of the storage that failed, or None if ``exc`` is not a storage error."""
    if isinstance(exc, OperationalError):  # connection refused, wrong password, database missing…
        return "PostgreSQL"
    if isinstance(exc, PermissionError) or getattr(exc, "errno", None) == errno.ENOSPC:  # folder not writable / disk full
        return "thư mục storage"
    return None


def _origin(exc) -> str:
    """Where ``exc`` was raised: innermost frame, plus the innermost frame of this project's code."""
    base = os.path.normcase(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    inner = ours = "?"
    tb = exc.__traceback__
    while tb is not None:
        fn = tb.tb_frame.f_code.co_filename
        here = f"{os.path.basename(fn)}:{tb.tb_lineno} {tb.tb_frame.f_code.co_name}()"
        inner = here
        norm = os.path.normcase(os.path.abspath(fn))
        if norm.startswith(base) and ".venv" not in norm and "site-packages" not in norm:
            ours = here
        tb = tb.tb_next
    return inner if inner == ours else f"{ours} → {inner}"


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        store = _storage_error(exc)
        if store is None:
            # Unexpected bug: log the traceback and still answer in JSON so the UI shows the reason.
            log.exception("Unhandled error in %s", context.get("view").__class__.__name__)
            detail = f"{type(exc).__name__}: {exc}" if settings.DEBUG else "Xem log của backend."
            return Response({"error": {"code": "server_error", "message": f"Lỗi máy chủ — {detail}"}}, status=500)
        log.exception("%s unavailable", store)
        return Response({"error": {
            "code": "storage_unavailable",
            "message": f"Không dùng được {store} ({type(exc).__name__}: {str(exc)[:200]}). "
                       + ("Kiểm tra PostgreSQL đang chạy và DATABASE_URL trong file .env ở thư mục gốc dự án."
                          if store == "PostgreSQL" else
                          f"Kiểm tra thư mục STORAGE_DIR ({settings.STORAGE_DIR}) tồn tại và ghi được."),
        }}, status=503)
    if "error" in (response.data or {}):
        return response
    data = response.data
    if response.status_code == 400:
        code, message, details = "validation_error", "The request contains invalid data.", data
    else:
        code = {401: "not_authenticated", 403: "permission_denied", 404: "not_found"}.get(
            response.status_code, "error"
        )
        message = data.get("detail", "Request failed.") if isinstance(data, dict) else "Request failed."
        if response.status_code == 404:
            log.warning("404 in %s %s", context["request"].method, context["request"].path, exc_info=exc)
            message = (f"Not found: {context['request'].method} {context['request'].path} "
                       f"[backend PID {os.getpid()}, view {type(context.get('view')).__name__}, {_origin(exc)}]")
        details = None
    body = {"code": code, "message": str(message)}
    if details is not None:
        body["details"] = details
    response.data = {"error": body}
    return response
