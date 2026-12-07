from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("annotations", "0001_initial")]

    operations = [
        migrations.RemoveIndex(model_name="annotation", name="ann_dataset_status_idx"),
        migrations.RemoveField(model_name="annotation", name="status"),
        migrations.RemoveField(model_name="annotation", name="reviewed_at"),
        migrations.RemoveField(model_name="annotation", name="reviewed_by"),
    ]
