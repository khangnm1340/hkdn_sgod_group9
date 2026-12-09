from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("datasets", "0002_remove_mvp_role_and_review_fields")]
    operations = [
        migrations.RemoveField("dataset", "labels"),
    ]
