"""Models for Native Functions (/api/functions/...)."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class NativeFunction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="native_functions",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=150)
    provider = models.CharField(max_length=64, default="nuclio")
    url = models.URLField(max_length=500, blank=True, default="")
    api_key = models.CharField(max_length=255, blank=True, default="")
    kind = models.CharField(max_length=32, default="ocr")
    description = models.TextField(blank=True, default="")
    labels = models.JSONField(default=list, blank=True)
    preview_image = models.BinaryField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
