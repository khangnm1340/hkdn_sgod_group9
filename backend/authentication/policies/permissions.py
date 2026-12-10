"""
DRF Permission Bridge: Kết nối DRF API Views với OPA Evaluator.
"""

from __future__ import annotations

from typing import Any, ClassVar

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .opa_evaluator import OPAEvaluator


class HasOPAPermission(BasePermission):
    """
    DRF Permission Class kiểm tra quyền thông qua OPAEvaluator.
    Tự động map HTTP Method sang Action của OPA:
    - GET, HEAD, OPTIONS -> "view"
    - POST -> "create"
    - PUT, PATCH -> "update"
    - DELETE -> "delete"
    """

    METHOD_ACTION_MAP: ClassVar[dict[str, str]] = {
        "GET": "view",
        "HEAD": "view",
        "OPTIONS": "view",
        "POST": "create",
        "PUT": "update",
        "PATCH": "update",
        "DELETE": "delete",
    }

    def get_action(self, request: Request, view: APIView) -> str:
        """Lấy action tương ứng từ HTTP method hoặc thuộc tính của view."""
        if hasattr(view, "action") and view.action:
            custom_action = view.action
            action_map = {
                "list": "view",
                "retrieve": "view",
                "create": "create",
                "update": "update",
                "partial_update": "update",
                "destroy": "delete",
            }
            return action_map.get(custom_action, custom_action)
        return self.METHOD_ACTION_MAP.get(request.method, "view")

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Kiểm tra quyền ở cấp độ danh sách / view."""
        if not request.user or not request.user.is_authenticated:
            return False

        # Superuser và staff luôn được bypass
        if request.user.is_superuser or request.user.is_staff:
            return True

        action = self.get_action(request, view)
        resource_hint = getattr(view, "opa_resource_type", None)
        resource = {"type": resource_hint} if resource_hint else None

        # Đánh giá qua OPAEvaluator
        return OPAEvaluator.evaluate(
            user=request.user,
            action=action,
            resource=resource,
        )

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        """Kiểm tra quyền chi tiết trên từng đối tượng (object-level)."""
        if not request.user or not request.user.is_authenticated:
            return False

        action = self.get_action(request, view)
        return OPAEvaluator.evaluate(
            user=request.user,
            action=action,
            resource=obj,
        )
