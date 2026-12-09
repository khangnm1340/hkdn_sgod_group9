"""Task jobs and annotation endpoints (PostgreSQL + local file storage).

A job is a slice (1 to 100 images) of one dataset handed to one user.
Visibility follows task creation and job assignment. The task creator and job
assignee can access the task; unrelated accounts receive 404.

Permissions
-----------
* create/reassign jobs, upload/delete images: task creator
* change job status, edit annotations, import annotations into a job: task
  creator or the job's assignee
"""

import uuid
from config.negotiation import FileContentNegotiation
from rest_framework.renderers import JSONRenderer
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from imports.services import annotation_snapshot_key
from store.objects import ObjectNotFound, delete_quietly, get_store, key_of

from . import repo
from .constants import MAX_JOB_QUANTITY, JobStatus, Kind
from .job_services import NotEnoughImages, create_job, refresh_job_status
from .views import (
    AnnotationImportRequestSerializer,
    _error,
    export_response,
    import_response,
    user_brief,
    users_brief,
)

# ---------------------------------------------------------------- helpers


def _member_job(user, job_id) -> tuple[dict, dict]:
    found = repo.job_for(user.id, str(job_id))
    if found is None:
        raise Http404
    return found


def _member_media(user, image_id) -> tuple[dict, dict, dict | None]:
    """(media, dataset, job or None) for an authorized user, 404 otherwise."""
    found = repo.media_for(user.id, str(image_id))
    if found is None:
        raise Http404
    media, dataset = found
    job = repo.get_job(media["job_id"]) if media.get("job_id") else None
    return media, dataset, job


def _can_edit(job, dataset, user_id) -> bool:
    return repo.is_creator(dataset, user_id) or (job is not None and job["assignee_id"] == user_id)


def job_json(job, dataset, user_id, progress, users) -> dict:
    p = progress.get(job["_id"], {"image_count": 0})
    return {
        "id": job["_id"], "seq": job["seq"],
        "dataset": {"id": dataset["_id"], "name": dataset["name"]},
        "assignee": users[job["assignee_id"]],
        "worker": users[job["assignee_id"]],        # người được giao làm job (worker) = assignee
        "created_by": users.get(job["created_by"]),  # người tạo job
        "status": job["status"], "quantity": job["quantity"],
        "image_count": p["image_count"],
        "created_at": job["created_at"], "updated_at": job["updated_at"],
        "can_manage": repo.is_creator(dataset, user_id),
        "can_edit": _can_edit(job, dataset, user_id),
    }


def _jobs_json(pairs, user_id) -> list[dict]:
    progress = repo.job_progress([j["_id"] for j, _ in pairs])
    users = users_brief({j["assignee_id"] for j, _ in pairs} | {j["created_by"] for j, _ in pairs})
    return [job_json(j, d, user_id, progress, users) for j, d in pairs]


def _image_json(m, job, dataset, user_id, counts) -> dict:
    c = counts.get(m["_id"], {})
    return {
        "id": m["_id"],
        "original_filename": m["original_filename"],
        "width": m["width"],
        "height": m["height"],
        "size_bytes": m["size_bytes"],
        "ocr_count": c.get(Kind.OCR, 0),
        "face_count": c.get(Kind.FACE, 0),
        "job_id": m.get("job_id"),
        "can_edit": _can_edit(job, dataset, user_id),
        "can_delete": repo.is_creator(dataset, user_id),
    }


_QTY_MSG = f"Quantity phải là số nguyên từ 1 đến {MAX_JOB_QUANTITY}."


class JobCreateSerializer(serializers.Serializer):
    dataset = serializers.UUIDField(error_messages={
        "required": "Chọn task.", "invalid": "Task không hợp lệ.", "null": "Chọn task."})
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True),
        error_messages={"required": "Chọn người được giao (Select User).",
                        "does_not_exist": "Người dùng không tồn tại.",
                        "incorrect_type": "Người dùng không hợp lệ.", "null": "Chọn người được giao."})
    quantity = serializers.IntegerField(
        min_value=1, max_value=MAX_JOB_QUANTITY,
        error_messages={"required": _QTY_MSG, "invalid": _QTY_MSG, "min_value": _QTY_MSG,
                        "max_value": _QTY_MSG, "null": _QTY_MSG})


def _first_error(errors) -> str:
    value = next(iter(errors.values()))
    return str(value[0] if isinstance(value, list) else value)


# ---------------------------------------------------------------- views


class UserListView(APIView):
    """GET /users/?search= - active users for the "Select User" box (max 200)."""

    @extend_schema(operation_id="list_users", responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("search", str, required=False)])
    def get(self, request):
        from django.db.models import Q

        qs = get_user_model().objects.filter(is_active=True).order_by("email")
        term = (request.query_params.get("search") or "").strip()
        if term:
            qs = qs.filter(Q(email__icontains=term) | Q(first_name__icontains=term) | Q(last_name__icontains=term))
        return Response([user_brief(u) for u in qs[:200]])


