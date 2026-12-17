"""PostgreSQL tables for tasks, images and jobs.

Image files are not stored in the database: ``Image.file_path`` is the path
of the file inside the local storage folder.

Annotations are in annotations/models.py.
Background import/export requests and uploads are in imports/models.py.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from .constants import FrameSelectionMethod, JobStatus, JobType


def image_upload_to(instance, filename):
    """Kept only because migration 0001_initial references it; no longer used."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"datasets/{instance.dataset_id}/images/{instance.id}.{ext}"


class Task(models.Model):
    """A task on the Tasks page."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")

    # User-defined attribute definitions grouped by kind (ocr / face).
    attributes = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        db_comment="Người tạo task (accounts_user.id)"
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    job_seq = models.PositiveIntegerField(default=0)
    image_seq = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "tasks"
        verbose_name = "Task"
        verbose_name_plural = "Tasks"

        indexes = [
            models.Index(
                fields=["created_at"],
                name="task_created_idx"
            )
        ]

    def __str__(self):
        return self.name


class Job(models.Model):
    """A slice (1-100 images) of a task."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name="jobs"
    )

    seq = models.PositiveIntegerField()

    job_type = models.CharField(
        max_length=20,
        choices=[(t, t) for t in JobType.values],
        default=JobType.ANNOTATION,
        db_index=True,
    )

    frame_selection_method = models.CharField(
        max_length=20,
        choices=[(m, m) for m in FrameSelectionMethod.values],
        null=True,
        blank=True,
    )

    seed = models.CharField(max_length=64, null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=[(s, s) for s in JobStatus.values],
        default=JobStatus.IN_PROGRESS
    )

    quantity = models.PositiveIntegerField()

    is_validated = models.BooleanField(default=False)
    validated_at = models.DateTimeField(null=True, blank=True)
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    # Last image opened in this job; used to resume the annotation workspace.
    last_image = models.ForeignKey(
        "datasets.Image",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        db_comment="Người tạo job (accounts_user.id)"
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "jobs"

        constraints = [
            models.UniqueConstraint(
                fields=["task", "seq"],
                name="unique_job_seq"
            ),
            models.UniqueConstraint(
                fields=["task"],
                condition=models.Q(job_type=JobType.GROUND_TRUTH),
                name="unique_ground_truth_job_per_task",
            ),
        ]


class Image(models.Model):
    """One image of a task. The file itself is STORAGE_DIR / file_path."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name="images"
    )

    order = models.PositiveIntegerField()

    original_filename = models.CharField(max_length=255)

    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()

    mime_type = models.CharField(max_length=50)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)

    file_path = models.CharField(max_length=500)

    job = models.ForeignKey(
        Job,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="images"
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+"
    )

    import_request_id = models.CharField(
        max_length=36,
        null=True,
        blank=True,
        db_index=True
    )

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "images"
        verbose_name = "Image"
        verbose_name_plural = "Images"

        indexes = [
            models.Index(
                fields=["task", "order"],
                name="image_task_order_idx"
            )
        ]


class GroundTruthImage(models.Model):
    """Links existing task images to a Ground Truth job without copying images
    or modifying Image.job (their original annotation job assignment)."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name="ground_truth_images"
    )

    image = models.ForeignKey(
        Image,
        on_delete=models.CASCADE,
        related_name="ground_truth_memberships"
    )

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "ground_truth_images"
        constraints = [
            models.UniqueConstraint(
                fields=["job", "image"],
                name="unique_ground_truth_job_image",
            ),
        ]
        indexes = [
            models.Index(
                fields=["job", "created_at"],
                name="gt_image_job_created_idx",
            ),
        ]
