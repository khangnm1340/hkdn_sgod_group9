"""Jobs Management, Job views, the image editor and review (PostgreSQL + local file storage).

A job is a slice (1 to 100 images) of one dataset handed to one user.
Visibility follows dataset membership: every member sees every job of the
dataset; non-members get 404 so existence is not leaked.

Permissions
-----------
* create a job, change stage/assignee, delete an image: dataset owner
* change a job's status, edit annotations, import annotations into a job:
  dataset owner or the job's assignee
* approve / reject an image: dataset owner, a dataset reviewer, or the
  assignee of a job whose stage is "reviewer"
"""

import uuid

from django.db import transaction
from django.http import Http404, HttpResponse
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from imports.services import (
    annotation_json, annotation_snapshot_key, validate_image_annotations, write_annotation_snapshots,
)
from store.db import now
from store.objects import ObjectNotFound, delete_quietly, get_store, key_of

from . import repo
from .constants import MAX_JOB_QUANTITY, JobStatus, Kind, Review, Role, Stage
from .job_services import NotEnoughImages, create_job, refresh_job_status
from .views import _error, export_response, import_response, user_brief, users_brief

# ---------------------------------------------------------------- helpers


def _member_job(user, job_id) -> tuple[dict, dict]:
    found = repo.job_for(user.id, str(job_id))
    if found is None:
        raise Http404
    return found


def _member_media(user, media_id) -> tuple[dict, dict, dict | None, str | None]:
    """(media, dataset, job or None, role) for a member, 404 otherwise."""
    found = repo.media_for(user.id, str(media_id))
    if found is None:
        raise Http404
    media, dataset = found
    job = repo.get_job(media["job_id"]) if media.get("job_id") else None
    return media, dataset, job, repo.role_of(dataset, user.id)


def _can_edit(job, role, user_id) -> bool:
    return role == Role.OWNER or (job is not None and job["assignee_id"] == user_id)


def _can_review(job, role, user_id) -> bool:
    if role in (Role.OWNER, Role.REVIEWER):
        return True
    return job is not None and job["assignee_id"] == user_id and job["stage"] == Stage.REVIEWER


def job_json(job, dataset, user_id, progress, users) -> dict:
    role = repo.role_of(dataset, user_id)
    p = progress.get(job["_id"], {"image_count": 0, "approved_count": 0})
    return {
        "id": job["_id"], "seq": job["seq"],
        "dataset": {"id": dataset["_id"], "name": dataset["name"]},
        "assignee": users[job["assignee_id"]],
        "worker": users[job["assignee_id"]],        # người được giao làm job (worker) = assignee
        "created_by": users.get(job["created_by"]),  # người tạo job
        "stage": job["stage"], "status": job["status"], "quantity": job["quantity"],
        "image_count": p["image_count"], "approved_count": p["approved_count"],
        "created_at": job["created_at"], "updated_at": job["updated_at"],
        "current_user_role": role,
        "can_manage": role == Role.OWNER,
        "can_edit": _can_edit(job, role, user_id),
    }


def _jobs_json(pairs, user_id) -> list[dict]:
    progress = repo.job_progress([j["_id"] for j, _ in pairs])
    users = users_brief({j["assignee_id"] for j, _ in pairs} | {j["created_by"] for j, _ in pairs})
    return [job_json(j, d, user_id, progress, users) for j, d in pairs]


def _image_json(m, job, role, user_id, counts) -> dict:
    c = counts.get(m["_id"], {})
    return {
        "id": m["_id"],
        "original_filename": m["original_filename"],
        "width": m["width"],
        "height": m["height"],
        "size_bytes": m["size_bytes"],
        "review_status": m["review_status"],
        "ocr_count": c.get(Kind.OCR, 0),
        "face_count": c.get(Kind.FACE, 0),
        "job_id": m.get("job_id"),
        "can_edit": _can_edit(job, role, user_id),
        "can_review": _can_review(job, role, user_id),
        "can_delete": role == Role.OWNER,
    }


_QTY_MSG = f"Quantity phải là số nguyên từ 1 đến {MAX_JOB_QUANTITY}."


