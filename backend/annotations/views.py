from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from datasets.constants import JobType
from datasets.job_services import refresh_job_status
from imports.services import annotation_snapshot_key, write_annotation_snapshots
from store.db import now
from store.objects import delete_quietly

from .models import Annotation
from .serializers import (
    AnnotationReadSerializer,
    AnnotationWriteSerializer,
    ImageAnnotationsResponseSerializer,
    ReplaceAnnotationsSerializer,
)


def _image_for(user, image_id):
    found = repo.image_for(user.id, str(image_id))

    if found is None:
        raise Http404

    return found


def _can_edit(image, task, user_id):
    return repo.is_creator(task, user_id)


def _annotation_data(a):
    width, height = a.x2 - a.x1, a.y2 - a.y1

    return {
        "id": str(a.id),
        "image_id": str(a.image_id),
        "job_id": str(a.job_id) if a.job_id else None,
        "is_ground_truth": a.is_ground_truth,
        "kind": a.kind,
        "shape_type": a.shape_type,
        "points": a.points or [[a.x1, a.y1], [a.x2, a.y2]],
        "bbox": [a.x1, a.y1, width, height],
        "text_value": a.transcription,
        "transcription": a.transcription,
        "attributes": a.attributes,
        "created_by": a.created_by_id,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }


def _resolve_scope(request, image, task, job_id=None) -> tuple[bool, str | None, dict | None]:
    """Resolve annotation isolation scope: ``(is_ground_truth, gt_job_id, job_doc)``.

    When ``job_id`` (URL kwarg or query parameter) points to a Ground Truth job,
    operations are strictly isolated to that GT job's annotations on ``image``.
    Otherwise operations apply strictly to regular annotations (``is_ground_truth=False``).
    """
    raw_job_id = str(job_id) if job_id is not None else request.query_params.get("job_id")
    if not raw_job_id:
        return False, None, None

    found = repo.job_for(request.user.id, raw_job_id)
    if found is None:
        raise Http404
    job, _job_task = found
    if job["task_id"] != task["_id"] or not repo.image_in_job(job, image["_id"]):
        raise Http404

    if job.get("job_type") == JobType.GROUND_TRUTH:
        return True, job["_id"], job
    return False, None, job


def _scoped_annotations_qs(image_id: str, *, is_ground_truth: bool = False, gt_job_id: str | None = None):
    qs = Annotation.objects.filter(image_id=image_id, is_ground_truth=is_ground_truth)
    if is_ground_truth:
        qs = qs.filter(job_id=gt_job_id)
    else:
        qs = qs.filter(job__isnull=True)
    return qs.order_by("n", "created_at")


def _image_summary(image, task, user_id, *, is_ground_truth: bool = False, gt_job_id: str | None = None):
    """Return the editor image payload used by the task/job API contract."""

    from datasets.job_views import _image_json

    job = repo.get_job(image["job_id"]) if image.get("job_id") else None

    counts = repo.annotation_counts(
        [image["_id"]],
        is_ground_truth=is_ground_truth,
        job_id=gt_job_id,
    )

    return _image_json(image, job, task, user_id, counts)


def _validate_one(data, image, task, *, existing_attributes=None):
    serializer = AnnotationWriteSerializer(
        data=data,
        context={
            "image": image,
            "task": task,
            "existing_attributes": existing_attributes,
        }
    )

    serializer.is_valid(raise_exception=True)

    values = serializer.validated_data

    xs, ys = zip(*values["points"])

    return values, (
        min(xs),
        min(ys),
        max(xs),
        max(ys)
    )


def _validation_details(error, index):
    detail = getattr(error, "detail", {})

    field, messages = next(
        iter(detail.items()),
        ("annotation", ["Invalid annotation."])
    )

    message = str(
        messages[0]
        if isinstance(messages, (list, tuple))
        else messages
    )

    lowered = message.casefold()

    if "outside the image" in lowered or "outside image" in lowered:
        code = "bbox_out_of_bounds"

    elif "require transcription" in lowered:
        code = "missing_transcription"

    else:
        code = "invalid_annotation"

    return {
        "index": index,
        "field": field,
        "code": code,
        "message": message
    }


def _new_doc(image, task, values, bbox, user_id, index, timestamp, *, is_ground_truth=False, gt_job_id=None):
    return repo.new_annotation_doc(
        task["_id"],
        image["_id"],
        index,
        values["kind"],
        *bbox,
        values["text_value"],
        user_id,
        "manual",
        t=timestamp,
        shape_type=values["shape_type"],
        points=values["points"],
        attributes=values["attributes"],
        is_ground_truth=is_ground_truth,
        job_id=gt_job_id,
    )


