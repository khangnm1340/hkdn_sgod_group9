"""Tasks: list/detail, export, import annotations.

Rows come from PostgreSQL (datasets/repo.py), files from the local storage folder.
Spec sections 5.2, 5.7 and 11.
"""

import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.db.models import Count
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
        "annotation_color": d.get("annotation_color"),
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


def _confidence_of(attrs) -> float | None:
    if not isinstance(attrs, dict) or attrs.get("confidence") is None:
        return None
    try:
        val = float(attrs["confidence"])
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, val))


def _ocr_bucket(length: int) -> int:
    if length <= 3:
        return 0
    if length <= 8:
        return 1
    if length <= 15:
        return 2
    if length <= 30:
        return 3
    return 4


def _face_bucket(side_px: float) -> int:
    if side_px < 32:
        return 0
    if side_px < 64:
        return 1
    if side_px < 128:
        return 2
    if side_px < 256:
        return 3
    return 4


def _is_ai_scored(source: str, conf: float | None) -> bool:
    return conf is not None or source in ("auto", "ai")


def _tier_index(source: str, conf: float | None) -> int:
    if not _is_ai_scored(source, conf):
        return 0
    if conf is not None and conf >= 0.9:
        return 1
    if conf is not None and conf >= 0.7:
        return 2
    return 3


