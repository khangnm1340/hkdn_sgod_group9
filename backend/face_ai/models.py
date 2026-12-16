"""Models for tracking YOLOv8n face auto-annotation requests."""

import uuid

from django.conf import settings
from django.db import models


class FaceDetectionRequest(models.Model):
    """Audit record for each face auto-annotation request on an image."""

    class Mode(models.TextChoices):
        MERGE = "merge", "Merge"
        REPLACE = "replace", "Replace"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        STARTED = "started", "Started"
        FINISHED = "finished", "Finished"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        "datasets.Image",
        on_delete=models.CASCADE,
        related_name="face_detection_requests",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="face_detection_requests",
    )
    threshold = models.FloatField(default=0.5)
    mode = models.CharField(max_length=16, choices=Mode.choices, default=Mode.MERGE)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    faces_detected = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"FaceDetect({self.image_id}, {self.status}, faces={self.faces_detected})"