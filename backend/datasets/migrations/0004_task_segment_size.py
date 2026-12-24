from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("datasets", "0003_ai_label_jobs")]

    operations = [
        migrations.AddField(
            model_name="task",
            name="segment_size",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
