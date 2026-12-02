import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def test_user(db):
    user = User.objects.create_user(
        email="userself@example.com",
        password="ValidPassword123!",
        first_name="Nguyen",
        last_name="Van A",
    )
    group, _ = Group.objects.get_or_create(name="worker")
    user.groups.add(group)
    return user


@pytest.mark.django_db
def test_user_self_authenticated(test_user):
    """TC-SELF-01: Bootstrap hồ sơ người dùng hiện tại qua Session."""
    client = APIClient()
    # Login to create session
    login_res = client.post(
        "/api/auth/login",
        {"email": "userself@example.com", "password": "ValidPassword123!"},
        format="json",
    )
    assert login_res.status_code == status.HTTP_200_OK

    response = client.get("/api/users/self")
    assert response.status_code == status.HTTP_200_OK
    data = response.data
    assert data["email"] == "userself@example.com"
    assert data["first_name"] == "Nguyen"
    assert data["last_name"] == "Van A"
    assert "worker" in data["groups"]
    assert data["is_staff"] is False
    assert data["is_superuser"] is False
    assert data["email_verified"] is True


@pytest.mark.django_db
def test_user_self_unauthenticated():
    """TC-SELF-02: Truy cập khi chưa đăng nhập bị từ chối 401 hoặc 403."""
    client = APIClient()
    response = client.get("/api/users/self")
    assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
def test_user_self_patch(test_user):
    """TC-SELF-03: Cập nhật thông tin họ tên qua PATCH."""
    client = APIClient()
    client.post(
        "/api/auth/login",
        {"email": "userself@example.com", "password": "ValidPassword123!"},
        format="json",
    )

    patch_res = client.patch(
        "/api/users/self",
        {"first_name": "UpdatedName", "last_name": "Van B"},
        format="json",
    )
    assert patch_res.status_code == status.HTTP_200_OK
    assert patch_res.data["first_name"] == "UpdatedName"
    assert patch_res.data["last_name"] == "Van B"

    test_user.refresh_from_db()
    assert test_user.first_name == "UpdatedName"
    assert test_user.last_name == "Van B"


@pytest.mark.django_db
def test_profile_put_and_removed_auth_aliases_are_not_available(test_user):
    """TC-SELF-04: Profile chỉ hỗ trợ PATCH và các alias trùng đã bị loại bỏ."""
    client = APIClient()
    client.force_authenticate(user=test_user)

    put_res = client.put(
        "/api/users/self",
        {"first_name": "Should Not Update"},
        format="json",
    )
    assert put_res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert client.get("/api/auth/me").status_code == status.HTTP_404_NOT_FOUND
    assert client.post("/api/auth/change-password", {}, format="json").status_code == status.HTTP_404_NOT_FOUND
