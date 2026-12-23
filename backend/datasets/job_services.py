"""Allocate images to jobs and preserve the task's image order."""

from django.conf import settings
from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError

from organizations.models import Organization
from store.db import now

from . import repo
from .constants import JobStatus
from .models import Image, Job, JobMode, JobStage, JobState, QCStatus, Task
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


def _allocate_job(task, creator_id, image_ids):
    task.job_seq += 1
    task.updated_at = now()
    job = Job.objects.create(task=task, seq=task.job_seq, quantity=len(image_ids),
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


def _split_locked(task, creator_id, segment_size):
    image_ids = list(_free_images(task.pk).values_list("pk", flat=True))
    if not image_ids:
        raise WorkflowConflict("Upload or import images first. No unassigned images are available.")
    jobs = [
        _allocate_job(task, creator_id, image_ids[start:start + segment_size])
        for start in range(0, len(image_ids), segment_size)
    ]
    task.save(update_fields=["job_seq", "updated_at"])
    return jobs


def split_initial_images(locked_task, creator_id):
    """Split new images inside the upload/import transaction when configured."""
    if locked_task.segment_size is not None:
        _split_locked(locked_task, creator_id, locked_task.segment_size)


@transaction.atomic
def split_task_jobs(task, creator_id, images_per_job):
    """Split unassigned images for the existing explicit job API."""
    task_obj = _lock_task(task, creator_id)
    return [repo.job_doc(job) for job in _split_locked(task_obj, creator_id, images_per_job)]


@transaction.atomic
def auto_label_task(task, actor_id):
    """Enable AI on existing jobs and queue only images that still need a result."""
    if not task.get("organization_id"):
        raise ValidationError({"task": "Auto-Label requires an organization task."})
    locked_task = _lock_task(task, actor_id)
    jobs = locked_task.jobs.all()
    job_count = jobs.count()
    if not job_count:
        raise WorkflowConflict("Split the task into jobs before starting Auto-Label.")
    images = locked_task.images.all()
    if images.filter(job__isnull=True).exists():
        raise WorkflowConflict("Assign all task images to jobs before starting Auto-Label.")

    manual_jobs = jobs.filter(mode=JobMode.MANUAL)
    manual_images = images.filter(job__in=manual_jobs)
    if (manual_jobs.exclude(stage=JobStage.ANNOTATION, state=JobState.NEW,
                            status=JobStatus.IN_PROGRESS).exists()
            or manual_images.exclude(qc_status=QCStatus.PENDING).exists()
            or manual_images.filter(annotations__isnull=False).exists()):
        raise WorkflowConflict("Auto-Label requires manual jobs that have not started and have no annotations.")

    pending = images.filter(ai_tag__isnull=True).count()
    if pending:
        if not settings.AI_LABEL_PROVIDER:
            raise WorkflowConflict("Configure AI_LABEL_PROVIDER before starting Auto-Label.")
        from .ai_label import enqueue_task_predictions

        changed_at = now()
        if manual_jobs.update(mode=JobMode.AI_LABEL, updated_at=changed_at):
            locked_task.updated_at = changed_at
            locked_task.save(update_fields=["updated_at"])
        transaction.on_commit(lambda: enqueue_task_predictions(locked_task.pk))
    return {"task_id": locked_task.pk, "job_count": job_count, "pending": pending,
            "status": "queued" if pending else "finished"}


def refresh_job_status(job_id: str | None) -> None:
    """Job completion is an explicit action."""
    return
