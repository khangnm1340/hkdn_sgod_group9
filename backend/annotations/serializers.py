from rest_framework import serializers

from .models import Annotation


class AnnotationReadSerializer(serializers.ModelSerializer):
    label_name = serializers.CharField(source="label.name", read_only=True)
    label_kind = serializers.CharField(source="label.kind", read_only=True)

    class Meta:
        model = Annotation
        fields = [
            "id",
            "image_id",
            "label_id",
            "label_name",
            "label_kind",
            "shape_type",
            "points",
            "text_value",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