class JobCreateSerializer(serializers.Serializer):
    dataset = serializers.UUIDField(error_messages={
        "required": "Chọn project.", "invalid": "Project không hợp lệ.", "null": "Chọn project."})
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        error_messages={"required": "Chọn người được giao (Select User).",
                        "does_not_exist": "Người dùng không tồn tại.",
                        "incorrect_type": "Người dùng không hợp lệ.", "null": "Chọn người được giao."})
    stage = serializers.ChoiceField(Stage.values, default=Stage.WORKER,
                                    error_messages={"invalid_choice": "Stage không hợp lệ."})
    status = serializers.ChoiceField(JobStatus.values, default=JobStatus.IN_PROGRESS,
                                     error_messages={"invalid_choice": "Status không hợp lệ."})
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

    def get(self, request):
        from django.db.models import Q

        qs = User.objects.filter(is_active=True).order_by("email")
        term = (request.query_params.get("search") or "").strip()
        if term:
            qs = qs.filter(Q(email__icontains=term) | Q(first_name__icontains=term) | Q(last_name__icontains=term))
        return Response([user_brief(u) for u in qs[:200]])


class JobListCreateView(APIView):
    """GET /jobs/?dataset=<id>   POST /jobs/ {dataset, assignee, stage, status, quantity}."""

    def get(self, request):
        ds = request.query_params.get("dataset")
        if ds:
            try:
                ds = str(uuid.UUID(ds))
            except ValueError:
                return _error(400, "validation_error", "dataset không hợp lệ.")
        return Response(_jobs_json(repo.jobs_for(request.user.id, ds or None), request.user.id))

    def post(self, request):
        ser = JobCreateSerializer(data=request.data)
        if not ser.is_valid():
            return _error(400, "validation_error", _first_error(ser.errors))
        data = ser.validated_data
        dataset = repo.dataset_for(request.user.id, str(data["dataset"]))
        if dataset is None:
            raise Http404
        if repo.role_of(dataset, request.user.id) != Role.OWNER:
            return _error(403, "permission_denied", "Chỉ owner của project mới tạo được job.")
        try:
            job = create_job(dataset, request.user.id, data["assignee"].id, data["stage"], data["status"], data["quantity"])
        except NotEnoughImages as exc:
            msg = ("Project này không còn ảnh chưa giao job." if exc.free == 0 else
                   f"Chỉ còn {exc.free} ảnh chưa giao job; Quantity phải từ 1 đến {min(exc.free, MAX_JOB_QUANTITY)}.")
            return _error(400, "not_enough_images", msg)
        job, dataset = repo.job_for(request.user.id, job["_id"])
        return Response(_jobs_json([(job, dataset)], request.user.id)[0], status=201)


