"""
Module đánh giá phân quyền OPA (Open Policy Agent) theo chuẩn CVAT.
Hỗ trợ cơ chế Dual-Engine: OPA Server qua HTTP và Local Fallback Engine.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings

logger = logging.getLogger(__name__)


class OPAEvaluator:
    """
    Evaluator chịu trách nhiệm chuẩn hóa input và đối soát các quy tắc phân quyền.
    """

    @classmethod
    def prepare_input(
        cls,
        user: Any,
        action: str,
        resource: Any = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Chuẩn hóa dữ liệu đầu vào thành payload JSON chuẩn của OPA:
        {
            "user": { "id": str, "email": str, "is_superuser": bool, "is_staff": bool, "groups": list },
            "action": str,
            "resource": { "type": str, "owner_id": str, "assignee_id": str }
        }
        """
        # 1. Chuẩn hóa thông tin User
        if user is None or getattr(user, "is_anonymous", False):
            user_data = {
                "id": None,
                "email": "",
                "is_superuser": False,
                "is_staff": False,
                "groups": [],
            }
        elif isinstance(user, dict):
            user_data = {
                "id": str(user.get("id")) if user.get("id") else None,
                "email": user.get("email", ""),
                "is_superuser": bool(user.get("is_superuser", False)),
                "is_staff": bool(user.get("is_staff", False)),
                "groups": user.get("groups", []),
            }
        else:
            groups = []
            if hasattr(user, "groups"):
                groups = list(user.groups.values_list("name", flat=True))
            user_data = {
                "id": str(user.id) if getattr(user, "id", None) else None,
                "email": getattr(user, "email", ""),
                "is_superuser": bool(getattr(user, "is_superuser", False)),
                "is_staff": bool(getattr(user, "is_staff", False)),
                "groups": groups,
            }

        # 2. Chuẩn hóa Action
        action_clean = str(action).lower().strip()

        # 3. Chuẩn hóa Resource
        resource_data: dict[str, Any] = {
            "type": "",
            "owner_id": None,
            "assignee_id": None,
        }

        if isinstance(resource, dict):
            resource_data["type"] = str(resource.get("type", "")).lower()
            resource_data["owner_id"] = (
                str(resource.get("owner_id")) if resource.get("owner_id") else None
            )
            resource_data["assignee_id"] = (
                str(resource.get("assignee_id")) if resource.get("assignee_id") else None
            )
        elif resource is not None:
            # Nếu là Django Model instance
            res_type = getattr(resource, "_meta", None)
            resource_data["type"] = res_type.model_name if res_type else type(resource).__name__.lower()

            owner_id = getattr(resource, "owner_id", None) or getattr(resource, "owner", None)
            if hasattr(owner_id, "id"):
                owner_id = owner_id.id
            resource_data["owner_id"] = str(owner_id) if owner_id else None

            assignee_id = getattr(resource, "assignee_id", None) or getattr(resource, "assignee", None)
            if hasattr(assignee_id, "id"):
                assignee_id = assignee_id.id
            resource_data["assignee_id"] = str(assignee_id) if assignee_id else None

        return {
            "user": user_data,
            "action": action_clean,
            "resource": resource_data,
            "context": context or {},
        }

    @classmethod
    def evaluate(
        cls,
        user: Any,
        action: str,
        resource: Any = None,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """
        Đánh giá xem user có quyền thực hiện action trên resource hay không.
        Trả về True nếu được phép, False nếu bị từ chối.
        """
        input_data = cls.prepare_input(user, action, resource, context)
        opa_url = getattr(settings, "OPA_URL", None)

        if opa_url:
            try:
                payload = json.dumps({"input": input_data}).encode("utf-8")
                req = urllib.request.Request(
                    opa_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=2.0) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        # OPA trả về {"result": true/false} hoặc {"result": {"allow": true/false}}
                        result = data.get("result")
                        if isinstance(result, dict):
                            return bool(result.get("allow", False))
                        return bool(result)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                logger.warning(
                    "Không thể kết nối OPA Server tại %s: %s. Chuyển sang Local Evaluator.",
                    opa_url,
                    exc,
                )

        # Fallback về Local Engine
        return cls._evaluate_local(input_data)

    @classmethod
    def _evaluate_local(cls, input_data: dict[str, Any]) -> bool:
        """
        Động cơ đối chiếu quy tắc local in-memory (mô phỏng chuẩn xác 100% authz.rego).
        """
        user = input_data.get("user", {})
        action = input_data.get("action", "")
        resource = input_data.get("resource", {})

        # Người dùng vô danh (chưa đăng nhập) -> Không có quyền
        user_id = user.get("id")
        if not user_id:
            return False

        # Rule 1: Superuser có toàn quyền
        if user.get("is_superuser") is True:
            return True

        # Rule 2: Staff có toàn quyền
        if user.get("is_staff") is True:
            return True

        # Rule 3: Chủ sở hữu tài nguyên (Owner) có toàn quyền
        owner_id = resource.get("owner_id")
        if owner_id and user_id == owner_id:
            return True

        # Rule 4: Người được phân công (Assignee) có quyền view tài nguyên
        assignee_id = resource.get("assignee_id")
        if action == "view" and assignee_id and user_id == assignee_id:
            return True

        # Rule 5: Assignee có quyền update trên job
        return bool(
            action == "update"
            and resource.get("type") == "job"
            and assignee_id
            and user_id == assignee_id
        )
