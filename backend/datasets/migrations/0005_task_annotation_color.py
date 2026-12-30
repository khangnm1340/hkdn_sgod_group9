from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("datasets", "0004_task_segment_size")]

    operations = [
        migrations.AddField(
            model_name="task",
            name="annotation_color",
            field=models.CharField(blank=True, max_length=7, null=True),
        ),
    ]
