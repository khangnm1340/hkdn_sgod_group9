import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser(
        email="adminrules@example.com",
        password="ValidPassword123!",
    )


@pytest.fixture
def worker_user(db):
    user = User.objects.create_user(
        email="workerrules@example.com",
        password="ValidPassword123!",
    )
    group, _ = Group.objects.get_or_create(name="worker")
    user.groups.add(group)
    return user


@pytest.fixture
def standard_user(db):
    return User.objects.create_user(
        email="standardrules@example.com",
        password="ValidPassword123!",
    )


@pytest.mark.django_db
def test_rules_unauthenticated():
    """TC-RULE-03: Xem rules khi chưa đăng nhập bị từ chối 401 hoặc 403."""
    client = APIClient()
    response = client.get("/api/auth/rules")
    assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
def test_rules_admin_user(admin_user):
    """TC-RULE-01: Admin nhận full quyền hạn."""
    client = APIClient()
    client.force_authenticate(user=admin_user)

    response = client.get("/api/auth/rules")
    assert response.status_code == status.HTTP_200_OK
    data = response.data
    assert data["is_admin"] is True
    assert data["is_staff"] is True
    assert "admin" in data["roles"]
    assert data["rules"]["projects"]["can_create"] is True
    assert data["rules"]["projects"]["can_delete_any"] is True
    assert data["rules"]["system"]["can_manage_users"] is True


@pytest.mark.django_db
def test_rules_worker_user(worker_user):
    """TC-RULE-02: Worker nhận quyền hạn chế trên job được giao."""
    client = APIClient()
    client.force_authenticate(user=worker_user)

    response = client.get("/api/auth/rules")
    assert response.status_code == status.HTTP_200_OK
    data = response.data
    assert data["is_admin"] is False
    assert "worker" in data["roles"]
    assert data["rules"]["projects"]["can_create"] is False
    assert data["rules"]["jobs"]["can_update_assigned"] is True


@pytest.mark.django_db
def test_rules_standard_user(standard_user):
    """Standard user có quyền tạo project/task nhưng không có quyền admin."""
    client = APIClient()
    client.force_authenticate(user=standard_user)

    response = client.get("/api/auth/rules")
    assert response.status_code == status.HTTP_200_OK
    data = response.data
    assert data["is_admin"] is False
    assert data["rules"]["projects"]["can_create"] is True
    assert data["rules"]["system"]["can_manage_users"] is False
