"""PostgreSQL tables for background import/export requests and uploads."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def staging_upload_to(instance, filename):
    """Kept only because migration 0001_initial references it."""
    return f"staging/{instance.id}.zip"


class BackgroundRequest(models.Model):
    """Background import/export request."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="+"
    )

    status = models.CharField(max_length=20)
    progress = models.FloatField(default=0.0)
    message = models.TextField(blank=True, default="")

    op_type = models.CharField(max_length=30)

    target = models.CharField(
        max_length=20,
        default="task"
    )

    task = models.ForeignKey(
        "datasets.Task",
        on_delete=models.CASCADE,
        null=True,
        related_name="+"
    )

    job_id = models.UUIDField(
        null=True,
        blank=True
    )

    format = models.CharField(max_length=40)

    save_images = models.BooleanField(
        null=True,
        blank=True
    )

    filename = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    created_date = models.DateTimeField(default=timezone.now)

    started_date = models.DateTimeField(
        null=True,
        blank=True
    )

    finished_date = models.DateTimeField(
        null=True,
        blank=True
    )

    expiry_date = models.DateTimeField()

    staged_key = models.CharField(
        max_length=500,
        null=True,
        blank=True
    )

    result_key = models.CharField(
        max_length=500,
        null=True,
        blank=True
    )

    result_id = models.CharField(
        max_length=36,
        null=True,
        blank=True
    )

    report = models.JSONField(
        null=True,
        blank=True
    )

    class Meta:
        db_table = "requests"

        indexes = [
            models.Index(
                fields=["owner", "created_date"],
                name="request_owner_created_idx"
            ),
            models.Index(
                fields=["status", "expiry_date"],
                name="request_status_expiry_idx"
            ),
        ]


class Upload(models.Model):
    """A file being uploaded in chunks."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="+",
        db_comment="Người tải file lên (accounts_user.id)"
    )

    task = models.ForeignKey(
        "datasets.Task",
        on_delete=models.CASCADE,
        related_name="+",
        db_comment="Task sẽ import file này"
    )

    filename = models.CharField(max_length=255)

    length = models.BigIntegerField(
        db_comment="Dung lượng đầy đủ của file (byte)"
    )

    storage_key = models.CharField(
        max_length=500,
        db_comment="File tạm trong STORAGE_DIR"
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    expires_at = models.DateTimeField(
        db_comment="Chưa tải xong trước thời điểm này thì bị xóa"
    )

    class Meta:
        db_table = "uploads"

        indexes = [
            models.Index(
                fields=["expires_at"],
                name="upload_expires_idx"
            )
        ]