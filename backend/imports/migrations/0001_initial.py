import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Import batches, background import/export requests and chunked uploads, in PostgreSQL."""

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('datasets', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='ImportBatch',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('dataset_name', models.CharField(max_length=150)),
                ('original_filename', models.CharField(blank=True, default='', max_length=255)),
                ('status', models.CharField(max_length=20)),
                ('report', models.JSONField(blank=True, null=True)),
                ('staged_key', models.CharField(blank=True, max_length=500, null=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('expires_at', models.DateTimeField()),
                ('confirmed_at', models.DateTimeField(blank=True, null=True)),
                ('dataset', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name='+', to='datasets.dataset')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='import_batches',
                                           to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'import_batches',
                'indexes': [models.Index(fields=['user', 'status', 'expires_at'], name='batch_user_status_idx')],
            },
        ),
        migrations.CreateModel(
            name='BackgroundRequest',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('status', models.CharField(max_length=20)),
                ('progress', models.FloatField(default=0.0)),
                ('message', models.TextField(blank=True, default='')),
                ('op_type', models.CharField(max_length=30)),
                ('target', models.CharField(default='project', max_length=20)),
                ('job_id', models.UUIDField(blank=True, null=True)),
                ('format', models.CharField(max_length=40)),
                ('save_images', models.BooleanField(blank=True, null=True)),
                ('filename', models.CharField(blank=True, default='', max_length=255)),
                ('created_date', models.DateTimeField(default=django.utils.timezone.now)),
                ('started_date', models.DateTimeField(blank=True, null=True)),
                ('finished_date', models.DateTimeField(blank=True, null=True)),
                ('expiry_date', models.DateTimeField()),
                ('staged_key', models.CharField(blank=True, max_length=500, null=True)),
                ('result_key', models.CharField(blank=True, max_length=500, null=True)),
                ('result_id', models.CharField(blank=True, max_length=36, null=True)),
                ('report', models.JSONField(blank=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                            to=settings.AUTH_USER_MODEL)),
                ('project', models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE,
                                              related_name='+', to='datasets.dataset')),
            ],
            options={
                'db_table': 'requests',
                'indexes': [
                    models.Index(fields=['owner', 'created_date'], name='request_owner_created_idx'),
                    models.Index(fields=['status', 'expiry_date'], name='request_status_expiry_idx'),
                ],
            },
        ),
        migrations.CreateModel(
            name='Upload',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('filename', models.CharField(max_length=255)),
                ('length', models.BigIntegerField(db_comment='Dung lượng đầy đủ của file (byte)')),
                ('storage_key', models.CharField(db_comment='File tạm trong STORAGE_DIR', max_length=500)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('expires_at', models.DateTimeField(db_comment='Chưa tải xong trước thời điểm này thì bị xóa')),
                ('owner', models.ForeignKey(db_comment='Người tải file lên (accounts_user.id)',
                                            on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                            to=settings.AUTH_USER_MODEL)),
                ('project', models.ForeignKey(db_comment='Project sẽ import file này',
                                              on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                              to='datasets.dataset')),
            ],
            options={
                'db_table': 'uploads',
                'indexes': [models.Index(fields=['expires_at'], name='upload_expires_idx')],
            },
        ),
    ]
