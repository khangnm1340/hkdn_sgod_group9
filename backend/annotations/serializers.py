from rest_framework import serializers

from datasets.attributes import (
    AttributeValidationError,
    resolve_annotation_attributes,
)
from datasets.constants import Kind
from datasets.models import AILabelTag

from .geometry import RECTANGLE, SHAPES, GeometryError, validate_shape


class AnnotationReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    image_id = serializers.UUIDField()
    kind = serializers.CharField()
    shape_type = serializers.CharField()
    points = serializers.ListField(child=serializers.ListField(child=serializers.FloatField()))
    bbox = serializers.ListField(child=serializers.FloatField(), min_length=4, max_length=4)
    text_value = serializers.CharField(allow_null=True, allow_blank=True)
    transcription = serializers.CharField(allow_null=True, allow_blank=True)
    attributes = serializers.DictField()
    created_by = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class ImageSummarySerializer(serializers.Serializer):
    qc_status = serializers.CharField(required=False)
    ai_tag = serializers.ChoiceField(choices=AILabelTag.choices, allow_null=True, required=False)
    ai_reviewed_empty = serializers.BooleanField(required=False)
    id = serializers.UUIDField()
    original_filename = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    size_bytes = serializers.IntegerField()
    ocr_count = serializers.IntegerField()
    face_count = serializers.IntegerField()
    job_id = serializers.UUIDField(allow_null=True)
    can_edit = serializers.BooleanField()
    can_delete = serializers.BooleanField()


class ImageAnnotationsResponseSerializer(serializers.Serializer):
    image = ImageSummarySerializer()
    annotations = AnnotationReadSerializer(many=True)


class ReplaceAnnotationsSerializer(serializers.Serializer):
    annotations = serializers.ListField(child=serializers.DictField())


class AnnotationWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.values)
    shape_type = serializers.ChoiceField(choices=SHAPES, required=False)
    shape = serializers.ChoiceField(choices=SHAPES, required=False)
    points = serializers.ListField(child=serializers.ListField(), required=False)
    bbox = serializers.ListField(child=serializers.FloatField(), min_length=4, max_length=4, required=False)
    text_value = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)
    transcription = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)

    attributes = serializers.DictField(required=False)

    def validate(self, attrs):
        image = self.context["image"]
        shape = attrs.get("shape_type") or attrs.get("shape") or RECTANGLE
        points = attrs.get("points")
        if points is None and "bbox" in attrs:
            x, y, width, height = attrs["bbox"]
            points = [[x, y], [x + width, y + height]]
        if points is None:
            raise serializers.ValidationError({"points": "Provide points or a bbox."})
        try:
            points = validate_shape(shape, points, image["width"], image["height"])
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

        # The view supplies the authorized task. For PATCH within the same
        # kind, it also supplies existing values; for a kind change it does not.
        definitions = self.context["task"].get("attributes", {})
        try:
            attrs["attributes"] = resolve_annotation_attributes(
                definitions,
                attrs["kind"],
                attrs.get("attributes", {}),
                existing=self.context.get("existing_attributes"),
            )
        except AttributeValidationError as exc:
            raise serializers.ValidationError({"attributes": str(exc)}) from exc

        attrs["shape_type"] = shape
        attrs["points"] = points
        attrs["text_value"] = text
        return attrs
