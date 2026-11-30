from drf_spectacular.utils import extend_schema_field
from decimal import Decimal, InvalidOperation
from rest_framework import serializers
from .models import Annotation

class AnnotationSerializer(serializers.ModelSerializer):
    image_id = serializers.UUIDField(read_only=True)
    geometry = serializers.SerializerMethodField()
    class Meta:
        model = Annotation
        fields = ["id", "image_id", "kind", "geometry", "transcription", "version", "created_by", "updated_by", "created_at", "updated_at"]
        read_only_fields = ["id", "image_id", "version", "created_by", "updated_by", "created_at", "updated_at"]
    @extend_schema_field({"type": "object", "properties": {"x1": {"type": "number"}, "y1": {"type": "number"}, "x2": {"type": "number"}, "y2": {"type": "number"}}})
    def get_geometry(self, obj):
        return {"x1": float(obj.x1), "y1": float(obj.y1), "x2": float(obj.x2), "y2": float(obj.y2)}

@extend_schema_field({
    "type": "object",
    "required": ["x1", "y1", "x2", "y2"],
    "properties": {
        "x1": {"type": "number"}, "y1": {"type": "number"},
        "x2": {"type": "number"}, "y2": {"type": "number"},
    },
})

class GeometryField(serializers.DictField):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError("Geometry must be an object.")
        required = {"x1", "y1", "x2", "y2"}
        if set(data.keys()) != required:
            raise serializers.ValidationError("Geometry must contain x1, y1, x2 and y2.")
        values = {}
        for key in required:
            try:
                value = Decimal(str(data[key]))
            except (InvalidOperation, TypeError, ValueError):
                raise serializers.ValidationError({key: "A valid number is required."})
            if not value.is_finite():
                raise serializers.ValidationError({key: "A finite number is required."})
            values[key] = value
        if values["x1"] < 0 or values["y1"] < 0:
            raise serializers.ValidationError("The top-left coordinates cannot be negative.")
        if values["x2"] <= values["x1"]:
            raise serializers.ValidationError({"x2": "Must be greater than x1."})
        if values["y2"] <= values["y1"]:
            raise serializers.ValidationError({"y2": "Must be greater than y1."})
        return values

class CreateAnnotationSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Annotation.KIND_CHOICES)
    geometry = GeometryField()
    transcription = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    def validate(self, attrs):
        text = attrs.get("transcription")
        if attrs["kind"] == Annotation.OCR and text is None:
            raise serializers.ValidationError({"transcription": "OCR annotations require transcription; empty text is allowed."})
        if attrs["kind"] == Annotation.FACE and text is not None:
            raise serializers.ValidationError({"transcription": "Face annotations must not have transcription."})
        image = self.context["image"]
        box = attrs["geometry"]
        if box["x2"] > image.width or box["y2"] > image.height:
            raise serializers.ValidationError({"geometry": "The bounding box must be inside image boundaries."})
        return attrs

class UpdateOCRTextSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    transcription = serializers.CharField(required=True, allow_blank=True, allow_null=False)
    def validate(self, attrs):
        if self.context["annotation"].kind != Annotation.OCR:
            raise serializers.ValidationError({"transcription": "Only OCR annotations have editable text."})
        return attrs
