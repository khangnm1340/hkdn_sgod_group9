from django.db import transaction
from django.shortcuts import get_object_or_404

from drf_spectacular.utils import extend_schema

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.models import Image

from .models import Annotation

from .serializers import (
    AnnotationCreateSerializer,
    AnnotationSerializer,
    AnnotationUpdateSerializer,
)


def _owned_image(user, image_id):

    return get_object_or_404(
        Image.objects.select_related("dataset"),
        pk=image_id,
        dataset__created_by=user,
    )


def _owned_annotations(user):

    return Annotation.objects.select_related(
        "image"
    ).filter(
        image__dataset__created_by=user
    )


class ImageAnnotationListCreateView(APIView):
    """List and create annotations on an image."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(
        responses=AnnotationSerializer(many=True),
        tags=["Annotations"],
    )
    def get(self, request, image_id):

        image = _owned_image(
            request.user,
            image_id,
        )

        annotations = image.annotations.order_by(
            "created_at"
        )

        return Response(
            AnnotationSerializer(
                annotations,
                many=True,
            ).data
        )

    @extend_schema(
        request=AnnotationCreateSerializer,
        responses={201: AnnotationSerializer},
        description=(
            "Draw rectangle or polygon. "
            "Kind must be OCR or Face."
        ),
        tags=["Annotations"],
    )
    def post(self, request, image_id):

        image = _owned_image(
            request.user,
            image_id,
        )

        serializer = AnnotationCreateSerializer(
            data=request.data,
            context={
                "image": image,
                "request": request,
            },
        )

        serializer.is_valid(
            raise_exception=True
        )

        annotation = serializer.save()

        return Response(
            AnnotationSerializer(annotation).data,
            status=201,
        )


class AnnotationDetailView(APIView):
    """Retrieve, update and delete an annotation."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(
        responses=AnnotationSerializer,
        tags=["Annotations"],
    )
    def get(self, request, annotation_id):

        annotation = get_object_or_404(
            _owned_annotations(request.user),
            pk=annotation_id,
        )

        return Response(
            AnnotationSerializer(annotation).data
        )

    @extend_schema(
        request=AnnotationUpdateSerializer,
        responses={200: AnnotationSerializer},
        description=(
            "Resize box (points), "
            "change label (kind: ocr or face), "
            "or edit OCR transcription."
        ),
        tags=["Annotations"],
    )
    def patch(self, request, annotation_id):

        with transaction.atomic():

            annotation = get_object_or_404(
                _owned_annotations(request.user)
                .select_for_update(of=("self",)),
                pk=annotation_id,
            )

            serializer = AnnotationUpdateSerializer(
                data=request.data,
                context={
                    "annotation": annotation,
                },
            )

            serializer.is_valid(
                raise_exception=True
            )

            data = serializer.validated_data

            # Change Label
            if "kind" in data:
                annotation.kind = data["kind"]

            # Resize Box
            if "points" in data:
                annotation.points = data["points"]

            # Edit OCR Transcription
            if "transcription" in data:
                annotation.transcription = data[
                    "transcription"
                ]

            # Save Annotation
            annotation.save(
                update_fields=[
                    "kind",
                    "points",
                    "transcription",
                    "updated_at",
                ]
            )

        return Response(
            AnnotationSerializer(annotation).data
        )

    @extend_schema(
        responses={204: None},
        tags=["Annotations"],
    )
    def delete(self, request, annotation_id):

        annotation = get_object_or_404(
            _owned_annotations(request.user),
            pk=annotation_id,
        )

        annotation.delete()

        return Response(status=204)