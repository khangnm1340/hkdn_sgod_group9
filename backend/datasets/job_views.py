"""Task jobs, Ground Truth jobs, and image endpoints (PostgreSQL + local file storage).

An annotation job is a slice (1 to 100 images) of one task.
A ground_truth job (at most one per task) links a selected validation subset of
existing task images without copying files or modifying Image.job.
Only the task creator can access its jobs and images through these endpoints;
unrelated accounts receive 404.
"""

import uuid

from django.db import transaction
from django.http import Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from config.negotiation import FileContentNegotiation
from imports.services import annotation_snapshot_key
from store.objects import ObjectNotFound, delete_quietly, get_store, key_of
from tasks.shapes import file_url

from . import repo
from .constants import MAX_JOB_QUANTITY, FrameSelectionMethod, JobStatus, JobType, Kind
from .job_services import (
    GroundTruthJobAlreadyExists,
    GroundTruthValidationError,
    InvalidGroundTruthSelection,
    NotEnoughImages,
    NotGroundTruthJob,
    add_ground_truth_images,
    create_ground_truth_job,
    create_job,
    delete_ground_truth_job,
    refresh_job_status,
    remove_ground_truth_image,
    replace_ground_truth_images,
    unvalidate_ground_truth_job,
    validate_ground_truth_job,
)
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


def _member_task(user, task_id) -> dict:
    task = repo.task_for(user.id, str(task_id))
    if task is None:
        raise Http404
    return task


def _member_image(user, image_id) -> tuple[dict, dict, dict | None]:
    """(image, task, job or None) for an authorized user, 404 otherwise."""
    found = repo.image_for(user.id, str(image_id))
    if found is None:
        raise Http404
    image, task = found
    job = repo.get_job(image["job_id"]) if image.get("job_id") else None
    return image, task, job


def _can_edit(job, task, user_id) -> bool:
    return repo.is_creator(task, user_id)


def _is_ready_for_qc(job: dict) -> bool:
    return bool(
        job.get("job_type") == JobType.GROUND_TRUTH
        and job.get("status") == JobStatus.COMPLETED
        and job.get("is_validated", False)
    )


def job_json(job, task, user_id, progress, users, *, include_validation_summary: bool = False) -> dict:
    p = progress.get(job["_id"], {"image_count": 0, "resume_ordinal": None})
    data = {
        "id": job["_id"],
        "seq": job["seq"],
        "job_type": job.get("job_type", JobType.ANNOTATION),
        "frame_selection_method": job.get("frame_selection_method"),
        "seed": job.get("seed"),
        "task_id": task["_id"],
        "task": {"id": task["_id"], "name": task["name"]},
        "created_by": users.get(job["created_by"]),  # người tạo job
        "status": job["status"],
        "quantity": job["quantity"],
        "image_count": p["image_count"],
        "is_validated": job.get("is_validated", False),
        "ready_for_qc": _is_ready_for_qc(job),
        "validated_at": job.get("validated_at"),
        "validated_by": users.get(job.get("validated_by")),
        "last_image_id": job.get("last_image_id"),
        "resume_ordinal": p["resume_ordinal"],
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
        "can_manage": repo.is_creator(task, user_id),
        "can_edit": _can_edit(job, task, user_id),
    }
    if include_validation_summary and job.get("job_type") == JobType.GROUND_TRUTH:
        data["validation_summary"] = repo.ground_truth_validation_summary(job["_id"])
    return data


def _jobs_json(pairs, user_id, *, include_validation_summary: bool = False) -> list[dict]:
    progress = repo.job_progress([j["_id"] for j, _ in pairs])
    user_ids = set()
    for j, _ in pairs:
        if j.get("created_by") is not None:
            user_ids.add(j["created_by"])
        if j.get("validated_by") is not None:
            user_ids.add(j["validated_by"])
    users = users_brief(user_ids)
    return [
        job_json(job, task, user_id, progress, users, include_validation_summary=include_validation_summary)
        for job, task in pairs
    ]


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
        "can_edit": _can_edit(job, task, user_id),
        "can_delete": repo.is_creator(task, user_id),
    }


