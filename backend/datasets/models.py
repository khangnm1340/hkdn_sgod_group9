"""PostgreSQL tables for projects (datasets), their members, images (media) and jobs.

Image files are not stored in the database: ``Media.file_path`` is the path of the
file inside the local storage folder (settings.STORAGE_DIR, default backend/storage/).
Annotations are in annotations/models.py, import batches and background
import/export requests in imports/models.py.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from .constants import JobStatus, Review, Role, Stage


def image_upload_to(instance, filename):
    """Kept only because migration 0001_initial references it; no longer used."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"datasets/{instance.dataset_id}/images/{instance.id}.{ext}"


class Dataset(models.Model):
    """A project ("Projects" page). ``labels`` = [{name, shape, color}] (small config, kept as JSON)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    labels = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
                                   db_comment="Người tạo project (accounts_user.id)")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    job_seq = models.PositiveIntegerField(default=0)    # last job number given out (Job #1, #2…)
    media_seq = models.PositiveIntegerField(default=0)  # last image order number given out

    class Meta:
        db_table = "datasets"
        indexes = [models.Index(fields=["created_at"], name="dataset_created_idx")]

    def __str__(self):
        return self.name


class DatasetMember(models.Model):
    """Who may see a project and with which role (owner / annotator / reviewer)."""

    ROLE_CHOICES = [(r, r) for r in Role.values]

    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dataset_members")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    added_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "dataset_members"
        constraints = [models.UniqueConstraint(fields=["dataset", "user"], name="unique_dataset_member")]


class Job(models.Model):
    """A slice (1-100 images) of a project handed to one user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="jobs")
    seq = models.PositiveIntegerField()
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assigned_jobs",
                                 db_comment="Người được giao làm job - worker (accounts_user.id)")
    stage = models.CharField(max_length=20, choices=[(s, s) for s in Stage.values], default=Stage.WORKER)
    status = models.CharField(max_length=20, choices=[(s, s) for s in JobStatus.values],
                              default=JobStatus.IN_PROGRESS)
    quantity = models.PositiveIntegerField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
                                   db_comment="Người tạo job (accounts_user.id)")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "jobs"
        constraints = [models.UniqueConstraint(fields=["dataset", "seq"], name="unique_job_seq")]
        indexes = [models.Index(fields=["assignee", "status"], name="job_assignee_status_idx")]


class Media(models.Model):
    """One image of a project. The file itself is ``STORAGE_DIR / file_path``."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="media")
    order = models.PositiveIntegerField()  # import order inside the project
    original_filename = models.CharField(max_length=255)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    mime_type = models.CharField(max_length=50)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    file_path = models.CharField(max_length=500)  # e.g. raw-images/<project_id>/<media_id>.jpg
    job = models.ForeignKey(Job, on_delete=models.SET_NULL, null=True, blank=True, related_name="media")
    review_status = models.CharField(max_length=20, choices=[(s, s) for s in Review.values],
                                     default=Review.UNLABELED)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    import_batch_id = models.CharField(max_length=36, null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "media"
        indexes = [
            models.Index(fields=["dataset", "order"], name="media_dataset_order_idx"),
            models.Index(fields=["job", "review_status"], name="media_job_review_idx"),
        ]
