from rest_framework import serializers

from datasets.constants import Kind

from .geometry import RECTANGLE, SHAPES, GeometryError, validate_shape


class AnnotationReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    media_id = serializers.UUIDField()
    kind = serializers.CharField()
    label = serializers.CharField()
    shape_type = serializers.CharField()
    points = serializers.ListField(child=serializers.ListField(child=serializers.FloatField()))
    bbox = serializers.ListField(child=serializers.FloatField(), min_length=4, max_length=4)
    text_value = serializers.CharField(allow_null=True, allow_blank=True)
    transcription = serializers.CharField(allow_null=True, allow_blank=True)
    status = serializers.CharField()
    created_by = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class ImageSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    original_filename = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    size_bytes = serializers.IntegerField()
    review_status = serializers.CharField()
    ocr_count = serializers.IntegerField()
    face_count = serializers.IntegerField()
    job_id = serializers.UUIDField(allow_null=True)
    can_edit = serializers.BooleanField()
    can_review = serializers.BooleanField()
    can_delete = serializers.BooleanField()


class ImageAnnotationsResponseSerializer(serializers.Serializer):
    image = ImageSummarySerializer()
    annotations = AnnotationReadSerializer(many=True)


class ReplaceAnnotationsSerializer(serializers.Serializer):
    annotations = serializers.ListField(child=serializers.DictField())


class AnnotationWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.values)
    label = serializers.CharField(max_length=60, required=False, allow_blank=True)
    shape_type = serializers.ChoiceField(choices=SHAPES, required=False)
    shape = serializers.ChoiceField(choices=SHAPES, required=False)
    points = serializers.ListField(child=serializers.ListField(), required=False)
    bbox = serializers.ListField(child=serializers.FloatField(), min_length=4, max_length=4, required=False)
    text_value = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)
    transcription = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)

    def validate(self, attrs):
        media = self.context["media"]
        shape = attrs.get("shape_type") or attrs.get("shape") or RECTANGLE
        points = attrs.get("points")
        if points is None and "bbox" in attrs:
            x, y, width, height = attrs["bbox"]
            points = [[x, y], [x + width, y + height]]
        if points is None:
            raise serializers.ValidationError({"points": "Provide points or a bbox."})
        try:
            points = validate_shape(shape, points, media["width"], media["height"])
        except GeometryError as exc:
            raise serializers.ValidationError({"points": str(exc)}) from exc

        text = attrs.get("text_value", attrs.get("transcription"))
        if attrs["kind"] == Kind.OCR:
            if "text_value" not in attrs and "transcription" not in attrs:
                raise serializers.ValidationError({"text_value": "OCR annotations require transcription text."})
            text = "" if text is None else text
        elif text not in (None, ""):
            raise serializers.ValidationError({"text_value": "Face annotations cannot contain OCR text."})
        else:
            text = None

        attrs["shape_type"] = shape
        attrs["points"] = points
        attrs["text_value"] = text
        attrs["label"] = (attrs.get("label") or attrs["kind"]).strip()
        return attrs
