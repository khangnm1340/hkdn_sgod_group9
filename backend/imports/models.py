"""PostgreSQL tables for imports: staged ZIP batches and background import/export requests."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def staging_upload_to(instance, filename):
    """Kept only because migration 0001_initial references it; no longer used."""
    return f"staging/{instance.id}.zip"


class ImportBatch(models.Model):
    """"Create Project" import: a validated ZIP waiting for confirmation (POST /imports/…)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="import_batches")
    dataset_name = models.CharField(max_length=150)
    original_filename = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=20)  # validated | failed | imported
    report = models.JSONField(null=True, blank=True)
    staged_key = models.CharField(max_length=500, null=True, blank=True)  # file in local storage
    dataset = models.ForeignKey("datasets.Dataset", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "import_batches"
        indexes = [models.Index(fields=["user", "status", "expires_at"], name="batch_user_status_idx")]


class BackgroundRequest(models.Model):
    """One "Import dataset" / "Export dataset" run (CVAT /api/requests): status, progress, result."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=20)  # queued | started | finished | failed
    progress = models.FloatField(default=0.0)
    message = models.TextField(blank=True, default="")
    # operation
    op_type = models.CharField(max_length=30)  # import:dataset | export:dataset
    target = models.CharField(max_length=20, default="project")  # project | job
    project = models.ForeignKey("datasets.Dataset", on_delete=models.CASCADE, null=True, related_name="+")
    job_id = models.UUIDField(null=True, blank=True)
    format = models.CharField(max_length=40)
    save_images = models.BooleanField(null=True, blank=True)
    filename = models.CharField(max_length=255, blank=True, default="")
    # timing
    created_date = models.DateTimeField(default=timezone.now)
    started_date = models.DateTimeField(null=True, blank=True)
    finished_date = models.DateTimeField(null=True, blank=True)
    expiry_date = models.DateTimeField()
    # files / results
    staged_key = models.CharField(max_length=500, null=True, blank=True)  # import: uploaded file
    result_key = models.CharField(max_length=500, null=True, blank=True)  # export: ZIP
    result_id = models.CharField(max_length=36, null=True, blank=True)    # import: project id
    report = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "requests"
        indexes = [
            models.Index(fields=["owner", "created_date"], name="request_owner_created_idx"),
            models.Index(fields=["status", "expiry_date"], name="request_status_expiry_idx"),
        ]


class Upload(models.Model):
    """A file being uploaded in chunks (TUS-style, like CVAT's resumable uploads).

    POST creates the row with the final ``length``; each PATCH appends bytes to
    ``storage_key`` (the received size is the file size on disk). When the file is
    complete, "Import dataset" takes it over with ``upload_id`` and the row is deleted.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
                              db_comment="Người tải file lên (accounts_user.id)")
    project = models.ForeignKey("datasets.Dataset", on_delete=models.CASCADE, related_name="+",
                                db_comment="Project sẽ import file này")
    filename = models.CharField(max_length=255)
    length = models.BigIntegerField(db_comment="Dung lượng đầy đủ của file (byte)")
    storage_key = models.CharField(max_length=500, db_comment="File tạm trong STORAGE_DIR")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_comment="Chưa tải xong trước thời điểm này thì bị xóa")

    class Meta:
        db_table = "uploads"
        indexes = [models.Index(fields=["expires_at"], name="upload_expires_idx")]
