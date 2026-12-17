from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import QualityReport, QualitySettings


class QualitySettingsSerializer(serializers.Serializer):

    target_metric = serializers.ChoiceField(
        choices=QualitySettings.TargetMetric.choices
    )


class QualityReportSerializer(serializers.ModelSerializer):

    job_id = serializers.UUIDField(read_only=True)

    quality = serializers.SerializerMethodField()

    class Meta:
        model = QualityReport

        fields = (
            "job_id",
            "results",
            "calculated_at",
            "quality",
        )

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_quality(self, obj):

        target_metric = self.context.get(
            "target_metric",
            QualitySettings.TargetMetric.ACCURACY
        )

        if obj.results.get("status") != "evaluated":
            return None

        metrics = obj.results.get("metrics", {})

        return metrics.get(target_metric)