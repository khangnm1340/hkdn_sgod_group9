from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("annotations", "0003_remove_annotation_label_and_tracking")]
    operations = [
        migrations.RemoveIndex(model_name="annotation", name="ann_media_kind_idx"),
        migrations.RenameField(model_name="annotation", old_name="media", new_name="image"),
        migrations.AddIndex(
            model_name="annotation",
            index=models.Index(fields=["image", "kind"], name="ann_image_kind_idx"),
        ),
    ]
