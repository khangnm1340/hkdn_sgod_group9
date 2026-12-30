"""CVAT-style task dataset API (docs/database-and-api-spec.md section 13).

    GET  /server/annotation/formats/                 importers + exporters
    GET  /tasks/            POST /tasks/       list / create (name, description, attributes, segment_size)
    GET  /tasks/{id}/
    POST /tasks/{id}/dataset/uploads/              chunked upload (imports/uploads.py)
    POST /tasks/{id}/dataset/import/?format=&filename=&upload_id=  or multipart "file" -> 202 {rq_id}
    POST /tasks/{id}/dataset/export/?format=&save_images=&filename=        -> 202 {rq_id}
    GET  /tasks/{id}/dataset/download/?rq_id=      the finished export ZIP
    GET  /requests/            GET /requests/{rq_id}/ status, progress, result_url

Like CVAT, import and export run in the background: the client polls
``/requests/{rq_id}/`` until ``status`` is ``finished`` or ``failed``.
"""

import io
import os
import re
import unicodedata
from config.negotiation import FileContentNegotiation
from rest_framework.renderers import JSONRenderer
from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from datasets.attributes import AttributeValidationError, validate_attribute_definitions
from datasets.constants import MAX_JOB_QUANTITY
from datasets.views import (
    TaskDetailView as BaseTaskDetailView,
    TaskListView,
    task_json,
    member_task,
)
from store.objects import ObjectNotFound, delete_quietly, get_store

from organizations.access import MANAGERS
from organizations.views import organization_for

from . import rq, uploads
from .services import EXPORT_FORMATS, FMT_COCO, FMT_LABEL_SPACE, IMPORT_FORMATS
from .views import _zip_from_loose_files as zip_from_loose_files

FORMAT_INFO = {
    FMT_LABEL_SPACE: {"ext": "ZIP", "description": "images/… + annotations.json (annotation-platform v1)"},
    FMT_COCO: {"ext": "ZIP", "description": "images/… + annotations/instances_default.json"},
    "CVAT 1.1": {"ext": "ZIP", "description": "images/… + annotations.xml (CVAT for images 1.1)"},
    "YOLO 1.1": {"ext": "ZIP", "description": "obj.names + obj_train_data/<ảnh> + <ảnh>.txt (OCR mất chữ)"},
    "Pascal VOC 1.1": {"ext": "ZIP", "description": "JPEGImages/… + Annotations/*.xml + labelmap.txt"},
    "ICDAR Localization 1.0": {"ext": "ZIP", "description": "images/default/… + text_localization/default/gt_<ảnh>.txt "
                               "(khung chữ OCR + nội dung; khung face không được ghi)"},
    "WiderFace 1.0": {"ext": "ZIP", "description": "WIDER_train/images/… + wider_face_split/wider_face_train_bbx_gt.txt "
                      "(khung face; khung OCR không được ghi)"},
}


class TaskCreateRequestSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField(required=False, allow_null=True)
    name = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True)
    annotation_color = serializers.RegexField(
        r"^#[0-9A-Fa-f]{6}$", max_length=7, required=False, allow_null=True,
        help_text="Màu khung annotation của task, dạng #RRGGBB.",
    )
    segment_size = serializers.IntegerField(
        min_value=1, max_value=MAX_JOB_QUANTITY, required=False, allow_null=True,
        help_text="Số ảnh mỗi Job. Khi tải ảnh thành công, backend tự chia Job theo số này.",
    )
    attributes = serializers.DictField(
        child=serializers.ListField(child=serializers.DictField()),
        required=False,
        default=dict,
        help_text=(
            "Định nghĩa attribute theo kind (ocr, face). "
            "Mỗi attribute có name, input_type, default_value "
            "và values nếu là select hoặc radio."
        ),
    )


class TaskDatasetImportRequestSerializer(serializers.Serializer):
    file = serializers.FileField(required=False)


