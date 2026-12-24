"""Task jobs and annotation endpoints (PostgreSQL + local file storage).

A personal job belongs to the task creator. Organization managers can manage jobs;
assigned organization members can read their own jobs. Workflow and QC rules
govern changes to the annotations of organization jobs.
"""

import uuid
from config.negotiation import FileContentNegotiation
from rest_framework.renderers import JSONRenderer
from django.db import transaction
from django.db.models import Count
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
from .job_services import NotEnoughImages, auto_label_task, create_job, refresh_job_status, split_task_jobs
from .models import AILabelTag, Image, JobMode, JobStage, QCStatus
from .workflow import EDITABLE_STATES, WorkflowConflict, can_annotate
from .views import (
    _error,
    export_response,
    import_response,
    users_brief,
)

# ---------------------------------------------------------------- helpers


def _member_job(user, job_id) -> tuple[dict, dict]:
    found = repo.job_for(user.id, str(job_id))
    if found is None:
        raise Http404
    return found


def _member_image(user, image_id) -> tuple[dict, dict, dict | None]:
    """(image, task, job or None) for an authorized user, 404 otherwise."""
    found = repo.image_for(user.id, str(image_id))
    if found is None:
        raise Http404
    image, task = found
    job = repo.get_job(image["job_id"]) if image.get("job_id") else None
    return image, task, job


def _can_edit(job, task, user_id) -> bool:
    if not task.get("organization_id"):
        return repo.manages_task(task, user_id)
    return (job is not None and job["assignee_id"] == user_id and
            job["stage"] == JobStage.ANNOTATION and job["state"] in EDITABLE_STATES)


def job_json(job, task, user_id, progress, users) -> dict:
    p = progress.get(job["_id"], {"image_count": 0, "resume_ordinal": None})
    is_ai = job["mode"] == JobMode.AI_LABEL
    return {
        "id": job["_id"], "seq": job["seq"],
        "task_id": task["_id"],
        "task": {"id": task["_id"], "name": task["name"]},
        "created_by": users.get(job["created_by"]),  # người tạo job
        "status": job["status"], "quantity": job["quantity"],
        **({
            "organization_id": task["organization_id"],
            "assignee_id": job["assignee_id"], "assignee": users.get(job["assignee_id"]),
            "mode": job["mode"], "state": job["state"],
            **({"ai_progress": p["ai_progress"]} if is_ai else {
                "stage": job["stage"], "qc_progress": p["qc_progress"],
            }),
        } if task.get("organization_id") else {}),
        "image_count": p["image_count"],
        "last_image_id": job.get("last_image_id"),
        "resume_ordinal": p["resume_ordinal"],
        "created_at": job["created_at"], "updated_at": job["updated_at"],
        "can_manage": repo.manages_task(task, user_id),
        "can_edit": _can_edit(job, task, user_id) and (not is_ai or p["ai_progress"]["pending"] == 0),
    }


def _jobs_json(pairs, user_id) -> list[dict]:
    progress = repo.job_progress([j["_id"] for j, _ in pairs])
    manual_org_jobs = [j["_id"] for j, t in pairs if t.get("organization_id") and j["mode"] == JobMode.MANUAL]
    for job_id in manual_org_jobs:
        progress[job_id]["qc_progress"] = dict.fromkeys(QCStatus.values, 0)
    for row in Image.objects.filter(job_id__in=manual_org_jobs).values("job_id", "qc_status").annotate(count=Count("pk")):
        progress[str(row["job_id"])]["qc_progress"][row["qc_status"]] = row["count"]
    ai_jobs = [j["_id"] for j, _ in pairs if j["mode"] == JobMode.AI_LABEL]
    for job_id in ai_jobs:
        progress[job_id]["ai_progress"] = dict.fromkeys(("pending", *AILabelTag.values), 0)
    for row in Image.objects.filter(job_id__in=ai_jobs).values("job_id", "ai_tag").annotate(count=Count("pk")):
        progress[str(row["job_id"])]["ai_progress"][row["ai_tag"] or "pending"] = row["count"]
    user_ids = {uid for j, _ in pairs for uid in (j["created_by"], j.get("assignee_id"))}
    user_ids.discard(None)
    users = users_brief(user_ids)
    return [job_json(job, task, user_id, progress, users) for job, task in pairs]


