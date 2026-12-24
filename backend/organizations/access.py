from django.db.models import Q

from .models import Membership, Role


MANAGERS = (Role.OWNER, Role.SUPERVISOR)


def manager_filter(user_id, prefix=""):
    """Access to personal tasks and managed Organization tasks."""
    managed = Membership.objects.filter(user_id=user_id, role__in=MANAGERS).values("organization_id")
    return Q(**{f"{prefix}organization_id__in": managed}) | Q(
        **{f"{prefix}organization__isnull": True, f"{prefix}created_by_id": user_id}
    )


def assigned_filter(user_id, prefix="", task_prefix="task__"):
    memberships = Membership.objects.filter(user_id=user_id).values("organization_id")
    return Q(**{
        f"{prefix}assignee_id": user_id,
        f"{prefix}{task_prefix}organization_id__in": memberships,
    })


def manages_task(task, user_id):
    if not task.get("organization_id"):
        return task["created_by"] == user_id
    return Membership.objects.filter(
        organization_id=task["organization_id"], user_id=user_id, role__in=MANAGERS,
    ).exists()
