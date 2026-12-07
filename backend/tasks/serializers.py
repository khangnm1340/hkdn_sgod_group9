"""Request / response shapes of /api/v1/tasks/{id}/images/ (same fields as branch thu_create-task-local-image).

The data itself comes from tasks/shapes.py; these classes validate input and describe
the responses in Swagger (/api/docs/).
"""

from rest_framework import serializers

TASK_STATUSES = [("uploading", "Uploading"), ("ready", "Ready")]


class ImageUploadSerializer(serializers.Serializer):
    files = serializers.ListField(child=serializers.ImageField(), allow_empty=False)


class ImageReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    filename = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    ordinal = serializers.IntegerField(help_text="0-based position of the image inside its task")
    size = serializers.IntegerField()
    checksum = serializers.CharField()
    file_url = serializers.URLField()


class ImageUploadResponseSerializer(serializers.Serializer):
    images = ImageReadSerializer(many=True)
    task_status = serializers.ChoiceField(choices=TASK_STATUSES)