def _gt_images_payload(job: dict, task: dict, request) -> dict:
    images = repo.image_list(task["_id"], job_id=job["_id"])
    counts = repo.annotation_counts(
        [m["_id"] for m in images],
        is_ground_truth=True,
        job_id=job["_id"],
    )
    items = []
    for ordinal, m in enumerate(images):
        c = counts.get(m["_id"], {})
        items.append({
            "id": m["_id"],
            "original_filename": m["original_filename"],
            "filename": m["original_filename"],
            "ordinal": ordinal,
            "width": m["width"],
            "height": m["height"],
            "size_bytes": m["size_bytes"],
            "file_url": file_url(m["_id"], request),
            "original_job_id": m.get("job_id"),
            "ocr_count": c.get(Kind.OCR, 0),
            "face_count": c.get(Kind.FACE, 0),
        })
    return {
        "job_id": job["_id"],
        "task_id": task["_id"],
        "total_images": len(items),
        "images": items,
    }


_QTY_MSG = f"Quantity phải là số nguyên từ 1 đến {MAX_JOB_QUANTITY}."


class JobCreateSerializer(serializers.Serializer):
    task_id = serializers.UUIDField(error_messages={
        "required": "Chọn task.", "invalid": "Task không hợp lệ.", "null": "Chọn task."})
    job_type = serializers.ChoiceField(
        choices=JobType.values,
        required=False,
        default=JobType.ANNOTATION,
    )
    quantity = serializers.IntegerField(
        min_value=1, max_value=MAX_JOB_QUANTITY,
        error_messages={"required": _QTY_MSG, "invalid": _QTY_MSG, "min_value": _QTY_MSG,
                        "max_value": _QTY_MSG, "null": _QTY_MSG})


class GroundTruthCreatePayloadSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    frame_count = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    percentage = serializers.FloatField(min_value=0.0001, max_value=100.0, required=False, allow_null=True)
    image_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=False,
    )
    frame_selection_method = serializers.ChoiceField(
        choices=FrameSelectionMethod.values,
        required=False,
        allow_null=True,
    )
    seed = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)


class GroundTruthJobCreateSerializer(GroundTruthCreatePayloadSerializer):
    task_id = serializers.UUIDField(error_messages={
        "required": "Chọn task.", "invalid": "Task không hợp lệ.", "null": "Chọn task."})
    job_type = serializers.ChoiceField(
        choices=JobType.values,
        required=False,
        default=JobType.GROUND_TRUTH,
    )


class GroundTruthImagesAddSerializer(serializers.Serializer):
    image_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=False,
    )
    random_count = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    seed = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)


class JobUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=JobStatus.values, required=False)
    last_image_id = serializers.UUIDField(
        required=False,
        help_text="ID of the last opened image belonging to this job.",
    )


def _first_error(errors) -> str:
    value = next(iter(errors.values()))
    if isinstance(value, dict):
        return _first_error(value)
    return str(value[0] if isinstance(value, list) else value)


def _create_gt_job_response(request, task: dict, payload_data: dict) -> Response:
    if not repo.is_creator(task, request.user.id):
        return _error(403, "permission_denied", "Chỉ người tạo task mới tạo được Ground Truth Job.")
    quantity = payload_data.get("quantity")
    if quantity is None:
        quantity = payload_data.get("frame_count")
    try:
        job = create_ground_truth_job(
            task,
            request.user.id,
            quantity=quantity,
            percentage=payload_data.get("percentage"),
            image_ids=payload_data.get("image_ids"),
            frame_selection_method=payload_data.get("frame_selection_method"),
            seed=payload_data.get("seed"),
        )
    except GroundTruthJobAlreadyExists:
        return _error(
            409,
            "ground_truth_exists",
            "Task này đã có Ground Truth Job. Mỗi Task chỉ được có tối đa một Ground Truth Job.",
        )
    except NotEnoughImages as exc:
        msg = (
            "Task này chưa có ảnh nào để tạo Ground Truth Job."
            if exc.free == 0
            else f"Task chỉ có {exc.free} ảnh; số lượng ảnh Ground Truth phải từ 1 đến {exc.free}."
        )
        return _error(400, "not_enough_images", msg)
    except InvalidGroundTruthSelection as exc:
        return _error(400, exc.code, exc.message)

    job, task = repo.job_for(request.user.id, job["_id"])
    return Response(
        _jobs_json([(job, task)], request.user.id, include_validation_summary=True)[0],
        status=201,
    )


# ---------------------------------------------------------------- views


