"""PostgreSQL table of annotation boxes (OCR text regions and faces).

Coordinates are pixels with three decimals, origin at the top-left corner of the image.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from datasets.constants import Kind


class Annotation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    task = models.ForeignKey(
        "datasets.Task",
        on_delete=models.CASCADE,
        related_name="annotations",
    )

    image = models.ForeignKey(
        "datasets.Image",
        on_delete=models.CASCADE,
        related_name="annotations",
    )

    n = models.PositiveIntegerField(default=1)  # position in the file / editor

    kind = models.CharField(
        max_length=10,
        choices=[(k, k) for k in Kind.values],
    )

    shape_type = models.CharField(
        max_length=20,
        choices=(("rectangle", "rectangle"), ("polygon", "polygon")),
        default="rectangle",
    )

    points = models.JSONField(default=list)

    x1 = models.FloatField()
    y1 = models.FloatField()
    x2 = models.FloatField()
    y2 = models.FloatField()

    transcription = models.TextField(null=True, blank=True)  # OCR text, None for faces

    # Dynamic attribute values defined by the parent Task for this kind.
    attributes = models.JSONField(default=dict, blank=True)

    source = models.CharField(max_length=20, default="manual")  # "import" | "manual"
    import_request_id = models.CharField(max_length=36, null=True, blank=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    @property
    def text_value(self):
        return self.transcription

    @text_value.setter
    def text_value(self, value):
        self.transcription = value

    class Meta:
        db_table = "annotations"
        indexes = [
            models.Index(fields=["image", "kind"], name="ann_image_kind_idx"),
        ]