import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def test_user(db):
    return User.objects.create_user(
        email="testlogin@example.com",
        password="ValidPassword123!",
        first_name="Nguyen",
        last_name="Van A",
    )


@pytest.mark.django_db
def test_login_success_sets_cookies(test_user):
    """TC-SESS-01: Đăng nhập thành công và cấp cookie sessionid, csrftoken."""
    client = APIClient()
    response = client.post(
        "/api/auth/login",
        {"email": "testlogin@example.com", "password": "ValidPassword123!"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["email"] == "testlogin@example.com"
    assert response.data["message"] == "Đăng nhập thành công"
    assert "sessionid" in response.cookies
    assert response.cookies["sessionid"]["httponly"] is True
    assert "csrftoken" in response.cookies


@pytest.mark.django_db
def test_login_invalid_password(test_user):
    """TC-SESS-02: Đăng nhập sai mật khẩu bị từ chối."""
    client = APIClient()
    response = client.post(
        "/api/auth/login",
        {"email": "testlogin@example.com", "password": "WrongPassword!"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_logout_success(test_user):
    """TC-SESS-03: Đăng xuất thành công hủy session trên server."""
    client = APIClient()
    login_res = client.post(
        "/api/auth/login",
        {"email": "testlogin@example.com", "password": "ValidPassword123!"},
        format="json",
    )
    assert login_res.status_code == status.HTTP_200_OK

    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == status.HTTP_200_OK
    assert logout_res.data["detail"] == "Đăng xuất thành công."


@pytest.mark.django_db
def test_logout_unauthenticated():
    """TC-SESS-04: Đăng xuất khi chưa đăng nhập bị từ chối."""
    client = APIClient()
    response = client.post("/api/auth/logout")
    assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
