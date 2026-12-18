"""DRF serializers for face auto-annotation endpoints."""

from rest_framework import serializers

from annotations.serializers import AnnotationReadSerializer

from .models import FaceDetectionRequest


class FaceAIHealthResponseSerializer(serializers.Serializer):
    """Health status payload returned by the face AI service."""

    status = serializers.CharField()
    service = serializers.CharField()
    model_loaded = serializers.BooleanField()


class FaceDetectRequestSerializer(serializers.Serializer):
    """Input options for running face detection on a single image."""

    threshold = serializers.FloatField(
        default=0.5,
        min_value=0.01,
        max_value=1.0,
        required=False,
        help_text="Confidence threshold in (0, 1].",
    )
    mode = serializers.ChoiceField(
        choices=FaceDetectionRequest.Mode.values,
        default=FaceDetectionRequest.Mode.MERGE,
        required=False,
        help_text="merge keeps existing face boxes; replace removes existing face boxes first.",
    )


class FaceDetectResponseSerializer(serializers.Serializer):
    """Response payload returned after running face auto-annotation."""

    request_id = serializers.UUIDField()
    status = serializers.CharField()
    faces_detected = serializers.IntegerField()
    annotations = AnnotationReadSerializer(many=True)


class JobFaceDetectResponseSerializer(serializers.Serializer):
    """Response payload returned after running batch face auto-annotation on a job."""

    job_id = serializers.UUIDField()
    status = serializers.CharField()
    total_images = serializers.IntegerField()
    processed_images = serializers.IntegerField()
    skipped_images = serializers.IntegerField()
    faces_detected = serializers.IntegerField()
    mode = serializers.CharField()