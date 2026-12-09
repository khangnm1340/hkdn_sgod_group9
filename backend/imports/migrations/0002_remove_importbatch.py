"""Retire the legacy ImportBatch table after renaming task/image models."""
from django.db import migrations


class Migration(migrations.Migration):
    atomic = True

    dependencies = [
        ("imports", "0001_initial"),
        ("datasets", "0005_task_image_workflow"),
        ("annotations", "0005_task_annotation_attributes"),
    ]

    operations = [
        migrations.DeleteModel(name="ImportBatch"),
    ]
