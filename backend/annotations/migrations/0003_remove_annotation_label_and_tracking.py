from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("annotations", "0002_remove_review_fields")]
    operations = [
        migrations.RemoveField("annotation", "label"),
        migrations.RemoveField("annotation", "version"),
        migrations.RemoveField("annotation", "updated_by"),
    ]
