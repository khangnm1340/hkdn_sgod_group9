from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("datasets", "0001_initial")]

    operations = [
        migrations.RemoveIndex(model_name="media", name="media_job_review_idx"),
        migrations.RemoveConstraint(model_name="datasetmember", name="unique_dataset_member"),
        migrations.DeleteModel(name="DatasetMember"),
        migrations.RemoveField(model_name="job", name="stage"),
        migrations.AlterField(
            model_name="job", name="status",
            field=models.CharField(choices=[("in_progress", "in_progress"), ("completed", "completed")],
                                   default="in_progress", max_length=20),
        ),
        migrations.RemoveField(model_name="media", name="review_status"),
    ]
