"""DRF views for YOLOv8n face auto-annotation."""

from __future__ import annotations

from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from annotations.models import Annotation
from annotations.serializers import AnnotationWriteSerializer
from annotations.views import _annotation_data
from datasets import repo
from datasets.constants import Kind
from datasets.job_services import refresh_job_status
from imports.services import write_annotation_snapshots
from store.db import now
from store.objects import ObjectNotFound, get_store, key_of

from .client import FaceAIError, FaceAIUnavailableError, check_health, detect_faces
from .models import FaceDetectionRequest
from .serializers import (
    FaceAIHealthResponseSerializer,
    FaceDetectRequestSerializer,
    FaceDetectResponseSerializer,
)


def _error_response(status_code: int, code: str, message: str) -> Response:
    return Response({"error": {"code": code, "message": message}}, status=status_code)


class FaceAIHealthView(APIView):
    """Return health status of the external YOLOv8n face AI service."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(tags=["Face AI"], responses=FaceAIHealthResponseSerializer)
    def get(self, request):
        try:
            payload = check_health()
        except FaceAIUnavailableError as exc:
            return _error_response(503, "ai_service_unavailable", str(exc))
        return Response(payload)


class ImageFaceDetectView(APIView):
    """Run YOLOv8n face detection on one image and persist face annotations."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=["Face AI"],
        request=FaceDetectRequestSerializer,
        responses={200: FaceDetectResponseSerializer},
    )
    def post(self, request, image_id):
        req_serializer = FaceDetectRequestSerializer(data=request.data)
        req_serializer.is_valid(raise_exception=True)
        threshold = req_serializer.validated_data["threshold"]
        mode = req_serializer.validated_data["mode"]

        found = repo.image_for(request.user.id, str(image_id))
        if found is None:
            raise Http404
        image, task = found

        if not repo.is_creator(task, request.user.id):
            return _error_response(403, "permission_denied", "You cannot annotate this image.")

        record = FaceDetectionRequest.objects.create(
            image_id=image["_id"],
            created_by=request.user,
            threshold=threshold,
            mode=mode,
            status=FaceDetectionRequest.Status.STARTED,
        )

        try:
            image_bytes = get_store().get(key_of(image["storage"]))
        except ObjectNotFound:
            record.status = FaceDetectionRequest.Status.FAILED
            record.error = "Image file is missing from storage."
            record.save(update_fields=["status", "error"])
            return _error_response(404, "image_file_missing", record.error)

        try:
            raw_annotations = detect_faces(
                image_bytes=image_bytes,
                filename=image["original_filename"],
                threshold=threshold,
            )
        except FaceAIUnavailableError as exc:
            record.status = FaceDetectionRequest.Status.FAILED
            record.error = str(exc)
            record.save(update_fields=["status", "error"])
            return _error_response(503, "ai_service_unavailable", str(exc))
        except FaceAIError as exc:
            record.status = FaceDetectionRequest.Status.FAILED
            record.error = str(exc)
            record.save(update_fields=["status", "error"])
            return _error_response(502, "ai_detection_failed", str(exc))

        validated_items = []
        for item in raw_annotations:
            ann_serializer = AnnotationWriteSerializer(
                data={
                    "kind": Kind.FACE,
                    "shape_type": item.get("shape_type", "rectangle"),
                    "points": item.get("points"),
                    "bbox": item.get("bbox"),
                },
                context={"image": image, "task": task},
            )
            if not ann_serializer.is_valid():
                continue
            values = ann_serializer.validated_data
            xs, ys = zip(*values["points"])
            validated_items.append((values, (min(xs), min(ys), max(xs), max(ys))))

        timestamp = now()
        with transaction.atomic():
            if mode == FaceDetectionRequest.Mode.REPLACE:
                Annotation.objects.filter(image_id=image["_id"], kind=Kind.FACE).delete()

            start_n = Annotation.objects.filter(image_id=image["_id"]).count() + 1
            docs = [
                repo.new_annotation_doc(
                    task["_id"],
                    image["_id"],
                    n,
                    Kind.FACE,
                    *bbox,
                    None,
                    request.user.id,
                    "ai",
                    request_id=str(record.id),
                    t=timestamp,
                    shape_type=values["shape_type"],
                    points=values["points"],
                    attributes=values["attributes"],
                )
                for n, (values, bbox) in enumerate(validated_items, start=start_n)
            ]
            if docs:
                repo.insert_annotations(docs)
            repo.touch(task["_id"])

            record.status = FaceDetectionRequest.Status.FINISHED
            record.faces_detected = len(docs)
            record.save(update_fields=["status", "faces_detected"])

        refresh_job_status(image.get("job_id"))
        write_annotation_snapshots([image])

        all_annotations = Annotation.objects.filter(image_id=image["_id"]).order_by("n", "created_at")
        return Response(
            {
                "request_id": str(record.id),
                "status": record.status,
                "faces_detected": record.faces_detected,
                "annotations": [_annotation_data(a) for a in all_annotations],
            }
        )