class JobListCreateView(APIView):
    """GET /jobs/?dataset=<id>   POST /jobs/ {dataset, assignee, quantity}."""

    @extend_schema(operation_id="list_jobs", responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("dataset", str, required=False)])
    def get(self, request):
        ds = request.query_params.get("dataset")
        if ds:
            try:
                ds = str(uuid.UUID(ds))
            except ValueError:
                return _error(400, "validation_error", "dataset không hợp lệ.")
        return Response(_jobs_json(repo.jobs_for(request.user.id, ds or None), request.user.id))

    @extend_schema(
        request=JobCreateSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        ser = JobCreateSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        dataset = repo.dataset_for(request.user.id, str(data["dataset"]))
        if dataset is None:
            raise Http404
        if not repo.is_creator(dataset, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới tạo được job.")
        try:
            job = create_job(dataset, request.user.id, data["assignee"].id, data["quantity"])
        except NotEnoughImages as exc:
            msg = ("Task này không còn ảnh chưa giao job." if exc.free == 0 else
                   f"Chỉ còn {exc.free} ảnh chưa giao job; Quantity phải từ 1 đến {min(exc.free, MAX_JOB_QUANTITY)}.")
            return _error(400, "not_enough_images", msg)
        job, dataset = repo.job_for(request.user.id, job["_id"])
        return Response(_jobs_json([(job, dataset)], request.user.id)[0], status=201)


class JobDetailView(APIView):
    """GET /jobs/{id}/   PATCH /jobs/{id}/ {status} (creator or assignee), {assignee} (creator)."""

    @extend_schema(operation_id="retrieve_job", responses=OpenApiTypes.OBJECT)
    def get(self, request, job_id):
        return Response(_jobs_json([_member_job(request.user, job_id)], request.user.id)[0])

    @extend_schema(request=AnnotationImportRequestSerializer, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT})
    def patch(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        uid = request.user.id
        manage = repo.is_creator(dataset, uid)
        if not (manage or job["assignee_id"] == uid):
            return _error(403, "permission_denied", "Chỉ người tạo task hoặc người được giao mới đổi được job.")
        changes = {}
        if "status" in request.data:
            if request.data["status"] not in JobStatus.values:
                return _error(400, "validation_error", "Status không hợp lệ.")
            changes["status"] = request.data["status"]
        if "assignee" in request.data:
            if not manage:
                return _error(403, "permission_denied", "Chỉ người tạo task mới đổi được người được giao.")
            if "assignee" in request.data:
                raw = str(request.data["assignee"])
                user = get_user_model().objects.filter(pk=int(raw), is_active=True).first() if raw.isdigit() else None
                if user is None:
                    return _error(400, "validation_error", "Người dùng không tồn tại.")
                changes["assignee_id"] = user.id
        if not changes:
            return _error(400, "validation_error", "Không có trường nào để cập nhật.")
        repo.update_job(job["_id"], **changes)
        return Response(_jobs_json([_member_job(request.user, job_id)], uid)[0])


class JobImagesView(APIView):
    """GET /jobs/{id}/images/ - images of a job with per-kind annotation counts."""

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        media = repo.media_list(dataset["_id"], job_id=job["_id"])
        uid = request.user.id
        counts = repo.annotation_counts([m["_id"] for m in media])
        return Response({
            "job": _jobs_json([(job, dataset)], uid)[0],
            "results": [_image_json(m, job, dataset, uid, counts) for m in media],
        })


class JobExportView(APIView):
    """GET /jobs/{id}/export/?include_images= - like the dataset export, limited to the job's images."""

    @extend_schema(responses={(200, "application/zip"): OpenApiTypes.BINARY,
                              (200, "application/json"): OpenApiTypes.OBJECT,
                              413: OpenApiTypes.OBJECT},
                   parameters=[OpenApiParameter("include_images", bool, required=False)])
    def get(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        return export_response(request, dataset, job)


class JobAnnotationsImportView(APIView):
    """POST /jobs/{id}/annotations/import/ (file, mode) - only images of this job are matched."""

    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        uid = request.user.id
        if not (repo.is_creator(dataset, uid) or job["assignee_id"] == uid):
            return _error(403, "permission_denied", "Chỉ người tạo task hoặc người được giao mới import được vào job này.")
        return import_response(request, dataset, job)


class ImageFileView(APIView):
    """GET /images/{id}/file/ - the original image from the storage folder, for members only."""
    renderer_classes = [JSONRenderer]
    content_negotiation_class = FileContentNegotiation
    @extend_schema(responses={(200, "image/jpeg"): OpenApiTypes.BINARY,
                              (200, "image/png"): OpenApiTypes.BINARY})
    def get(self, request, image_id):
        media, *_ = _member_media(request.user, image_id)
        try:
            data = get_store().get(key_of(media["storage"]))
        except ObjectNotFound:
            raise Http404 from None
        resp = HttpResponse(data, content_type=media["mime_type"])
        resp["Cache-Control"] = "private, max-age=300"
        return resp


class ImageDetailView(APIView):
    """DELETE /images/{id}/ - owner only; removes its annotations, the document and the file."""

    @extend_schema(responses={204: None, 403: OpenApiTypes.OBJECT})
    def delete(self, request, image_id):
        media, dataset, _job = _member_media(request.user, image_id)
        if not repo.is_creator(dataset, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được ảnh.")
        with transaction.atomic():
            repo.delete_media(media["_id"])  # its annotations are deleted with it (CASCADE)
            repo.touch(dataset["_id"])
        delete_quietly([key_of(media["storage"]), annotation_snapshot_key(media["dataset_id"], media["_id"])])
        refresh_job_status(media.get("job_id"))
        return Response(status=204)