def _persist(image, task, docs, *, is_ground_truth=False, gt_job_id=None):
    ids = [image["_id"]]

    with transaction.atomic():
        repo.delete_annotations(ids, is_ground_truth=is_ground_truth, job_id=gt_job_id)

        if docs:
            repo.insert_annotations(docs)

        if is_ground_truth and gt_job_id:
            repo.invalidate_ground_truth(gt_job_id)
            repo.update_job(gt_job_id)

        repo.touch(task["_id"])

    if not is_ground_truth:
        refresh_job_status(image.get("job_id"))
        write_annotation_snapshots([image])


class ImageAnnotationListCreateView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        responses=ImageAnnotationsResponseSerializer,
        parameters=[OpenApiParameter("job_id", str, required=False)],
    )
    def get(self, request, image_id, job_id=None):
        image, task = _image_for(request.user, image_id)
        is_gt, gt_job_id, _job = _resolve_scope(request, image, task, job_id=job_id)

        annotations = _scoped_annotations_qs(
            image["_id"],
            is_ground_truth=is_gt,
            gt_job_id=gt_job_id,
        )

        return Response({
            "image": _image_summary(
                image,
                task,
                request.user.id,
                is_ground_truth=is_gt,
                gt_job_id=gt_job_id,
            ),
            "annotations": [
                _annotation_data(a)
                for a in annotations
            ],
        })

    @extend_schema(
        request=AnnotationWriteSerializer,
        responses={201: AnnotationReadSerializer},
        parameters=[OpenApiParameter("job_id", str, required=False)],
    )
    def post(self, request, image_id, job_id=None):
        image, task = _image_for(request.user, image_id)
        is_gt, gt_job_id, _job = _resolve_scope(request, image, task, job_id=job_id)

        if not _can_edit(image, task, request.user.id):
            return Response({
                "error": {
                    "code": "permission_denied",
                    "message": "You cannot annotate this image."
                }
            }, status=403)

        values, bbox = _validate_one(
            request.data,
            image,
            task,
        )

        doc = _new_doc(
            image,
            task,
            values,
            bbox,
            request.user.id,
            _scoped_annotations_qs(
                image["_id"],
                is_ground_truth=is_gt,
                gt_job_id=gt_job_id,
            ).count() + 1,
            now(),
            is_ground_truth=is_gt,
            gt_job_id=gt_job_id,
        )

        with transaction.atomic():
            repo.insert_annotations([doc])
            if is_gt and gt_job_id:
                repo.invalidate_ground_truth(gt_job_id)
                repo.update_job(gt_job_id)
            repo.touch(task["_id"])

        if not is_gt:
            write_annotation_snapshots([image])

        annotation = Annotation.objects.get(
            pk=doc["_id"]
        )

        return Response(
            _annotation_data(annotation),
            status=201
        )

    @extend_schema(
        request=ReplaceAnnotationsSerializer,
        responses=ImageAnnotationsResponseSerializer,
        parameters=[OpenApiParameter("job_id", str, required=False)],
    )
    def put(self, request, image_id, job_id=None):
        image, task = _image_for(request.user, image_id)
        is_gt, gt_job_id, _job = _resolve_scope(request, image, task, job_id=job_id)

        if not _can_edit(image, task, request.user.id):
            return Response({
                "error": {
                    "code": "permission_denied",
                    "message": "You cannot annotate this image."
                }
            }, status=403)

        raw = request.data.get("annotations")

        if not isinstance(raw, list):
            return Response({
                "error": {
                    "code": "validation_error",
                    "message": "annotations must be a list."
                }
            }, status=400)

        validated, errors = [], []

        for index, item in enumerate(raw):
            try:
                validated.append(
                    _validate_one(item, image, task)
                )

            except Exception as exc:
                if hasattr(exc, "detail"):
                    errors.append(
                        _validation_details(exc, index)
                    )
                else:
                    raise

        if errors:
            return Response({
                "error": {
                    "code": "validation_error",
                    "message": "Some annotations are invalid; no changes were saved.",
                    "details": errors,
                }
            }, status=400)

        timestamp = now()

        docs = [
            _new_doc(
                image,
                task,
                values,
                bbox,
                request.user.id,
                n,
                timestamp,
                is_ground_truth=is_gt,
                gt_job_id=gt_job_id,
            )
            for n, (values, bbox)
            in enumerate(validated, start=1)
        ]

        _persist(image, task, docs, is_ground_truth=is_gt, gt_job_id=gt_job_id)

        image, task = _image_for(
            request.user,
            image_id
        )

        annotations = _scoped_annotations_qs(
            image["_id"],
            is_ground_truth=is_gt,
            gt_job_id=gt_job_id,
        )

        return Response({
            "image": _image_summary(
                image,
                task,
                request.user.id,
                is_ground_truth=is_gt,
                gt_job_id=gt_job_id,
            ),
            "annotations": [
                _annotation_data(a)
                for a in annotations
            ],
        })


class AnnotationDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def _get(self, request, annotation_id):
        annotation = Annotation.objects.filter(
            pk=annotation_id
        ).first()

        if annotation is None:
            raise Http404

        image, task = _image_for(
            request.user,
            annotation.image_id
        )

        return annotation, image, task

    @extend_schema(responses=AnnotationReadSerializer)
    def get(self, request, annotation_id):
        annotation, *_ = self._get(
            request,
            annotation_id
        )

        return Response(
            _annotation_data(annotation)
        )

    @extend_schema(
        request=AnnotationWriteSerializer,
        responses=AnnotationReadSerializer
    )
    def patch(self, request, annotation_id):
        annotation, image, task = self._get(
            request,
            annotation_id
        )

        if not _can_edit(image, task, request.user.id):
            return Response(status=403)

        changes = {
            key: request.data[key]
            for key in (
                "kind",
                "shape_type",
                "shape",
                "points",
                "bbox",
                "text_value",
                "transcription",
                "attributes",
            )
            if key in request.data
        }

        current = _annotation_data(annotation)

        kind = changes.get(
            "kind",
            current["kind"]
        )

        payload = {
            "kind": kind,

            "shape_type": changes.get(
                "shape_type",
                changes.get(
                    "shape",
                    current["shape_type"]
                )
            ),

            **(
                {"bbox": changes["bbox"]}
                if "bbox" in changes and "points" not in changes
                else {
                    "points": changes.get(
                        "points",
                        current["points"]
                    )
                }
            ),

            "text_value": changes.get(
                "text_value",
                changes.get(
                    "transcription",
                    current["text_value"]
                    if kind == current["kind"]
                    else None
                )
            ),
        }

        if "attributes" in changes:
            payload["attributes"] = changes["attributes"]

        # PATCH merges attributes only while the kind stays the same.
        # Changing kind discards old-kind values and initializes new defaults.
        existing_attributes = (
            current["attributes"] if kind == current["kind"] else None
        )

        values, bbox = _validate_one(
            payload,
            image,
            task,
            existing_attributes=existing_attributes,
        )

        annotation.kind = values["kind"]
        annotation.shape_type = values["shape_type"]
        annotation.points = values["points"]

        annotation.x1, annotation.y1, annotation.x2, annotation.y2 = bbox

        annotation.transcription = values["text_value"]
        annotation.attributes = values["attributes"]
        annotation.updated_at = now()

        with transaction.atomic():
            annotation.save(
                update_fields=[
                    "kind",
                    "shape_type",
                    "points",
                    "x1",
                    "y1",
                    "x2",
                    "y2",
                    "transcription",
                    "attributes",
                    "updated_at",
                ]
            )
            if annotation.is_ground_truth and annotation.job_id:
                repo.invalidate_ground_truth(str(annotation.job_id))
                repo.update_job(str(annotation.job_id))
            repo.touch(task["_id"])

        if not annotation.is_ground_truth:
            write_annotation_snapshots([image])

        return Response(
            _annotation_data(annotation)
        )

    @extend_schema(responses={204: None})
    def delete(self, request, annotation_id):
        annotation, image, task = self._get(
            request,
            annotation_id
        )

        if not _can_edit(image, task, request.user.id):
            return Response(status=403)

        is_gt = annotation.is_ground_truth
        gt_job_id = str(annotation.job_id) if annotation.job_id else None

        with transaction.atomic():
            annotation.delete()
            if is_gt and gt_job_id:
                repo.invalidate_ground_truth(gt_job_id)
                repo.update_job(gt_job_id)
            repo.touch(task["_id"])

        if not is_gt:
            remaining = Annotation.objects.filter(
                image_id=image["_id"],
                is_ground_truth=False,
                job__isnull=True,
            ).exists()

            delete_quietly([
                annotation_snapshot_key(
                    task["_id"],
                    image["_id"]
                )
            ])

            if remaining:
                write_annotation_snapshots([image])

        return Response(status=204)