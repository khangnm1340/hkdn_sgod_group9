import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def pwd_user(db):
    return User.objects.create_user(
        email="pwduser@example.com",
        password="CurrentPassword123!",
        first_name="Pwd",
        last_name="Tester",
    )


@pytest.mark.django_db
def test_password_change_success(pwd_user):
    """TC-PWD-01: Đổi mật khẩu thành công và duy trì session."""
    client = APIClient()
    client.force_authenticate(user=pwd_user)

    payload = {
        "old_password": "CurrentPassword123!",
        "new_password": "NewStrongPassword456!",
    }
    response = client.post("/api/auth/password/change", payload, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["detail"] == "Đổi mật khẩu thành công."

    pwd_user.refresh_from_db()
    assert pwd_user.check_password("NewStrongPassword456!")


@pytest.mark.django_db
def test_password_change_wrong_old_password(pwd_user):
    """TC-PWD-02: Đổi mật khẩu với mật khẩu cũ sai bị từ chối."""
    client = APIClient()
    client.force_authenticate(user=pwd_user)

    payload = {
        "old_password": "WrongCurrentPassword!",
        "new_password": "NewStrongPassword456!",
    }
    response = client.post("/api/auth/password/change", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_password_change_same_password(pwd_user):
    """TC-PWD-03: Mật khẩu mới trùng mật khẩu cũ bị từ chối."""
    client = APIClient()
    client.force_authenticate(user=pwd_user)

    payload = {
        "old_password": "CurrentPassword123!",
        "new_password": "CurrentPassword123!",
    }
    response = client.post("/api/auth/password/change", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_password_reset_request_existing_email(pwd_user):
    """TC-RST-01: Yêu cầu đặt lại mật khẩu với email hợp lệ gửi mail thành công."""
    client = APIClient()
    response = client.post(
        "/api/auth/password/reset",
        {"email": "pwduser@example.com"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert len(mail.outbox) == 1
    assert "pwduser@example.com" in mail.outbox[0].to
    assert "uid=" in mail.outbox[0].body


@pytest.mark.django_db
def test_password_reset_request_nonexistent_email():
    """TC-RST-02: Yêu cầu reset mật khẩu email không tồn tại vẫn trả về 200 OK (Chống User Enumeration)."""
    client = APIClient()
    response = client.post(
        "/api/auth/password/reset",
        {"email": "unknown@example.com"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_password_reset_confirm_success(pwd_user):
    """TC-RST-03: Xác nhận reset mật khẩu với token và uid hợp lệ."""
    uid = urlsafe_base64_encode(force_bytes(pwd_user.pk))
    token = default_token_generator.make_token(pwd_user)

    client = APIClient()
    payload = {
        "uid": uid,
        "token": token,
        "new_password": "BrandNewPassword789!",
    }
    response = client.post("/api/auth/password/reset/confirm", payload, format="json")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["detail"] == "Đặt lại mật khẩu thành công."

    pwd_user.refresh_from_db()
    assert pwd_user.check_password("BrandNewPassword789!")


@pytest.mark.django_db
def test_password_reset_confirm_invalid_token(pwd_user):
    """TC-RST-04: Xác nhận reset mật khẩu với token giả mạo bị từ chối."""
    uid = urlsafe_base64_encode(force_bytes(pwd_user.pk))
    token = "fake-invalid-token"

    client = APIClient()
    payload = {
        "uid": uid,
        "token": token,
        "new_password": "BrandNewPassword789!",
    }
    response = client.post("/api/auth/password/reset/confirm", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