class TaskDashboardView(APIView):
    """GET /api/v1/tasks/{task_id}/dashboard/: real analytics for one task."""

    @extend_schema(
        operation_id="retrieve_task_dashboard",
        responses=OpenApiTypes.OBJECT,
        parameters=[
            OpenApiParameter("mode", str, required=False, description="ocr or face"),
        ],
    )
    def get(self, request, task_id):
        from annotations.models import Annotation
        from datasets.models import Image, Job

        task = member_task(request.user, task_id)
        tid = task["_id"]

        images_qs = Image.objects.filter(task_id=tid)
        image_count = images_qs.count()
        empty_image_count = images_qs.filter(annotations__isnull=True).count()
        duplicate_image_count = sum(
            row["n"] - 1
            for row in images_qs.values("sha256").annotate(n=Count("id")).filter(n__gt=1)
        )

        jobs_qs = Job.objects.filter(task_id=tid)
        job_count = jobs_qs.count()
        completed_job_count = jobs_qs.filter(status="completed").count()

        ann_rows = list(
            Annotation.objects.filter(task_id=tid).values(
                "id",
                "kind",
                "source",
                "x1",
                "y1",
                "x2",
                "y2",
                "transcription",
                "attributes",
                "image_id",
                "image__job_id",
                "image__original_filename",
            )
        )

        kind_counts = {"ocr": 0, "face": 0}
        source_counts = {"ai": 0, "manual": 0, "import": 0}
        empty_ocr_count = 0
        confidences: list[float] = []
        ai_scored_count = 0
        low_confidence_count = 0
        low_images_map: dict[str, dict] = {}

        for row in ann_rows:
            kind = row["kind"]
            if kind in kind_counts:
                kind_counts[kind] += 1

            conf = _confidence_of(row["attributes"])
            is_ai = _is_ai_scored(row["source"], conf)
            if row["source"] in ("auto", "ai"):
                source_counts["ai"] += 1
            elif row["source"] == "import":
                source_counts["import"] += 1
            else:
                source_counts["manual"] += 1

            if kind == "ocr" and not (row["transcription"] or "").strip():
                empty_ocr_count += 1

            if is_ai:
                ai_scored_count += 1
                if conf is not None:
                    confidences.append(conf)
                if conf is None or conf < 0.7:
                    low_confidence_count += 1
                    img_id = str(row["image_id"])
                    entry = low_images_map.get(img_id)
                    conf_pct = round(conf * 100, 1) if conf is not None else 0.0
                    if entry is None:
                        low_images_map[img_id] = {
                            "image_id": img_id,
                            "job_id": str(row["image__job_id"]) if row["image__job_id"] else None,
                            "filename": row["image__original_filename"] or "image",
                            "min_confidence": conf_pct,
                            "low_box_count": 1,
                        }
                    else:
                        entry["low_box_count"] += 1
                        if conf_pct < entry["min_confidence"]:
                            entry["min_confidence"] = conf_pct

        req_mode = (request.query_params.get("mode") or "").strip().lower()
        if req_mode in ("ocr", "face"):
            mode = req_mode
        elif kind_counts["face"] > kind_counts["ocr"]:
            mode = "face"
        else:
            mode = "ocr"

        chart_rows = [r for r in ann_rows if r["kind"] == mode]
        if not chart_rows and ann_rows:
            chart_rows = ann_rows

        if mode == "face":
            x_labels = ["<32px", "32–64", "64–128", "128–256", "256+"]
            x_axis_title = "Face BBox Size"
            y_axis_title = "Face Boxes"
            z_colors = ["#2563eb", "#14b8a6", "#f59e0b", "#ef4444"]
            title = "Face Label Distribution (3D Histogram)"
            subtitle = "Real face bounding-box sizes grouped by label source and AI confidence"
            scatter_x_title = "BBox Size (px)"
        else:
            x_labels = ["0–3", "4–8", "9–15", "16–30", "30+"]
            x_axis_title = "Text Length (chars)"
            y_axis_title = "Annotations"
            z_colors = ["#f97316", "#38bdf8", "#a855f7", "#ef4444"]
            title = "OCR Label Distribution (3D Histogram)"
            subtitle = "Real OCR text length buckets grouped by label source and AI confidence"
            scatter_x_title = "Text Length (chars)"

        z_labels = ["Manual / Import", "AI ≥90%", "AI 70–89%", "AI <70%"]
        values = [[0 for _ in x_labels] for _ in z_labels]

        for row in chart_rows:
            conf = _confidence_of(row["attributes"])
            z_idx = _tier_index(row["source"], conf)
            if mode == "face":
                side = max(abs(float(row["x2"]) - float(row["x1"])), abs(float(row["y2"]) - float(row["y1"])))
                x_idx = _face_bucket(side)
            else:
                text_len = len((row["transcription"] or "").strip())
                x_idx = _ocr_bucket(text_len)
            values[z_idx][x_idx] += 1

        max_scatter = 200
        step = max(1, len(chart_rows) // max_scatter) if len(chart_rows) > max_scatter else 1
        sampled = chart_rows[::step][:max_scatter]
        scatter_points = []
        for idx, row in enumerate(sampled):
            conf = _confidence_of(row["attributes"])
            is_ai = _is_ai_scored(row["source"], conf)
            z_idx = _tier_index(row["source"], conf)
            if mode == "face":
                side = max(abs(float(row["x2"]) - float(row["x1"])), abs(float(row["y2"]) - float(row["y1"])))
                x_norm = min(0.97, max(0.03, side / 320.0))
                x_display = f"{round(side)} px"
            else:
                text_len = len((row["transcription"] or "").strip())
                x_norm = min(0.97, max(0.03, text_len / 40.0))
                x_display = f"{text_len} chars"

            if is_ai:
                y_norm = conf if conf is not None else 0.0
                y_display = f"{round(y_norm * 100, 1)}% conf" if conf is not None else "No conf"
            else:
                y_norm = 1.0
                y_display = "Manual" if row["source"] == "manual" else "Import"

            z_norm = (z_idx + 0.18 + ((idx % 7) / 10.0)) / len(z_labels)
            scatter_points.append(
                {
                    "id": str(row["id"]),
                    "x": round(x_norm, 4),
                    "y": round(y_norm, 4),
                    "z": round(z_norm, 4),
                    "xDisplay": x_display,
                    "yDisplay": y_display,
                    "zLabel": z_labels[z_idx],
                    "zIndex": z_idx,
                    "color": z_colors[z_idx],
                    "sampleName": row["image__original_filename"] or "image",
                }
            )

        ai_runs = []
        try:
            from lambda_ai.models import LambdaRequest

            for req in LambdaRequest.objects.filter(task_id=tid).order_by("-created_at")[:10]:
                ai_runs.append(
                    {
                        "id": str(req.id),
                        "function_id": req.function_id,
                        "status": req.status,
                        "processed_images": req.processed_images,
                        "total_images": req.total_images,
                        "metrics": req.metrics or {},
                        "error": req.error or "",
                        "created_at": req.created_at.isoformat(),
                    }
                )
        except DatabaseError:
            ai_runs = []

        low_confidence_images = sorted(
            low_images_map.values(),
            key=lambda item: (item["min_confidence"], -item["low_box_count"]),
        )[:20]

        annotation_count = len(ann_rows)
        ai_labeled_percent = (
            round((ai_scored_count / annotation_count) * 100) if annotation_count > 0 else 0
        )
        avg_confidence = (
            round((sum(confidences) / len(confidences)) * 100, 1) if confidences else None
        )

        return Response(
            {
                "task_id": tid,
                "mode": mode,
                "image_count": image_count,
                "annotation_count": annotation_count,
                "empty_image_count": empty_image_count,
                "duplicate_image_count": duplicate_image_count,
                "empty_ocr_count": empty_ocr_count,
                "job_count": job_count,
                "completed_job_count": completed_job_count,
                "kind_counts": kind_counts,
                "source_counts": source_counts,
                "ai_labeled_percent": ai_labeled_percent,
                "avg_confidence": avg_confidence,
                "low_confidence_count": low_confidence_count,
                "low_confidence_images": low_confidence_images,
                "histogram": {
                    "mode": mode,
                    "title": title,
                    "subtitle": subtitle,
                    "xAxisTitle": x_axis_title,
                    "zAxisTitle": "Label Source / Confidence",
                    "yAxisTitle": y_axis_title,
                    "xLabels": x_labels,
                    "zLabels": z_labels,
                    "zColors": z_colors,
                    "values": values,
                    "scatterAxes": {
                        "xTitle": scatter_x_title,
                        "yTitle": "Confidence (%)",
                        "zTitle": "Label Source / Confidence",
                    },
                    "scatterPoints": scatter_points,
                    "totalAnnotations": len(chart_rows),
                },
                "ai_runs": ai_runs,
            }
        )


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
