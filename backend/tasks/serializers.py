from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from annotations.serializers import AnnotationReadSerializer

from .models import Image, Task


class TaskCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = ["id", "name", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]

    def validate_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Task name cannot be empty."
            )

        return value


class TaskReadSerializer(serializers.ModelSerializer):
    image_count = serializers.IntegerField(
        source="images.count",
        read_only=True,
    )

    class Meta:
        model = Task
        fields = [
            "id",
            "name",
            "status",
            "image_count",
            "created_at",
            "updated_at",
        ]


class ImageUploadSerializer(serializers.Serializer):
    files = serializers.ListField(
        child=serializers.ImageField(),
        allow_empty=False,
    )


class ImageReadSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = Image
        fields = [
            "id",
            "filename",
            "width",
            "height",
            "ordinal",
            "size",
            "checksum",
            "file_url",
        ]

    @extend_schema_field(OpenApiTypes.URI)
    def get_file_url(self, image) -> str:
        url = reverse("task-image-file", kwargs={"image_id": image.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class TaskImageFrameResponseSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    ordinal = serializers.IntegerField()
    total_images = serializers.IntegerField()
    previous_ordinal = serializers.IntegerField(allow_null=True)
    next_ordinal = serializers.IntegerField(allow_null=True)
    image = ImageReadSerializer()
    annotations = AnnotationReadSerializer(many=True)


class ImageUploadResponseSerializer(serializers.Serializer):
    images = ImageReadSerializer(many=True)
    task_status = serializers.ChoiceField(choices=Task.Status.choices)