class JobDetailView(APIView):
    """GET /jobs/{id}/   PATCH /jobs/{id}/ {status} (owner or assignee), {stage, assignee} (owner)."""

    def get(self, request, job_id):
        return Response(_jobs_json([_member_job(request.user, job_id)], request.user.id)[0])

    def patch(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        uid = request.user.id
        manage = repo.role_of(dataset, uid) == Role.OWNER
        if not (manage or job["assignee_id"] == uid):
            return _error(403, "permission_denied", "Chỉ owner hoặc người được giao mới đổi được job.")
        changes = {}
        if "status" in request.data:
            if request.data["status"] not in JobStatus.values:
                return _error(400, "validation_error", "Status không hợp lệ.")
            changes["status"] = request.data["status"]
        if "stage" in request.data or "assignee" in request.data:
            if not manage:
                return _error(403, "permission_denied", "Chỉ owner mới đổi được stage hoặc người được giao.")
            if "stage" in request.data:
                if request.data["stage"] not in Stage.values:
                    return _error(400, "validation_error", "Stage không hợp lệ.")
                changes["stage"] = request.data["stage"]
            if "assignee" in request.data:
                raw = str(request.data["assignee"])
                user = User.objects.filter(pk=int(raw), is_active=True).first() if raw.isdigit() else None
                if user is None:
                    return _error(400, "validation_error", "Người dùng không tồn tại.")
                changes["assignee_id"] = user.id
                repo.add_member(dataset["_id"], user.id, Role.ANNOTATOR, uid)
        if not changes:
            return _error(400, "validation_error", "Không có trường nào để cập nhật.")
        repo.update_job(job["_id"], **changes)
        return Response(_jobs_json([_member_job(request.user, job_id)], uid)[0])


class JobImagesView(APIView):
    """GET /jobs/{id}/images/?status= - images of a job with per-kind annotation counts."""

    def get(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        media = repo.media_list(dataset["_id"], job_id=job["_id"])
        status = request.query_params.get("status")
        if status:
            if status not in Review.values:
                return _error(400, "validation_error", "status không hợp lệ.")
            media = [m for m in media if m["review_status"] == status]
        uid = request.user.id
        role = repo.role_of(dataset, uid)
        counts = repo.annotation_counts([m["_id"] for m in media])
        return Response({
            "job": _jobs_json([(job, dataset)], uid)[0],
            "results": [_image_json(m, job, role, uid, counts) for m in media],
        })


class JobExportView(APIView):
    """GET /jobs/{id}/export/?include_images= - like the dataset export, limited to the job's images."""

    def get(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        return export_response(request, dataset, job)


class JobAnnotationsImportView(APIView):
    """POST /jobs/{id}/annotations/import/ (file, mode) - only images of this job are matched."""

    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, job_id):
        job, dataset = _member_job(request.user, job_id)
        uid = request.user.id
        if not (repo.role_of(dataset, uid) == Role.OWNER or job["assignee_id"] == uid):
            return _error(403, "permission_denied", "Chỉ owner hoặc người được giao mới import được vào job này.")
        return import_response(request, dataset, job)


class ImageFileView(APIView):
    """GET /images/{id}/file/ - the original image from the storage folder, for members only."""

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

    def delete(self, request, image_id):
        media, dataset, job, role = _member_media(request.user, image_id)
        if role != Role.OWNER:
            return _error(403, "permission_denied", "Chỉ owner của project mới xóa được ảnh.")
        with transaction.atomic():
            repo.delete_media(media["_id"])  # its annotations are deleted with it (CASCADE)
            repo.touch(dataset["_id"])
        delete_quietly([key_of(media["storage"]), annotation_snapshot_key(media["dataset_id"], media["_id"])])
        refresh_job_status(media.get("job_id"))
        return Response(status=204)


class ImageAnnotationsView(APIView):
    """GET /images/{id}/annotations/   PUT {annotations: [{kind, bbox:[x,y,w,h], transcription?}]}.

    PUT replaces every annotation of the image (editor "Save"). Any edit puts
    the image back to "pending" (or "unlabeled" if it has no box left).
    """

    def get(self, request, image_id):
        media, _dataset, job, role = _member_media(request.user, image_id)
        uid = request.user.id
        anns = repo.annotations_for([media["_id"]])
        counts = repo.annotation_counts([media["_id"]])
        out = [annotation_json(a) for a in anns]
        for item, a in zip(out, anns, strict=True):
            item["status"] = a["status"]
        return Response({"image": _image_json(media, job, role, uid, counts), "annotations": out})

    def put(self, request, image_id):
        media, dataset, job, role = _member_media(request.user, image_id)
        uid = request.user.id
        if not _can_edit(job, role, uid):
            return _error(403, "permission_denied", "Chỉ owner hoặc người được giao job mới sửa được nhãn của ảnh này.")
        result = validate_image_annotations(media, request.data.get("annotations"))
        if not result.ok:
            return Response({"error": {
                "code": "validation_error",
                "message": f"Có {result.errors_count} nhãn không hợp lệ, chưa lưu gì.",
                "details": result.errors,
            }}, status=400)
        t = now()
        docs = [repo.new_annotation_doc(dataset["_id"], media["_id"], n, a.kind, a.x1, a.y1, a.x2, a.y2,
                                        a.transcription, uid, "manual", None, t)
                for n, a in enumerate(result.annotations, start=1)]
        status = Review.PENDING if docs else Review.UNLABELED
        with transaction.atomic():
            repo.delete_annotations([media["_id"]])
            if docs:
                repo.insert_annotations(docs)
            repo.set_review_status([media["_id"]], status)
            repo.touch(dataset["_id"])
        refresh_job_status(media.get("job_id"))
        write_annotation_snapshots([media])  # JSON copy in storage/annotations/
        return self.get(request, image_id)


class ImageReviewView(APIView):
    """POST /images/{id}/review/ {decision: approved | rejected}."""

    def post(self, request, image_id):
        media, dataset, job, role = _member_media(request.user, image_id)
        uid = request.user.id
        if not _can_review(job, role, uid):
            return _error(403, "permission_denied", "Bạn không có quyền duyệt ảnh này.")
        decision = request.data.get("decision")
        if decision not in (Review.APPROVED, Review.REJECTED):
            return _error(400, "validation_error", 'decision phải là "approved" hoặc "rejected".')
        t = now()
        with transaction.atomic():
            repo.set_review_status([media["_id"]], decision)
            repo.review_annotations(media["_id"], decision, uid, t)
            repo.touch(dataset["_id"])  # an export made before this review is out of date
        refresh_job_status(media.get("job_id"))
        job_status = repo.get_job(media["job_id"])["status"] if media.get("job_id") else None
        return Response({"id": media["_id"], "review_status": decision, "job_status": job_status})
