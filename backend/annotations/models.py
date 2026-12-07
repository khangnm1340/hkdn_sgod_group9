"""PostgreSQL table of annotation boxes (OCR text regions and faces).

Coordinates are pixels with three decimals, origin at the top-left corner of the image.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from datasets.constants import Kind, Review


class Annotation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey("datasets.Dataset", on_delete=models.CASCADE, related_name="annotations")
    media = models.ForeignKey("datasets.Media", on_delete=models.CASCADE, related_name="annotations")
    n = models.PositiveIntegerField(default=1)  # position in the file / editor
    kind = models.CharField(max_length=10, choices=[(k, k) for k in Kind.values])
    label = models.CharField(max_length=60)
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
    status = models.CharField(max_length=20, choices=[(s, s) for s in Review.values], default=Review.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    source = models.CharField(max_length=20, default="manual")  # "import" | "manual"
    import_batch_id = models.CharField(max_length=36, null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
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
            models.Index(fields=["media", "kind"], name="ann_media_kind_idx"),
            models.Index(fields=["dataset", "status"], name="ann_dataset_status_idx"),
        ]
