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

from .constants import JobStatus


class JobStage(models.TextChoices):
    ANNOTATION = "annotation", "Annotation"
    VALIDATION = "validation", "Validation"
    ACCEPTANCE = "acceptance", "Acceptance"


class JobMode(models.TextChoices):
    MANUAL = "manual", "Manual"
    AI_LABEL = "ai_label", "AI Label"


class AILabelTag(models.TextChoices):
    CORRECT = "correct", "Correct"
    RETURN = "return", "Return"


class JobState(models.TextChoices):
    NEW = "new", "New"
    IN_PROGRESS = "in_progress", "In progress"
    REJECTED = "rejected", "Rejected"
    COMPLETED = "completed", "Completed"


class QCStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    RESUBMITTED = "resubmitted", "Resubmitted"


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
    segment_size = models.PositiveSmallIntegerField(null=True, blank=True)
    annotation_color = models.CharField(max_length=7, null=True, blank=True)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, null=True, blank=True, related_name="tasks",
    )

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

    status = models.CharField(
        max_length=20,
        choices=[(s, s) for s in JobStatus.values],
        default=JobStatus.IN_PROGRESS
    )

    quantity = models.PositiveIntegerField()
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="assigned_organization_jobs",
    )
    mode = models.CharField(max_length=8, choices=JobMode.choices, default=JobMode.MANUAL)
    stage = models.CharField(max_length=12, choices=JobStage.choices, default=JobStage.ANNOTATION)
    state = models.CharField(max_length=12, choices=JobState.choices, default=JobState.NEW)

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
            )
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
    qc_status = models.CharField(max_length=12, choices=QCStatus.choices, default=QCStatus.PENDING)
    ai_tag = models.CharField(max_length=7, choices=AILabelTag.choices, null=True, blank=True)
    ai_reviewed_empty = models.BooleanField(default=False)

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


class JobAssignment(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="assignment_history")
    stage = models.CharField(max_length=12, choices=JobStage.choices)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class JobWorkflowEvent(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="workflow_history")
    action = models.CharField(max_length=24)
    stage = models.CharField(max_length=12, choices=JobStage.choices)
    state = models.CharField(max_length=12, choices=JobState.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class ImageQCEvent(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="qc_history")
    image = models.ForeignKey(Image, on_delete=models.CASCADE, related_name="qc_history")
    status = models.CharField(max_length=12, choices=QCStatus.choices)
    comment = models.TextField(blank=True)
    # Keep the reference in history even if a worker replaces the annotation.
    annotation_id = models.UUIDField(null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
