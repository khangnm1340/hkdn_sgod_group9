from django.conf import settings
from rest_framework.test import APIClient


def test_session_cookie_settings():
    """Kiểm tra cấu hình Cookie Session tuân thủ bảo mật."""
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.SESSION_COOKIE_AGE == 60 * 60 * 24 * 7


def test_csrf_cookie_settings():
    """Kiểm tra cấu hình CSRF Cookie cho phép frontend đọc token."""
    assert settings.CSRF_COOKIE_HTTPONLY is False
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"
    assert "http://localhost:5173" in settings.CSRF_TRUSTED_ORIGINS


def test_cors_settings():
    """Kiểm tra cấu hình CORS chấp nhận credentials từ frontend."""
    assert settings.CORS_ALLOW_CREDENTIALS is True
    assert "http://localhost:5173" in settings.CORS_ALLOWED_ORIGINS
    assert "X-CSRFToken" in settings.CORS_EXPOSE_HEADERS


def test_drf_authentication_classes():
    """Kiểm tra DRF sử dụng SessionAuthentication và không còn JWT."""
    auth_classes = settings.REST_FRAMEWORK.get("DEFAULT_AUTHENTICATION_CLASSES", ())
    assert "rest_framework.authentication.SessionAuthentication" in auth_classes
    assert not any("jwt" in auth_class.lower() for auth_class in auth_classes)
    assert not hasattr(settings, "SIMPLE_JWT")


def test_unauthenticated_access_rejected():
    """Kiểm tra endpoint yêu cầu xác thực sẽ từ chối request unauthenticated."""
    client = APIClient()
    response = client.get("/api/v1/auth/me/")
    # SessionAuthentication returns 403 Forbidden when CSRF/Auth fails or unauthenticated
    assert response.status_code in (401, 403)
