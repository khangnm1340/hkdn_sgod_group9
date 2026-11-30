from __future__ import annotations

from typing import Any


def get_user_rules(user: Any) -> dict[str, Any]:
    """
    Trích xuất danh mục quyền hạn phục vụ Frontend UI rendering.
    """
    is_admin = bool(getattr(user, "is_superuser", False) or getattr(user, "is_staff", False))
    groups = []
    if hasattr(user, "groups"):
        groups = list(user.groups.values_list("name", flat=True))

    is_worker = "worker" in groups and not is_admin

    if is_admin:
        return {
            "roles": ["admin"] + [g for g in groups if g != "admin"],
            "is_admin": True,
            "is_staff": True,
            "rules": {
                "projects": {"can_create": True, "can_view_all": True, "can_delete_any": True},
                "tasks": {"can_create": True, "can_view_all": True, "can_delete_any": True},
                "jobs": {"can_view_all": True, "can_update_any": True},
                "system": {"can_manage_users": True, "can_view_tokens": True},
            },
        }

    if is_worker:
        return {
            "roles": groups or ["worker"],
            "is_admin": False,
            "is_staff": False,
            "rules": {
                "projects": {"can_create": False, "can_view_all": False, "can_delete_any": False},
                "tasks": {"can_create": False, "can_view_all": False, "can_delete_any": False},
                "jobs": {"can_view_all": False, "can_update_any": False, "can_update_assigned": True},
                "system": {"can_manage_users": False, "can_view_tokens": True},
            },
        }

    # Standard User
    return {
        "roles": groups or ["user"],
        "is_admin": False,
        "is_staff": False,
        "rules": {
            "projects": {"can_create": True, "can_view_all": False, "can_delete_any": False},
            "tasks": {"can_create": True, "can_view_all": False, "can_delete_any": False},
            "jobs": {"can_view_all": False, "can_update_any": False, "can_update_assigned": True},
            "system": {"can_manage_users": False, "can_view_tokens": True},
        },
    }
