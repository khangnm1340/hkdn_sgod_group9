"""Tasks: list/detail, export, import annotations.

Rows come from PostgreSQL (datasets/repo.py), files from the local storage folder.
Spec sections 5.2, 5.7 and 11.
"""

import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from imports.models import BackgroundRequest, Upload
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

    return {
        "id": u.id,
        "email": u.email,
        "name": name or u.email
    }


def users_brief(ids) -> dict:
    """Return user information in one query."""

    ids = {i for i in ids if i is not None}

    found = get_user_model().objects.in_bulk(ids)

    return {
        i: (
            user_brief(found[i])
            if i in found
            else {
                "id": i,
                "email": "",
                "name": f"User {i}"
            }
        )
        for i in ids
    }


def task_json(
    d: dict,
    user_id: int,
    stats: dict,
    users: dict | None = None
) -> dict:

    s = stats.get(d["_id"], {})

    users = (
        users
        if users is not None
        else users_brief([d["created_by"]])
    )

    return {
        "id": d["_id"],
        "name": d["name"],
        "description": d.get("description", ""),
        "organization_id": d.get("organization_id"),
        "attributes": d.get("attributes", {}),
        "segment_size": d.get("segment_size"),
        "created_by": d["created_by"],
        "created_by_user": users.get(d["created_by"]),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
        "can_manage": repo.manages_task(d, user_id),
        "image_count": s.get("image_count", 0),

        "status": (
            "ready"
            if s.get("image_count", 0)
            else "uploading"
        ),

        "annotation_count": s.get("annotation_count", 0),
        "total_size_bytes": s.get("total_size_bytes", 0),
        "unassigned_count": s.get("unassigned_count", 0),
        "job_count": s.get("job_count", 0),
        "job_seq": d.get("job_seq", 0),
    }


class TaskListView(APIView):
    """GET /tasks/?search= - the user's tasks, newest first, paginated."""

    @extend_schema(
        operation_id="list_task_records",
        responses=OpenApiTypes.OBJECT,
        parameters=[
            OpenApiParameter(
                "search",
                str,
                required=False
            )
        ]
    )
    def get(self, request):

        raw_org = request.query_params.get("organization_id")
        organization_id = serializers.UUIDField().run_validation(raw_org) if raw_org is not None else None
        docs = repo.tasks_for(
            request.user.id,
            request.query_params.get("search"), organization_id=organization_id,
        )

        paginator = PageNumberPagination()

        page = paginator.paginate_queryset(
            docs,
            request,
            view=self
        )

        stats = repo.task_stats([
            d["_id"] for d in page
        ])

        users = users_brief(
            d["created_by"] for d in page
        )

        return paginator.get_paginated_response([
            task_json(
                d,
                request.user.id,
                stats,
                users
            )
            for d in page
        ])


def member_task(user, task_id) -> dict:

    task = repo.task_for(
        user.id,
        str(task_id)
    )

    if task is None:
        raise Http404

    return task


def delete_task(task: dict) -> dict:
    """Remove a task and its related database rows and storage files.

    PostgreSQL: the task row and its images, annotations, jobs,
    background requests and uploads are deleted.

    Storage: image files, annotation snapshots, exported ZIP files
    and temporary upload/import files are deleted.
    """

    task_id = task["_id"]

    images = repo.image_list(task_id)

    keys = []

    # 1. Collect image files and annotation snapshots

    for image in images:

        keys.append(
            key_of(image["storage"])
        )

        keys.append(
            annotation_snapshot_key(
                task_id,
                image["_id"]
            )
        )

    # 2. Collect background import/export files

    for r in BackgroundRequest.objects.filter(
        task_id=task_id
    ).values(
        "result_key",
        "staged_key"
    ):

        keys += [
            v for v in r.values()
            if v
        ]

    # 3. Collect temporary chunked upload files

    keys += list(
        Upload.objects.filter(
            task_id=task_id
        ).values_list(
            "storage_key",
            flat=True
        )
    )

    # 4. Delete database rows

    repo.delete_task(task_id)

    # 5. Delete storage files after database deletion

    delete_quietly(keys)

    return {
        "images": len(images),
        "files": len(keys)
    }


class TaskDetailView(APIView):

    @extend_schema(
        operation_id="retrieve_task_record",
        responses=OpenApiTypes.OBJECT
    )
    def get(self, request, task_id):

        d = member_task(
            request.user,
            task_id
        )

        return Response(
            task_json(
                d,
                request.user.id,
                repo.task_stats([d["_id"]])
            )
        )

    @extend_schema(
        responses={
            204: None,
            403: OpenApiTypes.OBJECT,
            409: OpenApiTypes.OBJECT
        }
    )
    @transaction.atomic
    def delete(self, request, task_id):
        """DELETE /tasks/{id}/: owner only, cannot be undone."""

        d = member_task(
            request.user,
            task_id
        )

        if not repo.manages_task(d, request.user.id):
            return _error(
                403,
                "permission_denied",
                "Chỉ người tạo task mới xóa được task."
            )

        if d.get("organization_id"):
            from organizations.models import Organization

            Organization.objects.select_for_update().get(pk=d["organization_id"])
            if not repo.manages_task(d, request.user.id):
                return _error(403, "permission_denied", "You can no longer manage this task.")

        from imports.rq import fail_stale

        fail_stale()

        if BackgroundRequest.objects.filter(
            task_id=d["_id"],
            status__in=["queued", "started"]
        ).exists():

            return _error(
                409,
                "task_busy",
                "Task đang có import/export chạy nền. "
                "Đợi chạy xong rồi xóa."
            )

        delete_task(d)

        return Response(status=204)


