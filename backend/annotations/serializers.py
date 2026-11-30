from rest_framework import serializers

from .geometry import POLYGON, RECTANGLE, GeometryError, validate_shape
from .models import Annotation, Label


def _points_field(**kwargs):
    """A list of [x, y] pairs. Shape rules (count, bounds) are checked in validate()."""
    return serializers.ListField(
        child=serializers.ListField(
            child=serializers.FloatField(),
            min_length=2,
            max_length=2,
        ),
        min_length=2,
        allow_empty=False,
        **kwargs,
    )


class LabelSerializer(serializers.ModelSerializer):
    class Meta:
        model = Label
        fields = ("id", "name", "color", "created_at")
        read_only_fields = ("id", "created_at")

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Label name cannot be blank.")
        return value

    def validate(self, attrs):
        dataset = self.context["dataset"]
        if Label.objects.filter(dataset=dataset, name=attrs["name"]).exists():
            raise serializers.ValidationError(
                {"name": ["A label with this name already exists in the dataset."]}
            )
        return attrs


class AnnotationSerializer(serializers.ModelSerializer):
    """Read representation returned by GET and by successful writes."""

    image_id = serializers.UUIDField(read_only=True)
    label_id = serializers.UUIDField(read_only=True)
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    updated_by = serializers.IntegerField(source="updated_by_id", read_only=True)

    class Meta:
        model = Annotation
        fields = (
            "id",
            "image_id",
            "label_id",
            "shape",
            "points",
            "version",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        )


class AnnotationCreateSerializer(serializers.Serializer):
    label_id = serializers.UUIDField()
    shape = serializers.ChoiceField(choices=(RECTANGLE, POLYGON))
    points = _points_field()

    def validate(self, attrs):
        image = self.context["image"]

        try:
            label = Label.objects.get(pk=attrs["label_id"], dataset_id=image.dataset_id)
        except Label.DoesNotExist:
            raise serializers.ValidationError(
                {"label_id": ["No label with this id exists in the image's dataset."]}
            )

        try:
            points = validate_shape(attrs["shape"], attrs["points"], image.width, image.height)
        except GeometryError as exc:
            raise serializers.ValidationError({"points": [str(exc)]})

        attrs["label"] = label
        attrs["points"] = points
        return attrs

    def create(self, validated_data):
        user = self.context["request"].user
        return Annotation.objects.create(
            image=self.context["image"],
            label=validated_data["label"],
            shape=validated_data["shape"],
            points=validated_data["points"],
            created_by=user,
            updated_by=user,
        )


class AnnotationUpdateSerializer(serializers.Serializer):
    """Edit geometry (resize/move) and/or change the label.

    The shape type cannot change: a rectangle stays a rectangle.
    `version` is required so that a stale edit is rejected instead of overwriting newer work.
    """

    version = serializers.IntegerField(min_value=1)
    label_id = serializers.UUIDField(required=False)
    points = _points_field(required=False)

    def validate(self, attrs):
        if "label_id" not in attrs and "points" not in attrs:
            raise serializers.ValidationError("Provide label_id, points, or both.")

        annotation = self.context["annotation"]
        image = annotation.image

        if "label_id" in attrs:
            try:
                attrs["label"] = Label.objects.get(
                    pk=attrs.pop("label_id"), dataset_id=image.dataset_id
                )
            except Label.DoesNotExist:
                raise serializers.ValidationError(
                    {"label_id": ["No label with this id exists in the image's dataset."]}
                )

        if "points" in attrs:
            try:
                attrs["points"] = validate_shape(
                    annotation.shape, attrs["points"], image.width, image.height
                )
            except GeometryError as exc:
                raise serializers.ValidationError({"points": [str(exc)]})

        return attrs