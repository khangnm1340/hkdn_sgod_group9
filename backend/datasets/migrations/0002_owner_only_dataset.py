from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("datasets", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="dataset",
            name="created_by",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="owned_datasets",
                to="accounts.user",
            ),
        ),
        migrations.DeleteModel(name="DatasetMembership"),
    ]
