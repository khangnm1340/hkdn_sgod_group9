import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from access_tokens.models import PersonalAccessToken

User = get_user_model()


@pytest.fixture
def test_user(db):
    return User.objects.create_user(
        email="patuser@example.com",
        password="ValidPassword123!",
        first_name="PAT",
        last_name="Tester",
    )


@pytest.fixture
def other_user(db):
    return User.objects.create_user(
        email="otheruser@example.com",
        password="ValidPassword123!",
        first_name="Other",
        last_name="User",
    )


@pytest.mark.django_db
def test_create_access_token_success(test_user):
    """TC-PAT-01: Tạo mới access token thành công, trả về raw token duy nhất 1 lần."""
    client = APIClient()
    client.force_authenticate(user=test_user)

    payload = {
        "name": "CLI Script Token",
        "read_only": False,
    }
    response = client.post("/api/auth/access_tokens/", payload, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    data = response.data
    assert data["name"] == "CLI Script Token"
    assert "token" in data
    assert data["token"].startswith("sgod_")

    token_obj = PersonalAccessToken.objects.get(id=data["id"])
    assert token_obj.user == test_user
    assert token_obj.token_hash != data["token"]  # Hash chứ không lưu raw token


@pytest.mark.django_db
def test_list_access_tokens(test_user, other_user):
    """TC-PAT-02: Xem danh sách token chỉ thấy token của chính mình và không lộ token_hash."""
    PersonalAccessToken.create_token(user=test_user, name="User Token 1")
    PersonalAccessToken.create_token(user=other_user, name="Other User Token")

    client = APIClient()
    client.force_authenticate(user=test_user)

    response = client.get("/api/auth/access_tokens/")
    assert response.status_code == status.HTTP_200_OK
    assert len(response.data) == 1
    item = response.data[0]
    assert item["name"] == "User Token 1"
    assert "token_hash" not in item
    assert "token" not in item


@pytest.mark.django_db
def test_authenticate_with_bearer_token(test_user):
    """TC-PAT-03: Gọi API thành công qua header Authorization: Bearer <raw_token>."""
    token_obj, raw_token = PersonalAccessToken.create_token(user=test_user, name="SDK Token")

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    response = client.get("/api/users/self")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["email"] == "patuser@example.com"

    token_obj.refresh_from_db()
    assert token_obj.last_used is not None
