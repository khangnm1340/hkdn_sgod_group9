"""Import / export dataset của Task (theo kiểu CVAT "Import dataset" / "Export dataset").

    GET  /api/v1/imports/formats/                       các định dạng import / export
    POST /api/v1/imports/                               tạo Task mới từ file ZIP (multipart: file, name)
    POST /api/v1/tasks/{task_id}/dataset/import/        thêm ảnh + nhãn từ file ZIP vào Task có sẵn
    GET  /api/v1/tasks/{task_id}/dataset/export/        tải Task về thành file ZIP

Import kiểm tra toàn bộ file trước; có lỗi thì trả báo cáo (400) và không ghi gì.
Xác thực dùng cấu hình chung của dự án (REST_FRAMEWORK), view không tự làm auth.
"""

from __future__ import annotations

import re
import zipfile
from types import SimpleNamespace

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from tasks.models import Task

from . import formats, importer, repo, services

FORMAT_CHOICES = list(formats.ALL_FORMATS)
IMPORT_CHOICES = [formats.FMT_AUTO, *FORMAT_CHOICES]

_FILE_BODY = {
    "multipart/form-data": {
        "type": "object",
        "properties": {"file": {"type": "string", "format": "binary", "description": "File .zip của dataset"}},
        "required": ["file"],
    }
}
_FORMAT_PARAM = OpenApiParameter(
    "format", str, OpenApiParameter.QUERY, required=False, enum=IMPORT_CHOICES, default=formats.FMT_AUTO,
    description="Định dạng của file ZIP; `auto` = tự nhận diện theo tên file bên trong.",
)


class FormatParamNegotiation(DefaultContentNegotiation):
    """``?format=`` ở đây là định dạng dataset (như CVAT), không phải định dạng response của DRF."""

    settings = SimpleNamespace(URL_FORMAT_OVERRIDE=None)


class _ImportExportView(APIView):
    content_negotiation_class = FormatParamNegotiation


def _error(status: int, code: str, message: str, details: dict | None = None) -> Response:
    return Response({"error": {"code": code, "message": message, "details": details or {}}}, status=status)


def _task_for(user, task_id, write: bool) -> Task | None:
    """Task mà ``user`` được dùng: chủ task / người tạo dataset; đọc (export) thì thêm người được giao job."""
    allowed = Q(owner=user) | Q(dataset__created_by=user)
    if not write:
        allowed |= Q(jobs__assignee=user)
    return Task.objects.filter(allowed, pk=task_id).select_related("dataset").distinct().first()


def _analyze(upload, fmt: str):
    """(zipfile, analysis) hoặc (None, Response lỗi)."""
    if upload is None:
        return None, _error(400, "validation_error", "Thiếu file (trường `file`).")
    if upload.size > settings.IMPORT_MAX_ZIP_BYTES:
        return None, _error(400, "archive_too_large", "File vượt giới hạn dung lượng import.")
    if fmt != formats.FMT_AUTO and fmt not in FORMAT_CHOICES:
        return None, _error(400, "format_not_supported", f'Định dạng "{fmt}" không được hỗ trợ.',
                            {"supported": IMPORT_CHOICES})
    try:
        zf = zipfile.ZipFile(upload)
    except zipfile.BadZipFile:
        return None, _error(400, "invalid_archive", "File tải lên không phải ZIP hợp lệ.")
    analysis = services.analyze_archive(zf, fmt)
    if not analysis.ok:
        zf.close()
        return None, Response({"status": "failed", "report": analysis.report()}, status=400)
    return zf, analysis


def _imported(task: Task, analysis, counts: dict, status: int) -> Response:
    return Response({
        "status": "imported",
        "task_id": str(task.pk),
        "task_name": task.name,
        "format": analysis.format,
        "images": counts["images"],
        "annotations": counts["annotations"],
        "report": analysis.report(),
    }, status=status)


