
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("annotations", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="annotation",
            name="transcription",
            field=models.TextField(
                blank=True,
                null=True,
            ),
        ),

        migrations.AddField(
            model_name="label",
            name="kind",
            field=models.CharField(
                choices=[
                    ("ocr", "OCR"),
                    ("object", "Object"),
                ],
                default="object",
                max_length=10,
            ),
        ),
    ]
