import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Label(models.Model):
    """A task-level annotation class, such as text_region or face."""

    class Kind(models.TextChoices):
        TEXT_REGION = "text_region", "Text region"
        FACE = "face", "Face"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        "tasks.Task",
        on_delete=models.CASCADE,
        related_name="labels",
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    color = models.CharField(max_length=7, default="#3366cc")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["task", "name"],
                name="unique_label_name_per_task",
            ),
        ]
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class Annotation(models.Model):
    """A labeled rectangle or polygon stored in original-image pixels."""

    class ShapeType(models.TextChoices):
        RECTANGLE = "rectangle", "Rectangle"
        POLYGON = "polygon", "Polygon"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        "tasks.Image",
        on_delete=models.CASCADE,
        related_name="annotations",
    )
    label = models.ForeignKey(
        Label,
        on_delete=models.PROTECT,
        related_name="annotations",
    )
    shape_type = models.CharField(max_length=20, choices=ShapeType.choices)
    # Rectangles use two opposite corners; polygons use three or more points.
    points = models.JSONField()
    text_value = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_annotations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

    def clean(self):
        errors = {}

        if self.image_id and self.label_id and self.image.task_id != self.label.task_id:
            errors["label"] = "The label and image must belong to the same task."

        if not isinstance(self.points, list):
            errors["points"] = "Points must be a list of [x, y] pairs."
        else:
            minimum = 2 if self.shape_type == self.ShapeType.RECTANGLE else 3
            if len(self.points) < minimum or (
                self.shape_type == self.ShapeType.RECTANGLE and len(self.points) != 2
            ):
                errors["points"] = (
                    "A rectangle requires two opposite corners; "
                    "a polygon requires at least three points."
                )
            elif self.image_id:
                for point in self.points:
                    if (
                        not isinstance(point, (list, tuple))
                        or len(point) != 2
                        or any(
                            isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            for value in point
                        )
                    ):
                        errors["points"] = "Every point must contain numeric x and y values."
                        break
                    x, y = point
                    if not (0 <= x <= self.image.width and 0 <= y <= self.image.height):
                        errors["points"] = "Points must fall within the image dimensions."
                        break

                if (
                    self.shape_type == self.ShapeType.RECTANGLE
                    and "points" not in errors
                    and (self.points[0][0] >= self.points[1][0]
                         or self.points[0][1] >= self.points[1][1])
                ):
                    errors["points"] = (
                        "Rectangle points must be ordered top-left then bottom-right."
                    )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.label.name} on {self.image.filename}"
