import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Annotations are stored in PostgreSQL again (table "annotations")."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('annotations', '0002_move_to_mongodb'),
        ('datasets', '0004_postgres_tables'),
    ]

    operations = [
        migrations.CreateModel(
            name='Annotation',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('n', models.PositiveIntegerField(default=1)),
                ('kind', models.CharField(choices=[('ocr', 'ocr'), ('face', 'face')], max_length=10)),
                ('label', models.CharField(max_length=60)),
                ('x1', models.FloatField()),
                ('y1', models.FloatField()),
                ('x2', models.FloatField()),
                ('y2', models.FloatField()),
                ('transcription', models.TextField(blank=True, null=True)),
                ('status', models.CharField(choices=[('unlabeled', 'unlabeled'), ('pending', 'pending'),
                                                     ('approved', 'approved'), ('rejected', 'rejected')],
                                            default='pending', max_length=20)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('version', models.PositiveIntegerField(default=1)),
                ('source', models.CharField(default='manual', max_length=20)),
                ('import_batch_id', models.CharField(blank=True, db_index=True, max_length=36, null=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('created_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name='+', to=settings.AUTH_USER_MODEL)),
                ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='annotations',
                                              to='datasets.dataset')),
                ('media', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='annotations',
                                            to='datasets.media')),
                ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name='+', to=settings.AUTH_USER_MODEL)),
                ('updated_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'annotations',
                'indexes': [
                    models.Index(fields=['media', 'kind'], name='ann_media_kind_idx'),
                    models.Index(fields=['dataset', 'status'], name='ann_dataset_status_idx'),
                ],
            },
        ),
    ]
