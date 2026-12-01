import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


def mark_labeled_images_pending(apps, schema_editor):
    """Images that already have annotations start as "pending", not "unlabeled"."""
    Image = apps.get_model("datasets", "Image")
    Annotation = apps.get_model("annotations", "Annotation")
    Image.objects.filter(id__in=Annotation.objects.values("image_id")).update(review_status="pending")


class Migration(migrations.Migration):

    dependencies = [
        ('datasets', '0001_initial'),
        ('annotations', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='dataset',
            name='job_seq',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.CreateModel(
            name='Job',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('seq', models.PositiveIntegerField()),
                ('stage', models.CharField(choices=[('worker', 'Worker'), ('reviewer', 'Reviewer')], default='worker', max_length=10)),
                ('status', models.CharField(choices=[('in_progress', 'In Progress'), ('rejected', 'Rejected'), ('completed', 'Completed')], default='in_progress', max_length=12)),
                ('quantity', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('assignee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='jobs', to=settings.AUTH_USER_MODEL)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='jobs', to='datasets.dataset')),
            ],
        ),
        migrations.AddField(
            model_name='image',
            name='review_status',
            field=models.CharField(choices=[('unlabeled', 'Unlabeled'), ('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='unlabeled', max_length=10),
        ),
        migrations.AddField(
            model_name='image',
            name='job',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='images', to='datasets.job'),
        ),
        migrations.AddConstraint(
            model_name='job',
            constraint=models.UniqueConstraint(fields=('dataset', 'seq'), name='unique_job_seq'),
        ),
        migrations.AddConstraint(
            model_name='job',
            constraint=models.CheckConstraint(condition=models.Q(('quantity__gte', 1), ('quantity__lte', 100)), name='job_quantity_1_100'),
        ),
        migrations.AddIndex(
            model_name='job',
            index=models.Index(fields=['dataset', 'status'], name='job_dataset_status_idx'),
        ),
        migrations.AddIndex(
            model_name='job',
            index=models.Index(fields=['assignee', 'status'], name='job_assignee_status_idx'),
        ),
        migrations.AddIndex(
            model_name='image',
            index=models.Index(fields=['job', 'review_status'], name='img_job_status_idx'),
        ),
        migrations.RunPython(mark_labeled_images_pending, migrations.RunPython.noop),
    ]
