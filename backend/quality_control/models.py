from django.db import models


class QualityReport(models.Model):
    """Latest stored evaluation snapshot for each NORMAL Job."""

    job = models.OneToOneField(
        "datasets.Job", on_delete=models.CASCADE, related_name="quality_report"
    )
    results = models.JSONField(default=dict)
    calculated_at = models.DateTimeField(auto_now=True)

class QualitySettings(models.Model):

    class TargetMetric(models.TextChoices):
        ACCURACY = "accuracy", "Accuracy"
        PRECISION = "precision", "Precision"
        RECALL = "recall", "Recall"

    task = models.OneToOneField(
        "datasets.Task",
        on_delete=models.CASCADE,
        related_name="quality_settings"
    )

    target_metric = models.CharField(
        max_length=20,
        choices=TargetMetric.choices,
        default=TargetMetric.ACCURACY
    )