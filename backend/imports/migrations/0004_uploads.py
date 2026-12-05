import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Chunked (resumable) uploads, like CVAT's TUS uploads."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('imports', '0003_postgres_tables'),
        ('datasets', '0005_creator_worker_comments'),
    ]

    operations = [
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