def _image_json(image, job, task, user_id, counts) -> dict:
    c = counts.get(image["_id"], {})
    return {
        "id": image["_id"],
        "original_filename": image["original_filename"],
        "width": image["width"],
        "height": image["height"],
        "size_bytes": image["size_bytes"],
        "ocr_count": c.get(Kind.OCR, 0),
        "face_count": c.get(Kind.FACE, 0),
        "job_id": image.get("job_id"),
        **({"ai_tag": image["ai_tag"], "ai_reviewed_empty": image["ai_reviewed_empty"]}
           if job is not None and job["mode"] == JobMode.AI_LABEL else {"qc_status": image["qc_status"]}),
        "can_edit": can_annotate(image, job, task, user_id),
        "can_delete": repo.manages_task(task, user_id) and (not task.get("organization_id") or job is None),
    }


_QTY_MSG = f"Quantity phải là số nguyên từ 1 đến {MAX_JOB_QUANTITY}."


class JobCreateSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField(min_value=1, required=False)
    task_id = serializers.UUIDField(error_messages={
        "required": "Chọn task.", "invalid": "Task không hợp lệ.", "null": "Chọn task."})
    quantity = serializers.IntegerField(
        min_value=1, max_value=MAX_JOB_QUANTITY,
        error_messages={"required": _QTY_MSG, "invalid": _QTY_MSG, "min_value": _QTY_MSG,
                        "max_value": _QTY_MSG, "null": _QTY_MSG})


class JobUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=JobStatus.values, required=False)
    last_image_id = serializers.UUIDField(
        required=False,
        help_text="ID of the last opened image belonging to this job.",
    )


class JobSplitSerializer(serializers.Serializer):
    images_per_job = serializers.IntegerField(min_value=1, max_value=MAX_JOB_QUANTITY)
    mode = serializers.ChoiceField(choices=[JobMode.MANUAL], default=JobMode.MANUAL)


class TaskAutoLabelResponseSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    job_count = serializers.IntegerField()
    pending = serializers.IntegerField()
    status = serializers.ChoiceField(choices=["queued", "finished"])


def _first_error(errors) -> str:
    value = next(iter(errors.values()))
    return str(value[0] if isinstance(value, list) else value)


# ---------------------------------------------------------------- views


