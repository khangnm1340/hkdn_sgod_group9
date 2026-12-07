from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from datasets.constants import Review, Role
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


def _media_for(user, media_id):
    found = repo.media_for(user.id, str(media_id))
    if found is None:
        raise Http404
    return found


def _can_edit(media, dataset, role, user_id):
    return role == Role.OWNER or (media.get("job_id") and repo.get_job(media["job_id"])
                                  and repo.get_job(media["job_id"])["assignee_id"] == user_id)


def _annotation_data(a):
    width, height = a.x2 - a.x1, a.y2 - a.y1
    return {
        "id": str(a.id),
        "media_id": str(a.media_id),
        "kind": a.kind,
        "label": a.label,
        "shape_type": a.shape_type,
        "points": a.points or [[a.x1, a.y1], [a.x2, a.y2]],
        "bbox": [a.x1, a.y1, width, height],
        "text_value": a.transcription,
        "transcription": a.transcription,
        "status": a.status,
        "created_by": a.created_by_id,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }


def _image_summary(media, dataset, user_id):
    """Return the editor image payload used by the task/job API contract."""
    from datasets.job_views import _image_json

    job = repo.get_job(media["job_id"]) if media.get("job_id") else None
    counts = repo.annotation_counts([media["_id"]])
    return _image_json(media, job, repo.role_of(dataset, user_id), user_id, counts)


def _validate_one(data, media, dataset):
    serializer = AnnotationWriteSerializer(data=data, context={"media": media})
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    known = {str(item.get("name", "")).casefold() for item in dataset.get("labels", [])}
    if known and values["label"].casefold() not in known:
        from rest_framework import serializers
        raise serializers.ValidationError({"label": f'Label "{values["label"]}" is not defined for this task.'})
    xs, ys = zip(*values["points"])
    return values, (min(xs), min(ys), max(xs), max(ys))


def _validation_details(error, index):
    detail = getattr(error, "detail", {})
    field, messages = next(iter(detail.items()), ("annotation", ["Invalid annotation."]))
    message = str(messages[0] if isinstance(messages, (list, tuple)) else messages)
    lowered = message.casefold()
    if "outside the image" in lowered or "outside image" in lowered:
        code = "bbox_out_of_bounds"
    elif "require transcription" in lowered:
        code = "missing_transcription"
    else:
        code = "invalid_annotation"
    return {"index": index, "field": field, "code": code, "message": message}


def _new_doc(media, dataset, values, bbox, user_id, index, timestamp):
    return repo.new_annotation_doc(
        dataset["_id"], media["_id"], index, values["kind"], *bbox,
        values["text_value"], user_id, "manual", t=timestamp, label=values["label"],
        shape_type=values["shape_type"], points=values["points"],
    )


def _persist(media, dataset, docs):
    ids = [media["_id"]]
    status = Review.PENDING if docs else Review.UNLABELED
    with transaction.atomic():
        repo.delete_annotations(ids)
        if docs:
            repo.insert_annotations(docs)
        repo.set_review_status(ids, status)
        repo.touch(dataset["_id"])
    refresh_job_status(media.get("job_id"))
    write_annotation_snapshots([media])


