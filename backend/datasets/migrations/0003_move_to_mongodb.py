from django.db import migrations


class Migration(migrations.Migration):
    """Datasets, members, images and jobs now live in MongoDB; image files in MinIO.

    Existing SQL rows are NOT copied: re-import projects after upgrading.
    """

    dependencies = [
        ('datasets', '0002_jobs'),
        ('annotations', '0002_move_to_mongodb'),
        ('imports', '0002_move_to_mongodb'),
    ]

    operations = [
        migrations.DeleteModel(name='Image'),
        migrations.DeleteModel(name='Job'),
        migrations.DeleteModel(name='DatasetMembership'),
        migrations.DeleteModel(name='Dataset'),
    ]
