"""Models for tracking background AI Auto-Annotation requests."""

from __future__ import annotations

import uuid

from django.db import models


class LambdaRequest(models.Model):
    STATUS_QUEUED = "queued"
    STATUS_STARTED = "started"
    STATUS_FINISHED = "finished"
    STATUS_FAILED = "failed"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_QUEUED, "Queued"),
        (STATUS_STARTED, "Started"),
        (STATUS_FINISHED, "Finished"),
        (STATUS_FAILED, "Failed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    function_id = models.CharField(max_length=128)
    task = models.ForeignKey("datasets.Task", on_delete=models.CASCADE, related_name="lambda_requests")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    total_images = models.IntegerField(default=0)
    processed_images = models.IntegerField(default=0)
    progress = models.FloatField(default=0.0)
    metrics = models.JSONField(default=dict, blank=True)
    results = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
