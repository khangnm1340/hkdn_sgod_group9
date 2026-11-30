import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from django.db.models import F, Q


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("datasets", "0001_initial"),
    ]
    operations = [
        migrations.CreateModel(
            name="Annotation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("ocr", "OCR"), ("face", "Face")], max_length=10)),
                ("x1", models.DecimalField(decimal_places=3, max_digits=12)),
                ("y1", models.DecimalField(decimal_places=3, max_digits=12)),
                ("x2", models.DecimalField(decimal_places=3, max_digits=12)),
                ("y2", models.DecimalField(decimal_places=3, max_digits=12)),
                ("transcription", models.TextField(blank=True, null=True)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")], default="pending", max_length=10)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_comment", models.TextField(blank=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_annotations", to=settings.AUTH_USER_MODEL)),
                ("image", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="annotations", to="datasets.image")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_annotations", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="updated_annotations", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["created_at", "id"],
                "indexes": [
                    models.Index(fields=["image", "kind"], name="annotation_image_kind_idx"),
                    models.Index(fields=["image", "status"], name="annotation_image_status_idx"),
                    models.Index(fields=["created_by", "created_at"], name="annotation_author_created_idx"),
                ],
                "constraints": [
                    models.CheckConstraint(condition=Q(x1__gte=0), name="annotation_x1_nonnegative"),
                    models.CheckConstraint(condition=Q(y1__gte=0), name="annotation_y1_nonnegative"),
                    models.CheckConstraint(condition=Q(x2__gt=F("x1")), name="annotation_x2_gt_x1"),
                    models.CheckConstraint(condition=Q(y2__gt=F("y1")), name="annotation_y2_gt_y1"),
                    models.CheckConstraint(condition=(Q(kind="ocr", transcription__isnull=False) | Q(kind="face", transcription__isnull=True)), name="annotation_transcription_matches_kind"),
                ],
            },
        ),
    ]
