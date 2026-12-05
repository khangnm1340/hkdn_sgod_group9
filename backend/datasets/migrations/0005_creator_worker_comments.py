import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Comments on the "who" columns, shown in pgAdmin / DBeaver:

    datasets.created_by_id = người tạo project, jobs.created_by_id = người tạo job,
    jobs.assignee_id = người được giao làm job (worker).
    """

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('datasets', '0004_postgres_tables'),
    ]

    operations = [
        migrations.AlterField(
            model_name='dataset',
            name='created_by',
            field=models.ForeignKey(db_comment='Người tạo project (accounts_user.id)',
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='job',
            name='created_by',
            field=models.ForeignKey(db_comment='Người tạo job (accounts_user.id)',
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='job',
            name='assignee',
            field=models.ForeignKey(db_comment='Người được giao làm job - worker (accounts_user.id)',
                                    on_delete=django.db.models.deletion.PROTECT, related_name='assigned_jobs',
                                    to=settings.AUTH_USER_MODEL),
        ),
    ]
