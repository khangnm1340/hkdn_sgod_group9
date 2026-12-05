from django.db import migrations


class Migration(migrations.Migration):
    """Import batches now live in MongoDB (collection "import_batches"), staged ZIPs in MinIO."""

    dependencies = [
        ('imports', '0001_initial'),
    ]

    operations = [
        migrations.DeleteModel(name='ImportBatch'),
    ]