class JobListCreateView(APIView):
    """GET /jobs/?task_id=<id>&job_type=annotation|ground_truth   POST /jobs/."""

    @extend_schema(
        operation_id="list_jobs",
        responses=OpenApiTypes.OBJECT,
        parameters=[
            OpenApiParameter("task_id", str, required=False),
            OpenApiParameter("job_type", str, required=False, enum=list(JobType.values)),
        ],
    )
    def get(self, request):
        task_id = request.query_params.get("task_id")
        if task_id:
            try:
                task_id = str(uuid.UUID(task_id))
            except ValueError:
                return _error(400, "validation_error", "Task không hợp lệ.")
        job_type = request.query_params.get("job_type")
        if job_type:
            if job_type not in JobType.values:
                return _error(400, "validation_error", 'job_type phải là "annotation" hoặc "ground_truth".')
        else:
            job_type = None
        return Response(
            _jobs_json(repo.jobs_for(request.user.id, task_id or None, job_type=job_type), request.user.id)
        )

    @extend_schema(
        request=JobCreateSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        job_type = request.data.get("job_type", JobType.ANNOTATION) if isinstance(request.data, dict) else JobType.ANNOTATION
        if job_type not in JobType.values:
            return _error(400, "validation_error", 'job_type phải là "annotation" hoặc "ground_truth".')

        if job_type == JobType.GROUND_TRUTH:
            ser = GroundTruthJobCreateSerializer(data=request.data)
            if not ser.is_valid():
                return _error(400, "validation_error", _first_error(ser.errors))
            data = ser.validated_data
            task = repo.task_for(request.user.id, str(data["task_id"]))
            if task is None:
                raise Http404
            return _create_gt_job_response(request, task, data)

        ser = JobCreateSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        task = repo.task_for(request.user.id, str(data["task_id"]))
        if task is None:
            raise Http404
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới tạo được job.")
        try:
            job = create_job(task, request.user.id, data["quantity"])
        except NotEnoughImages as exc:
            msg = ("Task này không còn ảnh chưa giao job." if exc.free == 0 else
                   f"Chỉ còn {exc.free} ảnh chưa giao job; Quantity phải từ 1 đến {min(exc.free, MAX_JOB_QUANTITY)}.")
            return _error(400, "not_enough_images", msg)
        job, task = repo.job_for(request.user.id, job["_id"])
        return Response(_jobs_json([(job, task)], request.user.id)[0], status=201)


class JobDetailView(APIView):
    """Read job/resume position, update status/last_image_id, or delete a GT job."""

    @extend_schema(operation_id="retrieve_job", responses=OpenApiTypes.OBJECT)
    def get(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        return Response(
            _jobs_json([(job, task)], request.user.id, include_validation_summary=True)[0]
        )

    @extend_schema(
        request=JobUpdateSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def patch(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        uid = request.user.id
        if not repo.is_creator(task, uid):
            return _error(403, "permission_denied", "Chỉ người tạo task mới đổi được job.")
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

        with transaction.atomic():
            if "last_image_id" in data and not repo.save_job_position(job["_id"], data["last_image_id"], uid):
                return _error(400, "validation_error", "Ảnh không thuộc job này hoặc không tồn tại.")
            if "status" in data:
                updates = {"status": data["status"]}
                if job.get("job_type") == JobType.GROUND_TRUTH and data["status"] == JobStatus.IN_PROGRESS:
                    updates.update(is_validated=False, validated_at=None, validated_by=None)
                repo.update_job(job["_id"], **updates)

        return Response(
            _jobs_json([_member_job(request.user, job_id)], uid, include_validation_summary=True)[0]
        )

    @extend_schema(responses={204: None, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT})
    def delete(self, request, job_id):
        """DELETE /jobs/{id}/ - deletes a Ground Truth job without affecting original images or regular annotations."""
        job, task = _member_job(request.user, job_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được Ground Truth Job.")
        try:
            delete_ground_truth_job(job, task)
        except NotGroundTruthJob:
            return _error(400, "cannot_delete_annotation_job", "Chỉ hỗ trợ xóa Ground Truth Job.")
        return Response(status=204)


class TaskGroundTruthView(APIView):
    """GET / POST / DELETE /tasks/{task_id}/ground-truth/."""

    @extend_schema(operation_id="retrieve_task_ground_truth", responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, task_id):
        task = _member_task(request.user, task_id)
        gt_job = repo.get_ground_truth_job(task["_id"])
        if gt_job is None:
            return _error(404, "ground_truth_not_found", "Task này chưa có Ground Truth Job.")
        return Response(
            _jobs_json([(gt_job, task)], request.user.id, include_validation_summary=True)[0]
        )

    @extend_schema(
        operation_id="create_task_ground_truth",
        request=GroundTruthCreatePayloadSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    def post(self, request, task_id):
        task = _member_task(request.user, task_id)
        ser = GroundTruthCreatePayloadSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        return _create_gt_job_response(request, task, ser.validated_data)

    @extend_schema(operation_id="delete_task_ground_truth", responses={204: None, 404: OpenApiTypes.OBJECT})
    def delete(self, request, task_id):
        task = _member_task(request.user, task_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được Ground Truth Job.")
        gt_job = repo.get_ground_truth_job(task["_id"])
        if gt_job is None:
            return _error(404, "ground_truth_not_found", "Task này chưa có Ground Truth Job.")
        delete_ground_truth_job(gt_job, task)
        return Response(status=204)


class GroundTruthImagesView(APIView):
    """GET / POST / PUT /jobs/{job_id}/ground-truth/images/ - manage GT job's image list."""

    @extend_schema(operation_id="list_ground_truth_images", responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def get(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        if job.get("job_type") != JobType.GROUND_TRUTH:
            return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
        return Response(_gt_images_payload(job, task, request))

    @extend_schema(
        operation_id="add_ground_truth_images",
        request=GroundTruthImagesAddSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới cập nhật được ảnh Ground Truth.")
        ser = GroundTruthImagesAddSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        try:
            updated_job, added_count = add_ground_truth_images(
                job,
                task,
                image_ids=data.get("image_ids"),
                random_count=data.get("random_count"),
                seed=data.get("seed"),
            )
        except NotGroundTruthJob:
            return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
        except NotEnoughImages as exc:
            msg = (
                "Không còn ảnh nào chưa có trong Ground Truth Job."
                if exc.free == 0
                else f"Chỉ còn {exc.free} ảnh chưa có trong Ground Truth Job."
            )
            return _error(400, "not_enough_images", msg)
        except InvalidGroundTruthSelection as exc:
            return _error(400, exc.code, exc.message)

        payload = _gt_images_payload(updated_job, task, request)
        payload["added_count"] = added_count
        return Response(payload)

    @extend_schema(
        operation_id="replace_ground_truth_images",
        request=GroundTruthCreatePayloadSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def put(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới cập nhật được ảnh Ground Truth.")
        ser = GroundTruthCreatePayloadSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        quantity = data.get("quantity")
        if quantity is None:
            quantity = data.get("frame_count")
        try:
            updated_job = replace_ground_truth_images(
                job,
                task,
                image_ids=data.get("image_ids"),
                quantity=quantity,
                percentage=data.get("percentage"),
                frame_selection_method=data.get("frame_selection_method"),
                seed=data.get("seed"),
            )
        except NotGroundTruthJob:
            return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
        except NotEnoughImages as exc:
            msg = (
                "Task này chưa có ảnh nào."
                if exc.free == 0
                else f"Task chỉ có {exc.free} ảnh; số lượng ảnh Ground Truth phải từ 1 đến {exc.free}."
            )
            return _error(400, "not_enough_images", msg)
        except InvalidGroundTruthSelection as exc:
            return _error(400, exc.code, exc.message)

        return Response(_gt_images_payload(updated_job, task, request))


class GroundTruthImageDetailView(APIView):
    """DELETE /jobs/{job_id}/ground-truth/images/{image_id}/ - remove an image from GT job."""

    @extend_schema(operation_id="remove_ground_truth_image", responses={204: None, 400: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def delete(self, request, job_id, image_id):
        job, task = _member_job(request.user, job_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được ảnh khỏi Ground Truth Job.")
        try:
            removed = remove_ground_truth_image(job, task, str(image_id))
        except NotGroundTruthJob:
            return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
        if not removed:
            return _error(404, "image_not_found", "Ảnh không thuộc Ground Truth Job này.")
        return Response(status=204)


def _validation_status_response(job: dict, task: dict, user_id: int) -> Response:
    if job.get("job_type") != JobType.GROUND_TRUTH:
        return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
    return Response(
        _jobs_json([(job, task)], user_id, include_validation_summary=True)[0]
    )


def _validate_gt_response(job: dict, task: dict, user_id: int) -> Response:
    if not repo.is_creator(task, user_id):
        return _error(403, "permission_denied", "Chỉ người tạo task mới xác nhận được Ground Truth.")
    try:
        updated_job, _summary = validate_ground_truth_job(job, user_id)
    except NotGroundTruthJob:
        return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
    except GroundTruthValidationError as exc:
        return _error(400, exc.code, exc.message)
    return Response(
        _jobs_json([(updated_job, task)], user_id, include_validation_summary=True)[0]
    )


def _unvalidate_gt_response(job: dict, task: dict, user_id: int) -> Response:
    if not repo.is_creator(task, user_id):
        return _error(403, "permission_denied", "Chỉ người tạo task mới hủy xác nhận Ground Truth.")
    try:
        updated_job = unvalidate_ground_truth_job(job)
    except NotGroundTruthJob:
        return _error(400, "not_ground_truth_job", "Job này không phải Ground Truth Job.")
    return Response(
        _jobs_json([(updated_job, task)], user_id, include_validation_summary=True)[0]
    )


class GroundTruthValidationView(APIView):
    """GET / POST / DELETE /jobs/{job_id}/validate/ - confirm GT is complete & ready for Automated QC."""

    @extend_schema(operation_id="get_ground_truth_validation", responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def get(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        return _validation_status_response(job, task, request.user.id)

    @extend_schema(operation_id="validate_ground_truth", request=None, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        return _validate_gt_response(job, task, request.user.id)

    @extend_schema(operation_id="unvalidate_ground_truth", responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def delete(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        return _unvalidate_gt_response(job, task, request.user.id)


class TaskGroundTruthValidationView(APIView):
    """GET / POST / DELETE /tasks/{task_id}/ground-truth/validate/."""

    @extend_schema(operation_id="get_task_ground_truth_validation", responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, task_id):
        task = _member_task(request.user, task_id)
        gt_job = repo.get_ground_truth_job(task["_id"])
        if gt_job is None:
            return _error(404, "ground_truth_not_found", "Task này chưa có Ground Truth Job.")
        return _validation_status_response(gt_job, task, request.user.id)

    @extend_schema(operation_id="validate_task_ground_truth", request=None, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def post(self, request, task_id):
        task = _member_task(request.user, task_id)
        gt_job = repo.get_ground_truth_job(task["_id"])
        if gt_job is None:
            return _error(404, "ground_truth_not_found", "Task này chưa có Ground Truth Job.")
        return _validate_gt_response(gt_job, task, request.user.id)

    @extend_schema(operation_id="unvalidate_task_ground_truth", responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def delete(self, request, task_id):
        task = _member_task(request.user, task_id)
        gt_job = repo.get_ground_truth_job(task["_id"])
        if gt_job is None:
            return _error(404, "ground_truth_not_found", "Task này chưa có Ground Truth Job.")
        return _unvalidate_gt_response(gt_job, task, request.user.id)


class JobExportView(APIView):
    """GET /jobs/{id}/export/?include_images= - like the task export, limited to the job's images."""

    @extend_schema(responses={(200, "application/zip"): OpenApiTypes.BINARY,
                              (200, "application/json"): OpenApiTypes.OBJECT,
                              413: OpenApiTypes.OBJECT},
                   parameters=[OpenApiParameter("include_images", bool, required=False)])
    def get(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        return export_response(request, task, job)


class JobAnnotationsImportView(APIView):
    """POST /jobs/{id}/annotations/import/ (file, mode) - only images of this job are matched."""

    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request, job_id):
        job, task = _member_job(request.user, job_id)
        uid = request.user.id
        if not repo.is_creator(task, uid):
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
        image, task, _job = _member_image(request.user, image_id)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được ảnh.")
        with transaction.atomic():
            repo.delete_image(image["_id"])  # its annotations and GT memberships are deleted with it (CASCADE)
            repo.touch(task["_id"])
        delete_quietly([key_of(image["storage"]), annotation_snapshot_key(image["task_id"], image["_id"])])
        refresh_job_status(image.get("job_id"))
        return Response(status=204)
