import uuid

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from datasets.models import Image

from .geometry import POLYGON, RECTANGLE

COLOR_VALIDATOR = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message="Color must be a hex value such as #3366cc.",
)


class Label(models.Model):
   

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(
        "datasets.Dataset",
        on_delete=models.CASCADE,
        related_name="labels",
    )
    name = models.CharField(max_length=100)
    color = models.CharField(max_length=7, default="#3366cc", validators=[COLOR_VALIDATOR])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["dataset", "name"],
                name="unique_label_name_per_dataset",
            ),
        )

    def __str__(self) -> str:
        return self.name


class Annotation(models.Model):
    """A rectangle or polygon drawn on an image and assigned to one label.

    Points are stored in original-image pixel coordinates as [[x, y], ...].
    A rectangle has exactly 2 points (top-left, bottom-right).
    A polygon has at least 3 points.
    """

    class Shape(models.TextChoices):
        RECTANGLE = RECTANGLE, "Rectangle"
        POLYGON = POLYGON, "Polygon"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        Image,
        on_delete=models.CASCADE,
        related_name="annotations",
    )
    label = models.ForeignKey(
        Label,
        on_delete=models.PROTECT,
        related_name="annotations",
    )
    shape = models.CharField(max_length=20, choices=Shape.choices)
    points = models.JSONField()
    # Starts at 1 and increments on every successful edit. Clients send the
    # version they last read; a mismatch means someone else saved first.
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_annotations",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_annotations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.shape}:{self.label}"