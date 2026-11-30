
from rest_framework import serializers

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
        ]
class ImageUploadResponseSerializer(serializers.Serializer):
    images = ImageReadSerializer(many=True)
    task_status = serializers.ChoiceField(choices=Task.Status.choices)   