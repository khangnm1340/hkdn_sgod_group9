import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Projects (datasets), jobs and images (media) in PostgreSQL; image files in the local storage folder.

    One migration for the current tables (replaces the old 0001-0005 chain, which had
    the MongoDB step).
    """

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Dataset',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=150)),
                ('description', models.TextField(blank=True, default='')),
                ('labels', models.JSONField(blank=True, default=list)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('job_seq', models.PositiveIntegerField(default=0)),
                ('media_seq', models.PositiveIntegerField(default=0)),
                ('created_by', models.ForeignKey(db_comment='Người tạo project (accounts_user.id)',
                                                 on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'datasets',
                'indexes': [models.Index(fields=['created_at'], name='dataset_created_idx')],
            },
        ),
        migrations.CreateModel(
            name='DatasetMember',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('role', models.CharField(choices=[('owner', 'owner'), ('annotator', 'annotator'),
                                                   ('reviewer', 'reviewer')], max_length=20)),
                ('added_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('added_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                               related_name='+', to=settings.AUTH_USER_MODEL)),
                ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='members',
                                              to='datasets.dataset')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='dataset_members',
                                           to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'dataset_members',
                'constraints': [models.UniqueConstraint(fields=('dataset', 'user'), name='unique_dataset_member')],
            },
        ),
        migrations.CreateModel(
            name='Job',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('seq', models.PositiveIntegerField()),
                ('stage', models.CharField(choices=[('worker', 'worker'), ('reviewer', 'reviewer')], default='worker',
                                           max_length=20)),
                ('status', models.CharField(choices=[('in_progress', 'in_progress'), ('rejected', 'rejected'),
                                                     ('completed', 'completed')], default='in_progress',
                                            max_length=20)),
                ('quantity', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('assignee', models.ForeignKey(db_comment='Người được giao làm job - worker (accounts_user.id)',
                                               on_delete=django.db.models.deletion.PROTECT,
                                               related_name='assigned_jobs', to=settings.AUTH_USER_MODEL)),
                ('created_by', models.ForeignKey(db_comment='Người tạo job (accounts_user.id)',
                                                 on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                                 to=settings.AUTH_USER_MODEL)),
                ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='jobs',
                                              to='datasets.dataset')),
            ],
            options={
                'db_table': 'jobs',
                'indexes': [models.Index(fields=['assignee', 'status'], name='job_assignee_status_idx')],
                'constraints': [models.UniqueConstraint(fields=('dataset', 'seq'), name='unique_job_seq')],
            },
        ),
        migrations.CreateModel(
            name='Media',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('order', models.PositiveIntegerField()),
                ('original_filename', models.CharField(max_length=255)),
                ('width', models.PositiveIntegerField()),
                ('height', models.PositiveIntegerField()),
                ('mime_type', models.CharField(max_length=50)),
                ('size_bytes', models.PositiveBigIntegerField()),
                ('sha256', models.CharField(max_length=64)),
                ('file_path', models.CharField(max_length=500)),
                ('review_status', models.CharField(choices=[('unlabeled', 'unlabeled'), ('pending', 'pending'),
                                                            ('approved', 'approved'), ('rejected', 'rejected')],
                                                   default='unlabeled', max_length=20)),
                ('import_batch_id', models.CharField(blank=True, db_index=True, max_length=36, null=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='media',
                                              to='datasets.dataset')),
                ('job', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                          related_name='media', to='datasets.job')),
                ('uploaded_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                                  to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'media',
                'indexes': [
                    models.Index(fields=['dataset', 'order'], name='media_dataset_order_idx'),
                    models.Index(fields=['job', 'review_status'], name='media_job_review_idx'),
                ],
            },
        ),
    ]