def _safe_filename(
    name: str,
    suffix: str = ".zip"
) -> str:

    slug = (
        re.sub(
            r"[^A-Za-z0-9._-]+",
            "-",
            name.lower()
        ).strip("-.")
        or "task"
    )

    return f"{slug[:100]}{suffix}"


def _error(status, code, message):

    return Response({
        "error": {
            "code": code,
            "message": message
        }
    }, status=status)


def export_response(
    request,
    task: dict,
    job: dict | None = None
):
    """Export ZIP or annotations.json only."""

    base = (
        task["name"]
        if job is None
        else f"{task['name']}-job-{job['seq']}"
    )

    include_images = (
        request.query_params.get(
            "include_images",
            "true"
        ).lower() != "false"
    )

    if not include_images:

        resp = HttpResponse(
            export_annotations_json(task, job),
            content_type="application/json"
        )

        resp["Content-Disposition"] = (
            f'attachment; filename="'
            f'{_safe_filename(base + "-annotations", ".json")}"'
        )

        return resp

    try:

        fh = export_dataset(task, job)

    except ExportTooLarge:

        return _error(
            413,
            "export_too_large",
            "Task vượt giới hạn dung lượng export. "
            "Hãy chia nhỏ task rồi thử lại."
        )

    return FileResponse(
        fh,
        as_attachment=True,
        filename=_safe_filename(base),
        content_type="application/zip"
    )


class AnnotationImportRequestSerializer(serializers.Serializer):

    file = serializers.FileField(
        help_text=(
            "Label Space JSON, CVAT XML "
            "hoặc ZIP chứa annotations.xml."
        )
    )

    mode = serializers.ChoiceField(
        choices=(MODE_MERGE, MODE_REPLACE),
        default=MODE_MERGE
    )


def import_response(
    request,
    task: dict,
    job: dict | None = None
):
    """Validate and apply uploaded JSON or CVAT annotations."""

    mode = request.data.get(
        "mode",
        MODE_MERGE
    )

    if mode not in (MODE_MERGE, MODE_REPLACE):

        return _error(
            400,
            "validation_error",
            'mode phải là "merge" hoặc "replace".'
        )

    upload = request.FILES.get("file")

    if upload is None:

        return _error(
            400,
            "validation_error",
            "Thiếu tệp annotation (trường 'file')."
        )

    if upload.size > settings.IMPORT_MAX_JSON_BYTES:

        return _error(
            400,
            "json_too_large",
            "Tệp annotations vượt giới hạn dung lượng."
        )

    result, added, skipped, deleted = import_annotations(
        task,
        request.user.id,
        upload.read(),
        mode,
        job,
        filename=upload.name
    )

    report = result.report()

    return Response({

        "status": (
            "imported"
            if result.ok
            else "failed"
        ),

        "mode": mode,
        "summary": report["summary"],
        "errors": report["errors"],
        "added": added,
        "skipped_duplicates": skipped,
        "deleted": deleted,
    })


class TaskExportView(APIView):
    """GET /tasks/{id}/export/?include_images=true|false."""

    @extend_schema(
        responses={
            (200, "application/zip"): OpenApiTypes.BINARY,
            (200, "application/json"): OpenApiTypes.OBJECT,
            413: OpenApiTypes.OBJECT
        },
        parameters=[
            OpenApiParameter(
                "include_images",
                bool,
                required=False
            )
        ]
    )
    def get(self, request, task_id):

        task = member_task(
            request.user,
            task_id
        )

        if not repo.manages_task(task, request.user.id):

            return _error(
                403,
                "permission_denied",
                "Chỉ người tạo task mới export toàn bộ task."
            )

        return export_response(
            request,
            task
        )


class AnnotationsImportView(APIView):
    """POST /tasks/{id}/annotations/import/ - task creator."""

    parser_classes = (
        MultiPartParser,
        FormParser
    )

    @extend_schema(
        request=AnnotationImportRequestSerializer,
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            403: OpenApiTypes.OBJECT
        }
    )
    def post(self, request, task_id):

        task = member_task(
            request.user,
            task_id
        )

        if not repo.manages_task(task, request.user.id):

            return _error(
                403,
                "permission_denied",
                "Chỉ người tạo task mới import annotation toàn bộ task."
            )

        return import_response(
            request,
            task
        )
