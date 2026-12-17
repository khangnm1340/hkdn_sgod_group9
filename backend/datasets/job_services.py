"""Business rules for jobs: creating one and keeping its status in sync (PostgreSQL)."""

from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from organizations.models import Organization

from store.db import now

from . import repo
from .constants import JobStatus
from .models import Image, Job, Task
from .workflow import assign_locked


class NotEnoughImages(Exception):
    """Raised when a job asks for more images than are still unassigned."""

    def __init__(self, free: int):
        super().__init__(f"only {free} unassigned images")
        self.free = free


def create_job(
    task: dict,
    creator_id: int,
    quantity: int,
    assignee_id: int | None = None,
) -> dict:
    """Create a job and allocate the oldest quantity unassigned images to it.

    Runs in one transaction and locks the task row first, so two jobs
    created at the same moment are serialized and never receive the same image.
    """

    task_id = task["_id"]

    with transaction.atomic():
        if task.get("organization_id"):
            Organization.objects.select_for_update().get(pk=task["organization_id"])
            if not repo.manages_task(task, creator_id):
                raise PermissionDenied("Only organization managers can create jobs.")

        task_obj = Task.objects.select_for_update().get(
            pk=task_id
        )

        free_ids = list(
            Image.objects.filter(
                task_id=task_id,
                job__isnull=True
            )
            .order_by("order", "id")
            .values_list("id", flat=True)[:quantity]
        )

        if len(free_ids) < quantity:
            raise NotEnoughImages(
                repo.count_images(
                    task_id,
                    unassigned=True
                )
            )

        t = now()

        task_obj.job_seq += 1
        task_obj.updated_at = t

        task_obj.save(
            update_fields=[
                "job_seq",
                "updated_at"
            ]
        )

        job = Job.objects.create(
            task_id=task_id,
            seq=task_obj.job_seq,
            status=JobStatus.IN_PROGRESS,
            quantity=quantity,
            created_by_id=creator_id,
            created_at=t,
            updated_at=t
        )

        Image.objects.filter(
            pk__in=free_ids
        ).update(job=job)

        if assignee_id is not None:
            assign_locked(job, assignee_id, creator_id)
            job.save(update_fields=["assignee"])

    return repo.job_doc(job)


def refresh_job_status(job_id: str | None) -> None:
    """Job completion is an explicit action by the task creator."""
    return