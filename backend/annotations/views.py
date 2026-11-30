from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.models import Dataset, Image

from .models import Annotation
from .serializers import (
    AnnotationCreateSerializer,
    AnnotationSerializer,
    AnnotationUpdateSerializer,
    LabelSerializer,
)


class StaleVersionError(APIException):
    status_code = 409
    default_detail = "This annotation was changed by someone else. Reload it before saving."
    default_code = "stale_version"


# Access rule for the MVP: only the dataset creator can see or change its data.
# Requests for other people's resources return 404, so their existence is not revealed.

def _owned_dataset(user, dataset_id):
    return get_object_or_404(Dataset, pk=dataset_id, created_by=user)


def _owned_image(user, image_id):
    return get_object_or_404(
        Image.objects.select_related("dataset"),
        pk=image_id,
        dataset__created_by=user,
    )


def _owned_annotations(user):
    return Annotation.objects.select_related("image", "label").filter(
        image__dataset__created_by=user
    )


class LabelListCreateView(APIView):
    """GET /api/v1/datasets/{dataset_id}/labels/ and POST the same path."""

    permission_classes = (IsAuthenticated,)

    def get(self, request, dataset_id):
        dataset = _owned_dataset(request.user, dataset_id)
        labels = dataset.labels.order_by("name")
        return Response(LabelSerializer(labels, many=True).data)

    def post(self, request, dataset_id):
        dataset = _owned_dataset(request.user, dataset_id)
        serializer = LabelSerializer(data=request.data, context={"dataset": dataset})
        serializer.is_valid(raise_exception=True)
        label = serializer.save(dataset=dataset)
        return Response(LabelSerializer(label).data, status=201)


class ImageAnnotationListCreateView(APIView):
    """GET and POST /api/v1/images/{image_id}/annotations/.

    POST draws a new rectangle or polygon on the image.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request, image_id):
        image = _owned_image(request.user, image_id)
        annotations = image.annotations.select_related("label").order_by("created_at")
        return Response(AnnotationSerializer(annotations, many=True).data)

    def post(self, request, image_id):
        image = _owned_image(request.user, image_id)
        serializer = AnnotationCreateSerializer(
            data=request.data,
            context={"image": image, "request": request},
        )
        serializer.is_valid(raise_exception=True)
        annotation = serializer.save()
        return Response(AnnotationSerializer(annotation).data, status=201)


class AnnotationDetailView(APIView):
    """GET, PATCH, and DELETE /api/v1/annotations/{annotation_id}/.

    PATCH with `points` resizes or moves the shape.
    PATCH with `label_id` changes the object's label.
    Both require `version` (the version the client last read).
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request, annotation_id):
        annotation = get_object_or_404(_owned_annotations(request.user), pk=annotation_id)
        return Response(AnnotationSerializer(annotation).data)

    def patch(self, request, annotation_id):
        with transaction.atomic():
            # Lock the row so two saves cannot both pass the version check.
            annotation = get_object_or_404(
                _owned_annotations(request.user).select_for_update(of=("self",)),
                pk=annotation_id,
            )

            serializer = AnnotationUpdateSerializer(
                data=request.data,
                context={"annotation": annotation},
            )
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data

            if data["version"] != annotation.version:
                raise StaleVersionError()

            if "label" in data:
                annotation.label = data["label"]
            if "points" in data:
                annotation.points = data["points"]

            annotation.version += 1
            annotation.updated_by = request.user
            annotation.save(
                update_fields=["label", "points", "version", "updated_by", "updated_at"]
            )

        return Response(AnnotationSerializer(annotation).data)

    def delete(self, request, annotation_id):
        annotation = get_object_or_404(_owned_annotations(request.user), pk=annotation_id)
        annotation.delete()
        return Response(status=204)