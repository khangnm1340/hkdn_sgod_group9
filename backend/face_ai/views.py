"""DRF views for YOLOv8n face auto-annotation."""

from __future__ import annotations

from collections import defaultdict
import io
from pathlib import Path
import uuid
import zipfile

from django.db import transaction
from django.db.models import Count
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

from .client import (
    FaceAIError,
    FaceAIUnavailableError,
    check_health,
    detect_faces,
    detect_faces_batch,
)
from .models import FaceDetectionRequest
from .serializers import (
    FaceAIHealthResponseSerializer,
    FaceDetectRequestSerializer,
    FaceDetectResponseSerializer,
    JobFaceDetectResponseSerializer,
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


def _zip_entry_ext(image: dict) -> str:
    if image.get("mime_type") == "image/png":
        return ".png"
    ext = Path(image.get("original_filename") or "").suffix.lower()
    if ext in {".jpg", ".jpeg", ".png"}:
        return ext
    return ".jpg"


class JobFaceDetectView(APIView):
    """Run batch YOLOv8n face detection across all images of a job in one ZIP request."""

    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=["Face AI"],
        request=FaceDetectRequestSerializer,
        responses={200: JobFaceDetectResponseSerializer},
    )
    def post(self, request, job_id):
        req_serializer = FaceDetectRequestSerializer(data=request.data)
        req_serializer.is_valid(raise_exception=True)
        threshold = req_serializer.validated_data["threshold"]
        mode = req_serializer.validated_data["mode"]

        found = repo.job_for(request.user.id, str(job_id))
        if found is None:
            raise Http404
        job, task = found

        if not repo.is_creator(task, request.user.id):
            return _error_response(403, "permission_denied", "You cannot annotate this job.")

        images = repo.image_list(task["_id"], job_id=job["_id"])
        if not images:
            return _error_response(400, "empty_job", "Job has no images to auto-label.")

        store = get_store()
        zip_buf = io.BytesIO()
        entry_to_image: dict[str, dict] = {}
        missing_files = 0

        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_STORED) as zf:
            for img in images:
                try:
                    data = store.get(key_of(img["storage"]))
                except ObjectNotFound:
                    missing_files += 1
                    continue
                entry_name = f"{img['_id']}{_zip_entry_ext(img)}"
                zf.writestr(entry_name, data)
                entry_to_image[entry_name] = img

        if not entry_to_image:
            return _error_response(404, "image_file_missing", "Image files for this job are missing from storage.")

        batch_timeout = max(30, min(600, 30 + len(entry_to_image) * 3))
        try:
            ai_payload = detect_faces_batch(
                zip_bytes=zip_buf.getvalue(),
                filename=f"job-{job['seq']}.zip",
                threshold=threshold,
                job_id=job["_id"],
                timeout=batch_timeout,
            )
        except FaceAIUnavailableError as exc:
            return _error_response(503, "ai_service_unavailable", str(exc))
        except FaceAIError as exc:
            return _error_response(502, "ai_detection_failed", str(exc))

        result_data = ai_payload.get("result") or {}
        raw_annotations = list(result_data.get("annotations") or [])

        grouped: dict[str, list[dict]] = defaultdict(list)
        for item in raw_annotations:
            fname = item.get("image_file_name")
            if fname in entry_to_image:
                grouped[fname].append(item)

        batch_request_id = str(uuid.uuid4())
        timestamp = now()
        packed_images = list(entry_to_image.values())
        packed_ids = [img["_id"] for img in packed_images]

        validated_by_image: dict[str, list[tuple[dict, tuple[float, float, float, float]]]] = {}
        for entry_name, img in entry_to_image.items():
            valid_items = []
            for item in grouped.get(entry_name, []):
                ann_serializer = AnnotationWriteSerializer(
                    data={
                        "kind": Kind.FACE,
                        "shape_type": item.get("shape_type", "rectangle"),
                        "points": item.get("points"),
                        "bbox": item.get("bbox"),
                    },
                    context={"image": img, "task": task},
                )
                if not ann_serializer.is_valid():
                    continue
                values = ann_serializer.validated_data
                xs, ys = zip(*values["points"])
                valid_items.append((values, (min(xs), min(ys), max(xs), max(ys))))
            validated_by_image[img["_id"]] = valid_items

        total_faces_saved = 0
        with transaction.atomic():
            if mode == FaceDetectionRequest.Mode.REPLACE:
                Annotation.objects.filter(image_id__in=packed_ids, kind=Kind.FACE).delete()

            existing_counts = {
                str(row["image_id"]): row["c"]
                for row in Annotation.objects.filter(image_id__in=packed_ids)
                .values("image_id")
                .annotate(c=Count("id"))
            }

            all_docs = []
            audit_records = []
            for img in packed_images:
                img_id = img["_id"]
                items = validated_by_image[img_id]
                start_n = existing_counts.get(img_id, 0) + 1
                for n, (values, bbox) in enumerate(items, start=start_n):
                    all_docs.append(
                        repo.new_annotation_doc(
                            task["_id"],
                            img_id,
                            n,
                            Kind.FACE,
                            *bbox,
                            None,
                            request.user.id,
                            "ai",
                            request_id=batch_request_id,
                            t=timestamp,
                            shape_type=values["shape_type"],
                            points=values["points"],
                            attributes=values["attributes"],
                        )
                    )
                total_faces_saved += len(items)
                audit_records.append(
                    FaceDetectionRequest(
                        image_id=img_id,
                        created_by=request.user,
                        threshold=threshold,
                        mode=mode,
                        status=FaceDetectionRequest.Status.FINISHED,
                        faces_detected=len(items),
                    )
                )

            if all_docs:
                repo.insert_annotations(all_docs)
            if audit_records:
                FaceDetectionRequest.objects.bulk_create(audit_records)
            repo.touch(task["_id"])

        refresh_job_status(job["_id"])
        write_annotation_snapshots(packed_images)

        ai_skipped = int(ai_payload.get("skipped_images") or 0)
        processed_count = max(0, len(packed_images) - ai_skipped)
        return Response(
            {
                "job_id": job["_id"],
                "status": FaceDetectionRequest.Status.FINISHED,
                "total_images": len(images),
                "processed_images": processed_count,
                "skipped_images": missing_files + ai_skipped,
                "faces_detected": total_faces_saved,
                "mode": mode,
            }
        )