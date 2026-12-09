"""Rename existing tables/models in place and extend the job workflow."""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    atomic = True

    dependencies = [
        ("datasets", "0004_alter_dataset_options_alter_media_options"),
        ("annotations", "0004_rename_annotation_media_to_image"),
        ("imports", "0001_initial"),
    ]

    operations = [
        migrations.RenameModel(old_name="Dataset", new_name="Task"),
        migrations.RenameModel(old_name="Media", new_name="Image"),
        migrations.AlterModelTable(name="task", table="tasks"),
        migrations.AlterModelTable(name="image", table="images"),
        migrations.RenameField(model_name="task", old_name="media_seq", new_name="image_seq"),
        migrations.RenameIndex(model_name="task", old_name="dataset_created_idx", new_name="task_created_idx"),
        migrations.AddField(model_name="task", name="attributes", field=models.JSONField(blank=True, default=dict)),
        # Remove dependent index/constraint before altering their fields.
        migrations.RemoveIndex(model_name="job", name="job_assignee_status_idx"),
        migrations.RemoveField(model_name="job", name="assignee"),
        migrations.RemoveConstraint(model_name="job", name="unique_job_seq"),
        migrations.RenameField(model_name="job", old_name="dataset", new_name="task"),
        migrations.AddConstraint(model_name="job", constraint=models.UniqueConstraint(fields=("task", "seq"), name="unique_job_seq")),
        migrations.RemoveIndex(model_name="image", name="media_dataset_order_idx"),
        migrations.RenameField(model_name="image", old_name="dataset", new_name="task"),
        migrations.AlterField(model_name="image", name="task", field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="images", to="datasets.task")),
        migrations.AlterField(model_name="image", name="job", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="images", to="datasets.job")),
        # Preserve historical provenance values. Do not manufacture new request IDs.
        migrations.RenameField(model_name="image", old_name="import_batch_id", new_name="import_request_id"),
        migrations.AddIndex(model_name="image", index=models.Index(fields=["task", "order"], name="image_task_order_idx")),
        migrations.AddField(model_name="job", name="last_image", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="datasets.image")),
    ]
