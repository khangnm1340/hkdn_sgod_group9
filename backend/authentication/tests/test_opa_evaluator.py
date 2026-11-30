"""
Unit tests cho OPA Evaluator và DRF HasOPAPermission bridge.
"""

import uuid
from types import SimpleNamespace

from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from authentication.policies.opa_evaluator import OPAEvaluator
from authentication.policies.permissions import HasOPAPermission


def make_user(
    user_id=None,
    email="user@example.com",
    is_superuser=False,
    is_staff=False,
    is_authenticated=True,
):
    return SimpleNamespace(
        id=user_id or uuid.uuid4(),
        email=email,
        is_superuser=is_superuser,
        is_staff=is_staff,
        is_authenticated=is_authenticated,
        is_anonymous=not is_authenticated,
    )


def test_opa_superuser_bypass():
    """TC-OPA-01: Superuser có toàn quyền trên mọi action và resource."""
    admin = make_user(is_superuser=True)
    resource = {
        "type": "project",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(uuid.uuid4()),
    }
    assert OPAEvaluator.evaluate(admin, "delete", resource) is True
    assert OPAEvaluator.evaluate(admin, "update", resource) is True
    assert OPAEvaluator.evaluate(admin, "view", resource) is True


def test_opa_staff_bypass():
    """TC-OPA-02: Staff có toàn quyền trên mọi action và resource."""
    staff = make_user(is_staff=True)
    resource = {
        "type": "task",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(uuid.uuid4()),
    }
    assert OPAEvaluator.evaluate(staff, "delete", resource) is True
    assert OPAEvaluator.evaluate(staff, "update", resource) is True
    assert OPAEvaluator.evaluate(staff, "view", resource) is True


def test_opa_owner_access():
    """TC-OPA-03: Chủ sở hữu có toàn quyền trên resource của mình."""
    owner_id = uuid.uuid4()
    owner = make_user(user_id=owner_id)
    resource = {
        "type": "project",
        "owner_id": str(owner_id),
        "assignee_id": str(uuid.uuid4()),
    }
    assert OPAEvaluator.evaluate(owner, "view", resource) is True
    assert OPAEvaluator.evaluate(owner, "update", resource) is True
    assert OPAEvaluator.evaluate(owner, "delete", resource) is True


def test_opa_non_owner_forbidden():
    """TC-OPA-04: Người dùng không phải owner bị cấm update/delete."""
    user = make_user()
    resource = {
        "type": "project",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(uuid.uuid4()),
    }
    assert OPAEvaluator.evaluate(user, "update", resource) is False
    assert OPAEvaluator.evaluate(user, "delete", resource) is False


def test_opa_assignee_view_job_and_task():
    """TC-OPA-05: Assignee có quyền view task/job được giao."""
    assignee_id = uuid.uuid4()
    worker = make_user(user_id=assignee_id)
    job = {
        "type": "job",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }
    task = {
        "type": "task",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }
    assert OPAEvaluator.evaluate(worker, "view", job) is True
    assert OPAEvaluator.evaluate(worker, "view", task) is True


def test_opa_assignee_update_job():
    """TC-OPA-06: Assignee có quyền update trên job gán nhãn."""
    assignee_id = uuid.uuid4()
    worker = make_user(user_id=assignee_id)
    job = {
        "type": "job",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }
    assert OPAEvaluator.evaluate(worker, "update", job) is True


def test_opa_assignee_cannot_update_task():
    """TC-OPA-07: Assignee không có quyền update trên task (chỉ có quyền view)."""
    assignee_id = uuid.uuid4()
    worker = make_user(user_id=assignee_id)
    task = {
        "type": "task",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }
    assert OPAEvaluator.evaluate(worker, "update", task) is False


def test_opa_assignee_cannot_delete():
    """TC-OPA-08: Assignee không được phép xóa resource."""
    assignee_id = uuid.uuid4()
    worker = make_user(user_id=assignee_id)
    job = {
        "type": "job",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }
    assert OPAEvaluator.evaluate(worker, "delete", job) is False


def test_opa_unrelated_worker_rejected():
    """TC-OPA-09: Worker không liên quan bị từ chối mọi quyền."""
    worker_b = make_user()
    job = {
        "type": "job",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(uuid.uuid4()),
    }
    assert OPAEvaluator.evaluate(worker_b, "view", job) is False
    assert OPAEvaluator.evaluate(worker_b, "update", job) is False
    assert OPAEvaluator.evaluate(worker_b, "delete", job) is False


def test_opa_anonymous_rejected():
    """TC-OPA-10: Anonymous user bị từ chối."""
    anon = make_user(is_authenticated=False)
    resource = {
        "type": "project",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": None,
    }
    assert OPAEvaluator.evaluate(anon, "view", resource) is False


def test_drf_permission_bridge():
    """TC-OPA-11: DRF HasOPAPermission kiểm tra quyền trên request và object."""
    perm = HasOPAPermission()
    factory = APIRequestFactory()
    view = APIView()

    assignee_id = uuid.uuid4()
    worker = make_user(user_id=assignee_id)
    job = {
        "type": "job",
        "owner_id": str(uuid.uuid4()),
        "assignee_id": str(assignee_id),
    }

    # GET request (maps to "view") -> worker is assignee -> allowed
    request = factory.get("/api/jobs/1/")
    request.user = worker
    assert perm.has_object_permission(request, view, job) is True

    # DELETE request (maps to "delete") -> worker is not owner -> rejected
    request_del = factory.delete("/api/jobs/1/")
    request_del.user = worker
    assert perm.has_object_permission(request_del, view, job) is False
