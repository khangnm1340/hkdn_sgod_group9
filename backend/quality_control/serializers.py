from rest_framework import serializers

from .models import QualityReport


class QualityReportSerializer(serializers.ModelSerializer):
    job_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = QualityReport
        fields = ("job_id", "results", "calculated_at")
