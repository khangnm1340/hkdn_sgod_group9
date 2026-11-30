from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("annotations", "0001_initial"),
        ("datasets", "0002_owner_only_dataset"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="annotation",
            name="annotation_image_status_idx",
        ),
        migrations.RemoveField(model_name="annotation", name="status"),
        migrations.RemoveField(model_name="annotation", name="reviewed_by"),
        migrations.RemoveField(model_name="annotation", name="reviewed_at"),
        migrations.RemoveField(model_name="annotation", name="review_comment"),
    ]
