"""Column comment only: datasets.created_by_id = người tạo task (the UI calls a project "Task")."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('datasets', '0005_creator_worker_comments'),
    ]

    operations = [
        migrations.AlterField(
            model_name='dataset',
            name='created_by',
            field=models.ForeignKey(db_comment='Người tạo task (accounts_user.id)',
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to=settings.AUTH_USER_MODEL),
        ),
    ]