class FormatsView(_ImportExportView):
    @extend_schema(tags=["import-export"], summary="Các định dạng import / export",
                   responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response({
            "importers": [{"name": formats.FMT_AUTO, "annotations_file": "tự nhận diện"}]
            + [{"name": n, "annotations_file": formats.EXPECTED[n]} for n in FORMAT_CHOICES],
            "exporters": [{"name": n, "annotations_file": formats.EXPECTED[n]} for n in FORMAT_CHOICES],
        })


class TaskFromDatasetView(_ImportExportView):
    """Tạo Task mới rồi import file ZIP vào đó."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["import-export"], summary="Tạo Task mới từ file ZIP",
        parameters=[_FORMAT_PARAM],
        request={"multipart/form-data": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "format": "binary", "description": "File .zip của dataset"},
                "name": {"type": "string", "description": "Tên task (mặc định: tên file)"},
                "description": {"type": "string"},
            },
            "required": ["file"],
        }},
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiResponse(description="File không hợp lệ: báo cáo lỗi")},
    )
    def post(self, request):
        zf, analysis = _analyze(request.FILES.get("file"), request.query_params.get("format") or formats.FMT_AUTO)
        if zf is None:
            return analysis
        upload_name = request.FILES["file"].name
        name = (str(request.data.get("name") or "").strip()
                or re.sub(r"\.zip$", "", upload_name, flags=re.I) or "Imported task")
        with zf:
            task = importer.create_task(name, str(request.data.get("description") or ""), request.user)
            try:
                counts = importer.import_into_task(zf, analysis, task, request.user)
            except Exception:
                task.dataset.delete()  # không để lại task rỗng khi ghi ảnh thất bại
                raise
        return _imported(task, analysis, counts, 201)


class TaskDatasetImportView(_ImportExportView):
    """Thêm ảnh + nhãn từ file ZIP vào Task có sẵn."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["import-export"], summary="Import file ZIP vào Task",
        parameters=[_FORMAT_PARAM], request=_FILE_BODY,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiResponse(description="File không hợp lệ: báo cáo lỗi"),
                   404: OpenApiResponse(description="Không có task hoặc không có quyền")},
    )
    def post(self, request, task_id):
        task = _task_for(request.user, task_id, write=True)
        if task is None:
            return _error(404, "not_found", "Không tìm thấy task.")
        zf, analysis = _analyze(request.FILES.get("file"), request.query_params.get("format") or formats.FMT_AUTO)
        if zf is None:
            return analysis
        with zf:
            counts = importer.import_into_task(zf, analysis, task, request.user)
        return _imported(task, analysis, counts, 200)


class TaskDatasetExportView(_ImportExportView):
    """Tải Task về thành file ZIP theo định dạng chọn."""

    @extend_schema(
        tags=["import-export"], summary="Export Task ra file ZIP",
        parameters=[
            OpenApiParameter("format", str, OpenApiParameter.QUERY, required=False, enum=FORMAT_CHOICES,
                             default=services.FMT_LABEL_SPACE, description="Định dạng file export"),
            OpenApiParameter("save_images", bool, OpenApiParameter.QUERY, required=False, default=True,
                             description="Kèm file ảnh (false = chỉ nhãn)"),
        ],
        responses={(200, "application/zip"): OpenApiTypes.BINARY,
                   404: OpenApiResponse(description="Không có task hoặc không có quyền")},
    )
    def get(self, request, task_id):
        task = _task_for(request.user, task_id, write=False)
        if task is None:
            return _error(404, "not_found", "Không tìm thấy task.")
        fmt = request.query_params.get("format") or services.FMT_LABEL_SPACE
        if fmt not in FORMAT_CHOICES:
            return _error(400, "format_not_supported", f'Định dạng "{fmt}" không được hỗ trợ.',
                          {"supported": FORMAT_CHOICES})
        save_images = request.query_params.get("save_images", "true").lower() not in ("false", "0", "no")
        try:
            fh = services.export_archive({"name": task.name}, repo.media_list(task), fmt, save_images)
        except services.ExportTooLarge:
            return _error(413, "export_too_large", "Task vượt giới hạn dung lượng export (EXPORT_MAX_MB).")
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", task.name).strip("-.") or "task"
        suffix = re.sub(r"[^a-z0-9]+", "-", fmt.lower()).strip("-")
        return FileResponse(fh, as_attachment=True, filename=f"{slug[:80]}-{suffix}.zip",
                            content_type="application/zip")