class ImageAnnotationListCreateView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(responses=ImageAnnotationsResponseSerializer)
    def get(self, request, image_id):
        media, dataset = _media_for(request.user, image_id)
        annotations = Annotation.objects.filter(media_id=media["_id"]).order_by("n", "created_at")
        return Response({
            "image": _image_summary(media, dataset, request.user.id),
            "annotations": [_annotation_data(a) for a in annotations],
        })

    @extend_schema(request=AnnotationWriteSerializer, responses={201: AnnotationReadSerializer})
    def post(self, request, image_id):
        media, dataset = _media_for(request.user, image_id)
        role = repo.role_of(dataset, request.user.id)
        if not _can_edit(media, dataset, role, request.user.id):
            return Response({"error": {"code": "permission_denied", "message": "You cannot annotate this image."}}, status=403)
        values, bbox = _validate_one(request.data, media, dataset)
        doc = _new_doc(media, dataset, values, bbox, request.user.id,
                       Annotation.objects.filter(media_id=media["_id"]).count() + 1, now())
        repo.insert_annotations([doc])
        repo.set_review_status([media["_id"]], Review.PENDING)
        repo.touch(dataset["_id"])
        write_annotation_snapshots([media])
        annotation = Annotation.objects.get(pk=doc["_id"])
        return Response(_annotation_data(annotation), status=201)

    @extend_schema(request=ReplaceAnnotationsSerializer, responses=ImageAnnotationsResponseSerializer)
    def put(self, request, image_id):
        media, dataset = _media_for(request.user, image_id)
        role = repo.role_of(dataset, request.user.id)
        if not _can_edit(media, dataset, role, request.user.id):
            return Response({"error": {"code": "permission_denied", "message": "You cannot annotate this image."}}, status=403)
        raw = request.data.get("annotations")
        if not isinstance(raw, list):
            return Response({"error": {"code": "validation_error", "message": "annotations must be a list."}}, status=400)
        validated, errors = [], []
        for index, item in enumerate(raw):
            try:
                validated.append(_validate_one(item, media, dataset))
            except Exception as exc:
                if hasattr(exc, "detail"):
                    errors.append(_validation_details(exc, index))
                else:
                    raise
        if errors:
            return Response({"error": {
                "code": "validation_error",
                "message": "Some annotations are invalid; no changes were saved.",
                "details": errors,
            }}, status=400)
        timestamp = now()
        docs = [_new_doc(media, dataset, values, bbox, request.user.id, n, timestamp)
                for n, (values, bbox) in enumerate(validated, start=1)]
        _persist(media, dataset, docs)
        media, dataset = _media_for(request.user, image_id)
        annotations = Annotation.objects.filter(media_id=media["_id"]).order_by("n", "created_at")
        return Response({
            "image": _image_summary(media, dataset, request.user.id),
            "annotations": [_annotation_data(a) for a in annotations],
        })


class AnnotationDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def _get(self, request, annotation_id):
        annotation = Annotation.objects.filter(pk=annotation_id).first()
        if annotation is None:
            raise Http404
        media, dataset = _media_for(request.user, annotation.media_id)
        role = repo.role_of(dataset, request.user.id)
        return annotation, media, dataset, role

    @extend_schema(responses=AnnotationReadSerializer)
    def get(self, request, annotation_id):
        annotation, *_ = self._get(request, annotation_id)
        return Response(_annotation_data(annotation))

    @extend_schema(request=AnnotationWriteSerializer, responses=AnnotationReadSerializer)
    def patch(self, request, annotation_id):
        annotation, media, dataset, role = self._get(request, annotation_id)
        if not _can_edit(media, dataset, role, request.user.id):
            return Response(status=403)
        current = _annotation_data(annotation)
        payload = {**current, **request.data}
        values, bbox = _validate_one(payload, media, dataset)
        annotation.kind = values["kind"]
        annotation.label = values["label"]
        annotation.shape_type = values["shape_type"]
        annotation.points = values["points"]
        annotation.x1, annotation.y1, annotation.x2, annotation.y2 = bbox
        annotation.transcription = values["text_value"]
        annotation.updated_by_id = request.user.id
        annotation.updated_at = now()
        annotation.save(update_fields=["kind", "label", "shape_type", "points", "x1", "y1", "x2", "y2",
                                       "transcription", "updated_by", "updated_at"])
        repo.touch(dataset["_id"])
        write_annotation_snapshots([media])
        return Response(_annotation_data(annotation))

    @extend_schema(responses={204: None})
    def delete(self, request, annotation_id):
        annotation, media, dataset, role = self._get(request, annotation_id)
        if not _can_edit(media, dataset, role, request.user.id):
            return Response(status=403)
        annotation.delete()
        remaining = Annotation.objects.filter(media_id=media["_id"]).exists()
        repo.set_review_status([media["_id"]], Review.PENDING if remaining else Review.UNLABELED)
        repo.touch(dataset["_id"])
        delete_quietly([annotation_snapshot_key(dataset["_id"], media["_id"])])
        if remaining:
            write_annotation_snapshots([media])
        return Response(status=204)
