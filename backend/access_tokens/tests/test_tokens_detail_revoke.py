from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from access_tokens.models import PersonalAccessToken

User = get_user_model()


@pytest.fixture
def test_user(db):
    return User.objects.create_user(
        email="detailuser@example.com",
        password="ValidPassword123!",
        first_name="Detail",
        last_name="Tester",
    )


@pytest.fixture
def other_user(db):
    return User.objects.create_user(
        email="otherdetail@example.com",
        password="ValidPassword123!",
        first_name="Other",
        last_name="User",
    )


@pytest.mark.django_db
def test_token_expired_rejected(test_user):
    """TC-PAT-04: Token hết hạn bị từ chối 401."""
    yesterday = timezone.now() - timedelta(days=1)
    _, raw_token = PersonalAccessToken.create_token(
        user=test_user,
        name="Expired Token",
        expiry_date=yesterday,
    )

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    response = client.get("/api/users/self")
    assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
def test_token_read_only_blocks_write_operations(test_user):
    """TC-PAT-05: Token có cờ read_only=True bị từ chối khi gọi POST/PATCH."""
    _, raw_token = PersonalAccessToken.create_token(
        user=test_user,
        name="Read-only Token",
        read_only=True,
    )

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    # GET vẫn thành công
    get_res = client.get("/api/users/self")
    assert get_res.status_code == status.HTTP_200_OK

    # PATCH bị từ chối 403 Forbidden
    patch_res = client.patch(
        "/api/users/self",
        {"first_name": "NewName"},
        format="json",
    )
    assert patch_res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_access_token_self_endpoint(test_user):
    """TC-PAT-06: Xem thông tin của chính token đang gọi API."""
    token_obj, raw_token = PersonalAccessToken.create_token(user=test_user, name="My Current Token")

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    response = client.get("/api/auth/access_tokens/self")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["id"] == str(token_obj.id)
    assert response.data["name"] == "My Current Token"


@pytest.mark.django_db
def test_access_token_detail_update_delete(test_user, other_user):
    """TC-PAT-07 & 08: Cập nhật và thu hồi token qua endpoint detail."""
    token_obj, raw_token = PersonalAccessToken.create_token(user=test_user, name="To Be Updated")

    client = APIClient()
    client.force_authenticate(user=test_user)

    # 1. Xem chi tiết (GET)
    get_res = client.get(f"/api/auth/access_tokens/{token_obj.id}")
    assert get_res.status_code == status.HTTP_200_OK
    assert get_res.data["name"] == "To Be Updated"

    # 2. Cập nhật token (PATCH)
    patch_res = client.patch(
        f"/api/auth/access_tokens/{token_obj.id}",
        {"name": "Updated Token Name", "read_only": True},
        format="json",
    )
    assert patch_res.status_code == status.HTTP_200_OK
    assert patch_res.data["name"] == "Updated Token Name"
    assert patch_res.data["read_only"] is True

    put_res = client.put(
        f"/api/auth/access_tokens/{token_obj.id}",
        {"name": "Should Not Update"},
        format="json",
    )
    assert put_res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

    # 3. Thu hồi token (DELETE)
    del_res = client.delete(f"/api/auth/access_tokens/{token_obj.id}")
    assert del_res.status_code == status.HTTP_204_NO_CONTENT

    # Xác nhận token không còn trong DB
    assert not PersonalAccessToken.objects.filter(id=token_obj.id).exists()

    # Thử gọi lại Bearer token -> Bị từ chối
    client.logout()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")
    check_res = client.get("/api/users/self")
    assert check_res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
def test_access_token_other_user_forbidden(test_user, other_user):
    """TC-PAT-09: Không thể xem hoặc xóa token của user khác."""
    other_token, _ = PersonalAccessToken.create_token(user=other_user, name="Other Token")

    client = APIClient()
    client.force_authenticate(user=test_user)

    # Cố truy cập token của người khác -> 404
    get_res = client.get(f"/api/auth/access_tokens/{other_token.id}")
    assert get_res.status_code == status.HTTP_404_NOT_FOUND

    del_res = client.delete(f"/api/auth/access_tokens/{other_token.id}")
    assert del_res.status_code == status.HTTP_404_NOT_FOUND
