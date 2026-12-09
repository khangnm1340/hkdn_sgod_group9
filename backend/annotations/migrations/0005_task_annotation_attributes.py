"""Preserve annotations while renaming their task and import provenance fields."""
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = True

    dependencies = [
        ("annotations", "0004_rename_annotation_media_to_image"),
        ("datasets", "0005_task_image_workflow"),
    ]

    operations = [
        migrations.RenameField(
            model_name="annotation",
            old_name="dataset",
            new_name="task",
        ),
        migrations.RenameField(
            model_name="annotation",
            old_name="import_batch_id",
            new_name="import_request_id",
        ),
        migrations.AddField(
            model_name="annotation",
            name="attributes",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
