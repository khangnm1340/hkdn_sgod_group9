"""Datasets (shown as "Tasks" in the UI): list/detail, export, import annotations.

Rows come from PostgreSQL (datasets/repo.py), files from the local storage folder.
Spec sections 5.2, 5.7 and 11.
"""

import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import FileResponse, Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from imports.models import BackgroundRequest, ImportBatch, Upload
from imports.services import (
    MODE_MERGE,
    MODE_REPLACE,
    ExportTooLarge,
    annotation_snapshot_key,
    export_annotations_json,
    export_dataset,
    import_annotations,
)
from store.objects import delete_quietly, key_of

from . import repo


def user_brief(u) -> dict:
    name = f"{u.first_name} {u.last_name}".strip()
    return {"id": u.id, "email": u.email, "name": name or u.email}


def users_brief(ids) -> dict:
    """{user id: {id, email, name}} for display (one query for all ids)."""
    ids = {i for i in ids if i is not None}
    found = get_user_model().objects.in_bulk(ids)
    return {i: (user_brief(found[i]) if i in found else {"id": i, "email": "", "name": f"User {i}"}) for i in ids}


def dataset_json(d: dict, user_id: int, stats: dict, users: dict | None = None) -> dict:
    s = stats.get(d["_id"], {})
    users = users if users is not None else users_brief([d["created_by"]])
    return {
        "id": d["_id"],
        "name": d["name"],
        "description": d.get("description", ""),
        "created_by": d["created_by"],
        "created_by_user": users.get(d["created_by"]),  # người tạo task: {id, email, name}
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
        "can_manage": repo.is_creator(d, user_id),
        "image_count": s.get("image_count", 0),
        # "uploading" until the first image, then "ready" (field of the task branch)
        "status": "ready" if s.get("image_count", 0) else "uploading",
        "annotation_count": s.get("annotation_count", 0),
        "total_size_bytes": s.get("total_size_bytes", 0),
        "unassigned_count": s.get("unassigned_count", 0),
        "job_count": s.get("job_count", 0),
        "job_seq": d.get("job_seq", 0),
    }


class DatasetListView(APIView):
    """GET /datasets/?search= - the user's datasets, newest first, paginated."""

    @extend_schema(operation_id="list_datasets", responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("search", str, required=False)])
    def get(self, request):
        docs = repo.datasets_for(request.user.id, request.query_params.get("search"))
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(docs, request, view=self)
        stats = repo.dataset_stats([d["_id"] for d in page])
        users = users_brief(d["created_by"] for d in page)
        return paginator.get_paginated_response([dataset_json(d, request.user.id, stats, users) for d in page])


def member_dataset(user, dataset_id) -> dict:
    dataset = repo.dataset_for(user.id, str(dataset_id))
    if dataset is None:
        raise Http404  # 404 for "not a member" so existence is not leaked
    return dataset


def delete_task(dataset: dict) -> dict:
    """Remove a task and everything in it: the database rows first, then the files.

    PostgreSQL: the ``datasets`` row; members, media, annotations, jobs, import_batches
    and requests of the task go with it (ON DELETE CASCADE).
    Files:      raw-images/<id>/…, annotations/<id>/…, exports/<rq_id>.zip, staged ZIPs.
    """
    pid = dataset["_id"]
    media = repo.media_list(pid)
    keys = []
    for m in media:
        keys.append(key_of(m["storage"]))
        keys.append(annotation_snapshot_key(pid, m["_id"]))
    for r in BackgroundRequest.objects.filter(task_id=pid).values("result_key", "staged_key"):
        keys += [v for v in r.values() if v]
    keys += [k for k in ImportBatch.objects.filter(dataset_id=pid).values_list("staged_key", flat=True) if k]
    keys += list(Upload.objects.filter(task_id=pid).values_list("storage_key", flat=True))
    repo.delete_dataset(pid)
    delete_quietly(keys)  # after the delete: a failed file delete only leaves an orphan file
    return {"images": len(media), "files": len(keys)}


