from django.db import models


class QualityReport(models.Model):
    """Latest stored evaluation snapshot for each NORMAL Job."""

    job = models.OneToOneField(
        "datasets.Job", on_delete=models.CASCADE, related_name="quality_report"
    )
    results = models.JSONField(default=dict)
    calculated_at = models.DateTimeField(auto_now=True)
