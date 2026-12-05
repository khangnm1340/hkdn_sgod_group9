import uuid
from django.conf import settings
from django.db import models


class Dataset(models.Model):
    """A container of images. For the MVP, only its creator can access it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="datasets",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.name



class Image(models.Model):
    """Metadata for an image used by Task, Job and Annotation."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="images",
    )

    task = models.ForeignKey(
        "tasks.Task",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="images",
    )

    job = models.ForeignKey(
        "tasks.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="images",
    )

    original_filename = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    relative_path = models.CharField(
        max_length=1024,
        blank=True,
        default="",
    )

    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()

    ordinal = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    size = models.PositiveBigIntegerField(default=0)

    checksum = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=(
                    models.Q(width__gt=0)
                    & models.Q(height__gt=0)
                ),
                name="image_dimensions_positive",
            ),
            models.UniqueConstraint(
                fields=["task", "ordinal"],
                name="unique_image_ordinal_per_task",
            ),
        )

    def __str__(self):
        return self.original_filename or str(self.id)