class JobListCreateView(APIView):
    """GET /jobs/?task_id=<id>   POST /jobs/ {task_id, quantity}."""

    @extend_schema(operation_id="list_jobs", responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("task_id", str, required=False)])
    def get(self, request):
        task_id = request.query_params.get("task_id")
        if task_id:
            try:
                task_id = str(uuid.UUID(task_id))
            except ValueError:
                return _error(400, "validation_error", "Task không hợp lệ.")
        return Response(_jobs_json(repo.jobs_for(request.user.id, task_id or None), request.user.id))

    @extend_schema(
        request=JobCreateSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        ser = JobCreateSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        task = repo.task_for(request.user.id, str(data["task_id"]))
        if task is None:
            raise Http404
        if not repo.manages_task(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới tạo được job.")
        assignee_id = data.get("assignee_id")
        if assignee_id is not None and not task.get("organization_id"):
            return _error(400, "validation_error", "Only organization jobs have an assignee.")
        try:
            job = create_job(task, request.user.id, data["quantity"], assignee_id)
        except NotEnoughImages as exc:
            msg = ("Task này không còn ảnh chưa giao job." if exc.free == 0 else
                   f"Chỉ còn {exc.free} ảnh chưa giao job; Quantity phải từ 1 đến {min(exc.free, MAX_JOB_QUANTITY)}.")
            return _error(400, "not_enough_images", msg)
        job, task = repo.job_for(request.user.id, job["_id"])
        return Response(_jobs_json([(job, task)], request.user.id)[0], status=201)


class JobSplitView(APIView):
    """Allocate every unassigned image to a job after uploading or importing the task."""

    @extend_schema(request=JobSplitSerializer, responses={201: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    def post(self, request, task_id):
        serializer = JobSplitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_id = request.user.id
        task = repo.task_for(user_id, task_id)
        if task is None:
            raise Http404
        data = serializer.validated_data
        jobs = split_task_jobs(task, user_id, data["images_per_job"])
        return Response({
            "mode": data["mode"],
            "jobs": _jobs_json([(job, task) for job in jobs], user_id),
        }, status=201)


class TaskAutoLabelView(APIView):
    """Run or retry AI predictions on the task's existing jobs."""

    @extend_schema(
        request=None,
        responses={200: TaskAutoLabelResponseSerializer, 202: TaskAutoLabelResponseSerializer,
                   409: OpenApiTypes.OBJECT},
    )
    def post(self, request, task_id):
        task = repo.task_for(request.user.id, task_id)
        if task is None:
            raise Http404
        result = auto_label_task(task, request.user.id)
        return Response(result, status=202 if result["pending"] else 200)


class JobDetailView(APIView):
    """Read job/resume position or update status and last_image_id (task creator only)."""

    @extend_schema(operation_id="retrieve_job", responses=OpenApiTypes.OBJECT)
    def get(self, request, job_id):
        return Response(_jobs_json([_member_job(request.user, job_id)], request.user.id)[0])

    @extend_schema(request=JobUpdateSerializer, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT})
    def patch(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        uid = request.user.id
        if not isinstance(request.data, dict):
            return _error(400, "validation_error", "Dữ liệu cập nhật phải là object.")
        if set(request.data) - {"status", "last_image_id"}:
            return _error(400, "validation_error", "Trường cập nhật không hợp lệ.")
        ser = JobUpdateSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        if not data:
            return _error(400, "validation_error", "Không có trường nào để cập nhật.")
        if task.get("organization_id") and "status" in data:
            raise WorkflowConflict("Use the job workflow endpoint to change an organization job's state.")

        with transaction.atomic():
            if "last_image_id" in data:
                if not repo.save_job_position(job["_id"], data["last_image_id"], uid):
                    return _error(400, "validation_error", "Ảnh không thuộc job này hoặc không tồn tại.")
            if "status" in data:
                repo.update_job(job["_id"], status=data["status"])

        return Response(_jobs_json([_member_job(request.user, job_id)], uid)[0])


class JobExportView(APIView):
    """GET /jobs/{id}/export/?include_images= - like the task export, limited to the job's images."""

    @extend_schema(responses={(200, "application/zip"): OpenApiTypes.BINARY,
                              (200, "application/json"): OpenApiTypes.OBJECT,
                              413: OpenApiTypes.OBJECT},
                   parameters=[OpenApiParameter("include_images", bool, required=False)])
    def get(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        if not repo.manages_task(task, request.user.id):
            return _error(403, "permission_denied", "Only managers can export this job.")
        return export_response(request, task, job)


class JobAnnotationsImportView(APIView):
    """POST /jobs/{id}/annotations/import/ (file, mode) - only images of this job are matched."""

    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        uid = request.user.id
        if not repo.manages_task(task, uid):
            return _error(403, "permission_denied", "Chỉ người tạo task mới import được vào job này.")
        return import_response(request, task, job)


class ImageFileView(APIView):
    """GET /images/{id}/file/ - the original image from the storage folder, for members only."""
    renderer_classes = [JSONRenderer]
    content_negotiation_class = FileContentNegotiation

    @extend_schema(responses={(200, "image/jpeg"): OpenApiTypes.BINARY,
                              (200, "image/png"): OpenApiTypes.BINARY})
    def get(self, request, image_id):
        image, *_ = _member_image(request.user, image_id)
        try:
            data = get_store().get(key_of(image["storage"]))
        except ObjectNotFound:
            raise Http404 from None
        resp = HttpResponse(data, content_type=image["mime_type"])
        resp["Cache-Control"] = "private, max-age=300"
        return resp


class ImageDetailView(APIView):
    """DELETE /images/{id}/ - owner only; removes its annotations, the document and the file."""

    @extend_schema(responses={204: None, 403: OpenApiTypes.OBJECT})
    def delete(self, request, image_id):
        image, task, job = _member_image(request.user, image_id)
        if not repo.manages_task(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được ảnh.")
        with transaction.atomic():
            if task.get("organization_id"):
                from organizations.models import Organization

                Organization.objects.select_for_update().get(pk=task["organization_id"])
                image, task, job = _member_image(request.user, image_id)
                if job is not None:
                    raise WorkflowConflict("Images assigned to an organization job cannot be deleted individually.")
                if not repo.manages_task(task, request.user.id):
                    return _error(403, "permission_denied", "You can no longer manage this task.")
            repo.delete_image(image["_id"])  # its annotations are deleted with it (CASCADE)
            repo.touch(task["_id"])
        delete_quietly([key_of(image["storage"]), annotation_snapshot_key(image["task_id"], image["_id"])])
        refresh_job_status(image.get("job_id"))
        return Response(status=204)
