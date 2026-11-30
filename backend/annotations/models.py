import uuid
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from datasets.models import Image

class Annotation(models.Model):
    """Minimal OCR/Face rectangle annotation, owned through its dataset."""
    OCR = "ocr"
    FACE = "face"
    KIND_CHOICES = [(OCR, "OCR"), (FACE, "Face")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(Image, on_delete=models.CASCADE, related_name="annotations")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    x1 = models.DecimalField(max_digits=12, decimal_places=3)
    y1 = models.DecimalField(max_digits=12, decimal_places=3)
    x2 = models.DecimalField(max_digits=12, decimal_places=3)
    y2 = models.DecimalField(max_digits=12, decimal_places=3)
    transcription = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_annotations")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_annotations")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["image", "kind"], name="annotation_image_kind_idx"), models.Index(fields=["created_by", "created_at"], name="annotation_author_created_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(x1__gte=0), name="annotation_x1_nonnegative"),
            models.CheckConstraint(condition=Q(y1__gte=0), name="annotation_y1_nonnegative"),
            models.CheckConstraint(condition=Q(x2__gt=F("x1")), name="annotation_x2_gt_x1"),
            models.CheckConstraint(condition=Q(y2__gt=F("y1")), name="annotation_y2_gt_y1"),
            models.CheckConstraint(condition=(Q(kind="ocr", transcription__isnull=False) | Q(kind="face", transcription__isnull=True)), name="annotation_transcription_matches_kind"),
        ]
    def __str__(self):
        return f"{self.kind} annotation {self.id}"
