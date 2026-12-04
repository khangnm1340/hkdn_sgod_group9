import uuid

from django.conf import settings
from django.db import models

from datasets.models import Image

from .geometry import POLYGON, RECTANGLE


class Annotation(models.Model):
    """A rectangle or polygon drawn on an image."""

    class Kind(models.TextChoices):
        OCR = "ocr", "OCR"
        FACE = "face", "Face"

    class Shape(models.TextChoices):
        RECTANGLE = RECTANGLE, "Rectangle"
        POLYGON = POLYGON, "Polygon"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    image = models.ForeignKey(
        Image,
        on_delete=models.CASCADE,
        related_name="annotations",
    )

    kind = models.CharField(
        max_length=10,
        choices=Kind.choices,
        default=Kind.FACE,
    )

    shape = models.CharField(
        max_length=20,
        choices=Shape.choices,
    )

    points = models.JSONField()

    transcription = models.TextField(
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_annotations",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.shape}:{self.kind}"