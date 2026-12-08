from rest_framework import serializers

from .geometry import (
    POLYGON,
    RECTANGLE,
    GeometryError,
    validate_shape,
)

from .models import Annotation


def _points_field(**kwargs):
    """A list of [x, y] pairs."""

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


class AnnotationSerializer(serializers.ModelSerializer):

    image_id = serializers.UUIDField(
        read_only=True,
    )

    created_by = serializers.IntegerField(
        source="created_by_id",
        read_only=True,
    )

    class Meta:
        model = Annotation

        fields = (
            "id",
            "image_id",
            "kind",
            "shape",
            "points",
            "transcription",
            "created_by",
            "created_at",
            "updated_at",
        )

        read_only_fields = fields


class AnnotationCreateSerializer(serializers.Serializer):

    kind = serializers.ChoiceField(
        choices=Annotation.Kind.choices,
    )

    shape = serializers.ChoiceField(
        choices=(RECTANGLE, POLYGON),
    )

    points = _points_field()

    transcription = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):

        image = self.context["image"]

        # Validate geometry
        try:
            attrs["points"] = validate_shape(
                attrs["shape"],
                attrs["points"],
                image.width,
                image.height,
            )

        except GeometryError as exc:
            raise serializers.ValidationError({
                "points": [str(exc)]
            })

        # Validate transcription by kind
        if attrs["kind"] == Annotation.Kind.OCR:

            if "transcription" not in attrs:
                attrs["transcription"] = ""

            elif attrs["transcription"] is None:
                raise serializers.ValidationError({
                    "transcription": [
                        "OCR transcription cannot be null."
                    ]
                })

        else:

            if attrs.get("transcription") is not None:
                raise serializers.ValidationError({
                    "transcription": [
                        "Face annotations do not support transcription."
                    ]
                })

            attrs["transcription"] = None

        return attrs

    def create(self, validated_data):

        user = self.context["request"].user

        return Annotation.objects.create(
            image=self.context["image"],
            kind=validated_data["kind"],
            shape=validated_data["shape"],
            points=validated_data["points"],
            transcription=validated_data["transcription"],
            created_by=user,
        )


class AnnotationUpdateSerializer(serializers.Serializer):

    kind = serializers.ChoiceField(
        choices=Annotation.Kind.choices,
        required=False,
    )

    points = _points_field(
        required=False,
    )

    transcription = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):

        # Reject empty update requests
        if not any(
            field in attrs
            for field in (
                "kind",
                "points",
                "transcription",
            )
        ):
            raise serializers.ValidationError(
                "Provide kind, points, or transcription."
            )

        annotation = self.context["annotation"]

        image = annotation.image

        target_kind = attrs.get(
            "kind",
            annotation.kind,
        )

        # Validate geometry
        if "points" in attrs:

            try:
                attrs["points"] = validate_shape(
                    annotation.shape,
                    attrs["points"],
                    image.width,
                    image.height,
                )

            except GeometryError as exc:
                raise serializers.ValidationError({
                    "points": [str(exc)]
                })

        # Validate transcription based on target kind
        if target_kind == Annotation.Kind.OCR:

            if "transcription" in attrs:

                if attrs["transcription"] is None:
                    raise serializers.ValidationError({
                        "transcription": [
                            "OCR transcription cannot be null."
                        ]
                    })

            elif (
                annotation.kind != Annotation.Kind.OCR
                or annotation.transcription is None
            ):
                attrs["transcription"] = ""

        else:

            if attrs.get("transcription") is not None:
                raise serializers.ValidationError({
                    "transcription": [
                        "Face annotations do not support transcription."
                    ]
                })

            attrs["transcription"] = None

        return attrs