import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def existing_user(db):
    return User.objects.create_user(
        email="existing@example.com",
        password="ValidPassword123!",
    )


@pytest.mark.django_db
def test_register_success_with_confirmations():
    """TC-REG-01: Đăng ký thành công với thông tin đầy đủ và confirmations."""
    client = APIClient()
    payload = {
        "email": "newuser@example.com",
        "password": "StrongPassword123!",
        "first_name": "Tran",
        "last_name": "Van B",
        "confirmations": ["terms_of_service", "privacy_policy"],
    }
    response = client.post("/api/auth/register", payload, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["email"] == "newuser@example.com"
    assert response.data["first_name"] == "Tran"
    assert response.data["last_name"] == "Van B"
    assert response.data["message"] == "Đăng ký tài khoản thành công"

    user = User.objects.get(email="newuser@example.com")
    assert user.check_password("StrongPassword123!")


@pytest.mark.django_db
def test_register_duplicate_email(existing_user):
    """TC-REG-02: Đăng ký trùng email bị từ chối với thông báo lỗi thích hợp."""
    client = APIClient()
    payload = {
        "email": "existing@example.com",
        "password": "StrongPassword123!",
    }
    response = client.post("/api/auth/register", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "email" in response.data


@pytest.mark.django_db
def test_register_weak_password():
    """Kiểm tra đăng ký với mật khẩu yếu/ngắn bị từ chối."""
    client = APIClient()
    payload = {
        "email": "weak@example.com",
        "password": "123",
    }
    response = client.post("/api/auth/register", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in response.data