class TaskDatasetExportRequestSerializer(serializers.Serializer):
    pass


AUTO = {"name": "auto", "ext": "ZIP, JPG, PNG",
        "description": "Tự nhận diện format theo tên tệp trong ZIP; 1 ảnh lẻ → import ảnh chưa có nhãn"}
IMAGE_EXT = (".jpg", ".jpeg", ".png")


def _error(status, code, message, **extra):
    body = {"code": code, "message": message, **extra}
    return Response({"error": body}, status=status)


def _iso(t):
    return t.isoformat().replace("+00:00", "Z") if t else None


def request_json(doc: dict) -> dict:
    op = doc["operation"]
    result_url = None
    if op["type"] == rq.EXPORT_DATASET and doc["status"] == rq.FINISHED and doc.get("result_key"):
        result_url = f"/api/v1/tasks/{op['task_id']}/dataset/download/?rq_id={doc['_id']}"
    return {
        "id": doc["_id"],
        "status": doc["status"],
        "progress": doc.get("progress", 0),
        "message": doc.get("message", ""),
        "operation": op,
        "created_date": _iso(doc.get("created_date")),
        "started_date": _iso(doc.get("started_date")),
        "finished_date": _iso(doc.get("finished_date")),
        "expiry_date": _iso(doc.get("expiry_date")),
        "result_url": result_url,
        "result_id": doc.get("result_id"),
        "report": doc.get("report"),
        "cancellable": doc["status"] in (rq.QUEUED, rq.STARTED),
    }


class AboutView(APIView):
    """Like CVAT's /api/server/about: which backend, database and file storage answer."""

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from django.db import connection

        from store.objects import check
        status = check()
        db = connection.settings_dict
        name = {"postgresql": "PostgreSQL", "sqlite3": "SQLite"}.get(connection.vendor, connection.vendor)
        where = f"{db.get('HOST') or 'localhost'}:{db.get('PORT') or '5432'}/{db.get('NAME')}" \
            if connection.vendor == "postgresql" else str(db.get("NAME"))
        store = get_store()
        storage = ("memory (tests)" if settings.STORAGE_BACKEND == "memory"
                   else store.describe() if hasattr(store, "describe") else f"local: {settings.STORAGE_DIR}")
        return Response({
            "name": "Label Space", "version": "postgres-local-1", "pid": os.getpid(),
            "database": f"{name} ({where})",
            "storage": storage + ("" if status == "ok" else f" — {status}"),
        })


