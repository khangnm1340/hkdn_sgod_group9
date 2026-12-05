from django.db import migrations


class Migration(migrations.Migration):
    """Annotations now live in MongoDB (collection "annotations")."""

    dependencies = [
        ('annotations', '0001_initial'),
        ('datasets', '0002_jobs'),
    ]

    operations = [
        migrations.DeleteModel(name='Annotation'),
    ]