class DatasetDetailView(APIView):
    @extend_schema(operation_id="retrieve_dataset", responses=OpenApiTypes.OBJECT)
    def get(self, request, dataset_id):
        d = member_dataset(request.user, dataset_id)
        return Response(dataset_json(d, request.user.id, repo.dataset_stats([d["_id"]])))

    @extend_schema(responses={204: None, 403: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    def delete(self, request, dataset_id):
        """DELETE /tasks/{id}/ (or /datasets/{id}/): owner only, cannot be undone."""
        d = member_dataset(request.user, dataset_id)
        if not repo.is_creator(d, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới xóa được task.")
        from imports.rq import fail_stale

        fail_stale()  # work lost on a backend restart must not block the delete forever
        if BackgroundRequest.objects.filter(task_id=d["_id"], status__in=["queued", "started"]).exists():
            return _error(409, "task_busy",
                          "Task đang có import/export chạy nền. Đợi chạy xong rồi xóa.")
        delete_task(d)
        return Response(status=204)


def _safe_filename(name: str, suffix: str = ".zip") -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.lower()).strip("-.") or "dataset"
    return f"{slug[:100]}{suffix}"


def _error(status, code, message):
    return Response({"error": {"code": code, "message": message}}, status=status)


def export_response(request, dataset: dict, job: dict | None = None):
    """Export ZIP (images + annotations.json) or annotations.json only.

    ``include_images=false`` -> annotations.json only. ``job`` limits the export
    to the images assigned to that job.
    """
    base = dataset["name"] if job is None else f"{dataset['name']}-job-{job['seq']}"
    include_images = request.query_params.get("include_images", "true").lower() != "false"
    if not include_images:
        resp = HttpResponse(export_annotations_json(dataset, job), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="{_safe_filename(base + "-annotations", ".json")}"'
        return resp
    try:
        fh = export_dataset(dataset, job)
    except ExportTooLarge:
        return _error(413, "export_too_large",
                      "Dataset vượt giới hạn dung lượng export. Hãy chia nhỏ dataset rồi thử lại.")
    return FileResponse(fh, as_attachment=True, filename=_safe_filename(base), content_type="application/zip")


class AnnotationImportRequestSerializer(serializers.Serializer):
    file = serializers.FileField(help_text="Label Space JSON, CVAT XML hoặc ZIP chứa annotations.xml.")
    mode = serializers.ChoiceField(choices=(MODE_MERGE, MODE_REPLACE), default=MODE_MERGE)


def import_response(request, dataset: dict, job: dict | None = None):
    """Validate then apply uploaded JSON or CVAT annotations (multipart: file, mode)."""
    mode = request.data.get("mode", MODE_MERGE)
    if mode not in (MODE_MERGE, MODE_REPLACE):
        return _error(400, "validation_error", 'mode phải là "merge" hoặc "replace".')
    upload = request.FILES.get("file")
    if upload is None:
        return _error(400, "validation_error", "Thiếu tệp annotation (trường 'file').")
    if upload.size > settings.IMPORT_MAX_JSON_BYTES:
        return _error(400, "json_too_large", "Tệp annotations vượt giới hạn dung lượng.")
    result, added, skipped, deleted = import_annotations(dataset, request.user.id, upload.read(), mode, job, filename=upload.name)
    report = result.report()
    return Response({
        "status": "imported" if result.ok else "failed",
        "mode": mode,
        "summary": report["summary"],
        "errors": report["errors"],
        "added": added,
        "skipped_duplicates": skipped,
        "deleted": deleted,
    })


class DatasetExportView(APIView):
    """GET /datasets/{id}/export/?include_images=true|false - task creator."""

    @extend_schema(responses={(200, "application/zip"): OpenApiTypes.BINARY,
                              (200, "application/json"): OpenApiTypes.OBJECT,
                              413: OpenApiTypes.OBJECT},
                   parameters=[OpenApiParameter("include_images", bool, required=False)])
    def get(self, request, dataset_id):
        dataset = member_dataset(request.user, dataset_id)
        if not repo.is_creator(dataset, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới export toàn bộ task.")
        return export_response(request, dataset)


class AnnotationsImportView(APIView):
    """POST /datasets/{id}/annotations/import/ (multipart: file, mode) - task creator."""

    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(request=AnnotationImportRequestSerializer, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT})
    def post(self, request, dataset_id):
        dataset = member_dataset(request.user, dataset_id)
        if not repo.is_creator(dataset, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới import annotation toàn bộ task.")
        return import_response(request, dataset)
