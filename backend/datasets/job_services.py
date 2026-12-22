"""Allocate images to jobs and preserve the task's image order."""

from django.conf import settings
from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError

from organizations.models import Organization
from store.db import now

from . import repo
from .models import Image, Job, JobMode, Task
from .workflow import WorkflowConflict, assign_locked


class NotEnoughImages(Exception):
    """Raised when a job asks for more images than are still unassigned."""

    def __init__(self, free: int):
        super().__init__(f"only {free} unassigned images")
        self.free = free


def _lock_task(task, user_id):
    if task.get("organization_id"):
        Organization.objects.select_for_update().get(pk=task["organization_id"])
    locked = Task.objects.select_for_update().filter(pk=task["_id"]).first()
    if locked is None:
        raise Http404
    if not repo.manages_task(repo.task_doc(locked), user_id):
        raise PermissionDenied("Only task managers can create jobs.")
    return locked


def _allocate_job(task, creator_id, image_ids, mode=JobMode.MANUAL):
    task.job_seq += 1
    task.updated_at = now()
    job = Job.objects.create(task=task, seq=task.job_seq, mode=mode, quantity=len(image_ids),
                             created_by_id=creator_id, created_at=task.updated_at, updated_at=task.updated_at)
    Image.objects.filter(pk__in=image_ids).update(job=job)
    return job


def _free_images(task_id):
    return Image.objects.filter(task_id=task_id, job__isnull=True).order_by("order", "pk")


@transaction.atomic
def create_job(task: dict, creator_id: int, quantity: int, assignee_id: int | None = None) -> dict:
    """Allocate exactly the requested number of images for the existing API."""
    task_obj = _lock_task(task, creator_id)
    free_ids = list(_free_images(task_obj.pk).values_list("pk", flat=True)[:quantity])
    if len(free_ids) < quantity:
        raise NotEnoughImages(len(free_ids))
    job = _allocate_job(task_obj, creator_id, free_ids)
    task_obj.save(update_fields=["job_seq", "updated_at"])
    if assignee_id is not None:
        assign_locked(job, assignee_id, creator_id)
        job.save(update_fields=["assignee"])
    return repo.job_doc(job)


@transaction.atomic
def split_task_jobs(task, creator_id, images_per_job, mode):
    """Allocate all remaining images, including a smaller last job."""
    task_obj = _lock_task(task, creator_id)
    if mode == JobMode.AI_LABEL and not task_obj.organization_id:
        raise ValidationError({"mode": "AI Label requires an organization task."})
    if mode == JobMode.AI_LABEL and task_obj.jobs.filter(mode=JobMode.MANUAL).exists():
        raise WorkflowConflict("Choose AI Label before creating any manual jobs for this task.")
    free = _free_images(task_obj.pk)
    image_ids = list(free.values_list("pk", flat=True))
    if not image_ids:
        raise WorkflowConflict("Upload or import images first. No unassigned images are available.")
    if mode == JobMode.AI_LABEL and free.filter(annotations__isnull=False).exists():
        raise WorkflowConflict("AI Label requires unassigned images without existing annotations.")
    jobs = [
        _allocate_job(task_obj, creator_id, image_ids[start:start + images_per_job], mode)
        for start in range(0, len(image_ids), images_per_job)
    ]
    task_obj.save(update_fields=["job_seq", "updated_at"])
    if mode == JobMode.AI_LABEL and settings.AI_LABEL_PROVIDER:
        from .ai_label import enqueue_task_predictions

        transaction.on_commit(lambda: enqueue_task_predictions(task_obj.pk))
    return [repo.job_doc(job) for job in jobs]


def refresh_job_status(job_id: str | None) -> None:
    """Job completion is an explicit action."""
    return
