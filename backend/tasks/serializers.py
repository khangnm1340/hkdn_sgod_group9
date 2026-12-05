from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from annotations.serializers import AnnotationSerializer
from datasets.models import Image


class ImageReadSerializer(serializers.ModelSerializer):

    filename = serializers.CharField(
        source="original_filename",
        read_only=True,
    )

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

        url = reverse(
            "task-image-file",
            kwargs={"image_id": image.pk},
        )

        request = self.context.get("request")

        return (
            request.build_absolute_uri(url)
            if request
            else url
        )

class TaskImageFrameResponseSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    ordinal = serializers.IntegerField()
    total_images = serializers.IntegerField()
    previous_ordinal = serializers.IntegerField(allow_null=True)
    next_ordinal = serializers.IntegerField(allow_null=True)
    image = ImageReadSerializer()
    annotations = AnnotationSerializer(many=True)
