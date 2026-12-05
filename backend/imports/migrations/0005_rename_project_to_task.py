"""Rename "project" to "task" in the requests / uploads tables (the UI and API call it Task).

    requests.project_id -> requests.task_id     requests.target 'project' -> 'task'
    uploads.project_id  -> uploads.task_id

Existing rows are kept: the columns are renamed in place and old requests get target 'task'.
"""

import django.db.models.deletion
from django.db import migrations, models


def project_to_task(apps, schema_editor):
    BackgroundRequest = apps.get_model("imports", "BackgroundRequest")
    BackgroundRequest.objects.filter(target="project").update(target="task")


def task_to_project(apps, schema_editor):
    BackgroundRequest = apps.get_model("imports", "BackgroundRequest")
    BackgroundRequest.objects.filter(target="task").update(target="project")


class Migration(migrations.Migration):

    dependencies = [
        ('datasets', '0005_creator_worker_comments'),
        ('imports', '0004_uploads'),
    ]

    operations = [
        migrations.RenameField(model_name='backgroundrequest', old_name='project', new_name='task'),
        migrations.RenameField(model_name='upload', old_name='project', new_name='task'),
        migrations.AlterField(
            model_name='backgroundrequest',
            name='target',
            field=models.CharField(default='task', max_length=20),
        ),
        migrations.AlterField(
            model_name='upload',
            name='task',
            field=models.ForeignKey(db_comment='Task sẽ import file này',
                                    on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                    to='datasets.dataset'),
        ),
        migrations.RunPython(project_to_task, task_to_project),
    ]