class FormatsView(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({
            "importers": [AUTO] + [{"name": n, **FORMAT_INFO[n]} for n in IMPORT_FORMATS],
            "exporters": [{"name": n, **FORMAT_INFO[n]} for n in EXPORT_FORMATS],
        })


class TaskListCreateView(TaskListView):
    @extend_schema(operation_id="list_tasks", responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter("search", str), OpenApiParameter("organization_id", OpenApiTypes.UUID)])
    def get(self, request):
        return super().get(request)

    @extend_schema(
        request=TaskCreateRequestSerializer,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    @transaction.atomic
    def post(self, request):
        name = str(request.data.get("name") or "").strip()
        if not name or len(name) > 150:
            return _error(400, "validation_error", "Tên task là bắt buộc (tối đa 150 ký tự).", field="name")
        description = str(request.data.get("description") or "")[:2000]
        fields = TaskCreateRequestSerializer().fields
        settings = {}
        for field in ("segment_size", "annotation_color"):
            try:
                settings[field] = fields[field].run_validation(request.data.get(field))
            except serializers.ValidationError as exc:
                return _error(400, "validation_error", str(exc.detail[0]), field=field)
        try:
            attributes = validate_attribute_definitions(
                request.data.get("attributes", {})
            )
        except AttributeValidationError as exc:
            return _error(400, "validation_error", str(exc), field="attributes")

        organization_id = serializers.UUIDField(allow_null=True).run_validation(request.data.get("organization_id"))
        if organization_id is not None:
            _, membership = organization_for(request.user, organization_id, lock=True)
            if membership.role not in MANAGERS:
                return _error(403, "permission_denied", "Only organization managers can create tasks.")
        doc = repo.create_task(
            name,
            description,
            request.user.id,
            attributes=attributes, organization_id=organization_id, **settings,
        )
        return Response(task_json(doc, request.user.id, repo.task_stats([doc["_id"]])), status=201)


class TaskDetailView(BaseTaskDetailView):
    """GET / DELETE /tasks/{task_id}/ (a task is a ``datasets.Task`` row)."""

    @extend_schema(operation_id="retrieve_task", responses=OpenApiTypes.OBJECT)
    def get(self, request, task_id):
        return super().get(request, task_id=task_id)

    @extend_schema(request=None, responses={204: None, 403: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    def delete(self, request, task_id):
        return super().delete(request, task_id=task_id)


MEMORY_HINT = (f" [backend PID {os.getpid()}]"
               " Nếu có 2 backend cùng chạy cổng 8000 (Windows cho phép), mỗi request rơi vào một process khác nhau.")


class TaskNotFound(Exception):
    pass


def task_for(request, task_id) -> dict:
    """member_task() with a clear message instead of DRF's bare "Not found."."""
    try:
        return member_task(request.user, task_id)
    except Http404:
        raise TaskNotFound() from None


def _task_404(task_id):
    return _error(404, "task_not_found",
                  f"Không tìm thấy task {task_id} (không tồn tại hoặc bạn không phải người tạo task)." + MEMORY_HINT)


def _filename(raw: str, default: str) -> str:
    """File-name safe text; Vietnamese accents are dropped ("Văn bản" -> "Van-ban")."""
    text = unicodedata.normalize("NFD", (raw or "").replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-.")[:100]
    return name or default


class TaskDatasetImportView(APIView):
    """Start "Import dataset" (202 {rq_id}) for a task with no images.

    Non-empty tasks must use annotation-only import for existing images.

    Two ways to send the file, like CVAT:
      * ``?upload_id=`` - a file already sent in chunks (imports/uploads.py); any size up to
        IMPORT_MAX_ZIP_MB (25 GB by default). This is what the web UI uses.
      * multipart ``file`` - one request, fine for small files and scripts.
    """

    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(
        parameters=[
            OpenApiParameter("format", str, required=False, description="Tên format hoặc auto."),
            OpenApiParameter("filename", str, required=False),
            OpenApiParameter("upload_id", str, required=False, description="ID của file đã upload theo chunk."),
        ],
        request=TaskDatasetImportRequestSerializer,
        responses={202: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT,
                   403: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT,
                   409: OpenApiTypes.OBJECT, 405: OpenApiTypes.OBJECT},
    )
    def post(self, request, task_id):
        try:
            task = task_for(request, task_id)
        except TaskNotFound:
            return _task_404(task_id)
        if not rq.can_import(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới được import dataset.")
        # Fast rejection before reading files or consuming a chunked upload.
        # The import service must repeat this check under a task row lock.
        if repo.count_images(task["_id"]):
            return _error(409, "task_has_images",
                          "Task đã có ảnh, không thể import thêm ảnh mới.")
        fmt = request.query_params.get("format") or "auto"
        if fmt != "auto" and fmt not in IMPORT_FORMATS:
            return _error(405, "format_not_available", f'Format "{fmt}" không được hỗ trợ để import.')
        if request.query_params.get("upload_id"):
            return self._from_upload(request, task, fmt)
        upload = request.FILES.get("file")
        loose = request.FILES.getlist("files")
        if upload is None and len(loose) == 1:
            upload = loose[0]
        if upload is None or len(loose) > 1:
            return _error(400, "validation_error", "Hãy chọn đúng 1 tệp: một file .zip hoặc một ảnh JPG/PNG.")
        if upload.size > settings.IMPORT_MAX_ZIP_BYTES:
            return _error(400, "archive_too_large", "Dung lượng tải lên vượt giới hạn cho phép.")
        lower = upload.name.lower()
        if lower.endswith(IMAGE_EXT):
            # One image -> a Label Space ZIP with just that image (no annotations yet).
            upload, _name = zip_from_loose_files([upload])
            fmt = FMT_LABEL_SPACE
        elif not lower.endswith(".zip"):
            return _error(400, "unsupported_file", "Chỉ nhận 1 file .zip hoặc 1 ảnh JPG/PNG.")
        rq.purge_expired()
        upload.seek(0)
        doc = rq.enqueue_import(task, request.user.id, fmt,
                                request.query_params.get("filename") or upload.name, fileobj=upload)
        return Response({"rq_id": doc["_id"]}, status=202)

    def _from_upload(self, request, task, fmt):
        up = uploads.get_upload(request.user.id, request.query_params["upload_id"])
        if up is None or str(up.task_id) != task["_id"]:
            return _error(404, "upload_not_found", "Không tìm thấy file đã tải lên (đã hết hạn hoặc đã import).")
        received = uploads.offset_of(up)
        if received != up.length:
            return _error(409, "upload_incomplete",
                          f"File mới nhận {received}/{up.length} byte, hãy gửi tiếp rồi mới import.")
        filename = request.query_params.get("filename") or up.filename
        rq.purge_expired()
        if up.filename.lower().endswith(IMAGE_EXT):
            store = get_store()
            with store.open(up.storage_key) as fh:
                image = io.BytesIO(fh.read())
            image.name = up.filename
            image.size = up.length
            packed, _name = zip_from_loose_files([image])
            delete_quietly([uploads.take_over(up)])
            packed.seek(0)
            doc = rq.enqueue_import(task, request.user.id, FMT_LABEL_SPACE, filename, fileobj=packed)
        else:
            doc = rq.enqueue_import(task, request.user.id, fmt, filename, staged_key=uploads.take_over(up))
        return Response({"rq_id": doc["_id"]}, status=202)


class TaskDatasetExportView(APIView):
    @extend_schema(
        request=None,
        parameters=[
            OpenApiParameter("format", str, required=False),
            OpenApiParameter("save_images", bool, required=False),
            OpenApiParameter("filename", str, required=False),
        ],
        responses={200: OpenApiTypes.OBJECT, 202: OpenApiTypes.OBJECT, 405: OpenApiTypes.OBJECT},
    )
    def post(self, request, task_id):
        try:
            task = task_for(request, task_id)
        except TaskNotFound:
            return _task_404(task_id)
        if not repo.manages_task(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới export toàn bộ task.")
        fmt = request.query_params.get("format") or FMT_LABEL_SPACE
        if fmt not in EXPORT_FORMATS:
            return _error(405, "format_not_available", f'Format "{fmt}" không được hỗ trợ để export.')
        save_images = request.query_params.get("save_images", "false").lower() in ("1", "true", "yes")
        default = f"{task['name']}-{fmt.split()[0].lower()}{'-images' if save_images else ''}"
        filename = _filename(request.query_params.get("filename", ""), _filename(default, "dataset"))
        if not filename.lower().endswith(".zip"):
            filename += ".zip"
        rq.purge_expired()
        doc = rq.enqueue_export(task, request.user.id, fmt, save_images, filename)
        # a finished export of the unchanged task is reused: 200 instead of 202 (nothing to wait for)
        return Response({"rq_id": doc["_id"], "reused": bool(doc.get("reused"))}, status=200 if doc.get("reused") else 202)


class TaskDatasetDownloadView(APIView):
    renderer_classes = [JSONRenderer]
    content_negotiation_class = FileContentNegotiation
    @extend_schema(
        parameters=[OpenApiParameter("rq_id", str, required=True)],
        responses={(200, "application/zip"): OpenApiTypes.BINARY,
                   400: OpenApiTypes.OBJECT, 410: OpenApiTypes.OBJECT},
    )
    def get(self, request, task_id):
        doc = rq.get_request(request.user.id, request.query_params.get("rq_id", ""))
        if doc is None or doc["operation"]["task_id"] != str(task_id) \
                or doc["operation"]["type"] != rq.EXPORT_DATASET:
            raise Http404
        if doc["operation"]["target"] != "job":
            member_task(request.user, task_id)
        if doc["status"] != rq.FINISHED or not doc.get("result_key"):
            return _error(400, "not_ready", "Export chưa hoàn tất.")
        try:
            fh = get_store().open(doc["result_key"])  # streamed, a big ZIP never sits in memory
        except ObjectNotFound:
            return _error(410, "expired", "File export đã hết hạn, hãy export lại.")
        return FileResponse(fh, as_attachment=True, filename=doc["operation"]["filename"],
                            content_type="application/zip")


class RequestListView(APIView):
    @extend_schema(operation_id="list_requests", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({"results": [request_json(d) for d in rq.list_requests(request.user.id)]})


class RequestDetailView(APIView):
    @extend_schema(operation_id="retrieve_request", responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, rq_id):
        doc = rq.get_request(request.user.id, rq_id)
        if doc is None:
            return _error(404, "request_not_found", f"Không tìm thấy request {rq_id}." + MEMORY_HINT)
        return Response(request_json(doc))


class RequestCancelView(APIView):
    """POST /requests/{rq_id}/cancel/ - like CVAT's request cancel.

    Queued: it never runs. Started: it stops at its next progress step and is rolled back.
    Finished / failed: 409.
    """

    @extend_schema(request=None,
                   responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    def post(self, request, rq_id):
        cancelled, doc = rq.cancel_request(request.user.id, rq_id)
        if doc is None:
            return _error(404, "request_not_found", f"Không tìm thấy request {rq_id}.")
        if not cancelled:
            return _error(409, "not_cancellable", "Request đã kết thúc (finished/failed), không hủy được.")
        return Response(request_json(doc))


class JobDatasetExportView(APIView):
    """POST /jobs/{id}/dataset/export/?format=&save_images=&filename= -> 202 {rq_id} (only the job's images)."""

    @extend_schema(
        request=None,
        parameters=[
            OpenApiParameter("format", str, required=False),
            OpenApiParameter("save_images", bool, required=False),
            OpenApiParameter("filename", str, required=False),
        ],
        responses={200: OpenApiTypes.OBJECT, 202: OpenApiTypes.OBJECT, 405: OpenApiTypes.OBJECT},
    )
    def post(self, request, job_id):
        found = repo.job_for(request.user.id, job_id)
        if found is None:
            return _error(404, "job_not_found", f"Không tìm thấy job {job_id}.")
        job, task = found
        fmt = request.query_params.get("format") or FMT_LABEL_SPACE
        if fmt not in EXPORT_FORMATS:
            return _error(405, "format_not_available", f'Format "{fmt}" không được hỗ trợ để export.')
        save_images = request.query_params.get("save_images", "false").lower() in ("1", "true", "yes")
        default = f"{task['name']}-job-{job.get('seq', '')}-{fmt.split()[0].lower()}{'-images' if save_images else ''}"
        filename = _filename(request.query_params.get("filename", ""), _filename(default, "job"))
        if not filename.lower().endswith(".zip"):
            filename += ".zip"
        rq.purge_expired()
        doc = rq.enqueue_export(task, request.user.id, fmt, save_images, filename, job=job)
        # a finished export of the unchanged task is reused: 200 instead of 202 (nothing to wait for)
        return Response({"rq_id": doc["_id"], "reused": bool(doc.get("reused"))}, status=200 if doc.get("reused") else 202)
