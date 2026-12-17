"""Chunked, resumable uploads for big dataset files, modelled on CVAT's TUS uploads.

CVAT sends dataset files with the TUS protocol (https://tus.io): the file goes in
chunks, so a 25 GB ZIP never has to fit in one HTTP request and a dropped
connection only costs the current chunk. Label Space implements the same core:

    POST  /api/v1/tasks/{id}/dataset/uploads/        create
          headers  Tus-Resumable: 1.0.0
                   Upload-Length: <file size in bytes>
                   Upload-Metadata: filename <base64 of the file name>
          -> 201  Location: /api/v1/uploads/{upload_id}/    body {id, offset: 0, length}

    PATCH /api/v1/uploads/{upload_id}/                  send the next chunk
          headers  Upload-Offset: <bytes already on the server>
                   Content-Type: application/offset+octet-stream
          body     the chunk (at most UPLOAD_CHUNK_MAX_MB)
          -> 204  Upload-Offset: <new offset>
          -> 409  when Upload-Offset differs from what the server has (resume from it)

    HEAD  /api/v1/uploads/{upload_id}/                  how much arrived (to resume)
    GET   /api/v1/uploads/{upload_id}/                  same, as JSON {id, offset, length, filename}
    DELETE /api/v1/uploads/{upload_id}/                 cancel

    POST  /api/v1/tasks/{id}/dataset/import/?format=…&upload_id=…   start the import (202 {rq_id})

The bytes go straight to ``raw-images/staging/uploads/{upload_id}.upload`` in the
storage folder; the database row (table ``uploads``) keeps owner, task,
expected length and expiry. The received size is the file size on disk.
"""

from __future__ import annotations

import base64
import binascii
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.http.request import UnreadablePostError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from organizations.access import manager_filter

from datasets import repo
from datasets.views import member_task
from store import objects
from store.db import as_uuid, now
from store.objects import delete_quietly, get_store

from .models import Upload

TUS_VERSION = "1.0.0"
ALLOWED_EXT = (".zip", ".jpg", ".jpeg", ".png")


class UploadCreateSerializer(serializers.Serializer):
    """The Tus protocol sends upload metadata in headers instead of a request body."""


class UploadPatchSerializer(serializers.Serializer):
    """The Tus protocol sends the file chunk as an octet-stream request body."""


def _error(status, code, message, **extra):
    resp = Response({"error": {"code": code, "message": message, **extra}}, status=status)
    resp["Tus-Resumable"] = TUS_VERSION
    return resp


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024 * 1024):.1f} GB" if n >= 1024 ** 3 else f"{n / (1024 * 1024):.0f} MB"


def upload_key(upload_id) -> str:
    return objects.key("images", f"staging/uploads/{upload_id}.upload")


def _filename(metadata: str) -> str:
    """``Upload-Metadata: filename <base64>, filetype <base64>`` -> the file name."""
    for part in (metadata or "").split(","):
        bits = part.strip().split(" ", 1)
        if len(bits) == 2 and bits[0] == "filename":
            try:
                return base64.b64decode(bits[1]).decode("utf-8")[:255]
            except (binascii.Error, UnicodeDecodeError):
                return ""
    return ""


def offset_of(up: Upload) -> int:
    return get_store().size(up.storage_key)


def upload_json(up: Upload) -> dict:
    return {"id": str(up.id), "filename": up.filename, "offset": offset_of(up), "length": up.length,
            "expires_at": up.expires_at.isoformat().replace("+00:00", "Z")}


def get_upload(user_id: int, upload_id) -> Upload | None:
    pk = as_uuid(upload_id)
    return Upload.objects.filter(manager_filter(user_id, "task__"), pk=pk, owner_id=user_id).first() if pk else None


def is_complete(up: Upload) -> bool:
    return offset_of(up) == up.length


def take_over(up: Upload) -> str:
    """The finished file now belongs to an import request: drop the row, keep the file."""
    key = up.storage_key
    Upload.objects.filter(pk=up.pk).delete()
    return key


def purge_expired_uploads() -> None:
    """Unfinished uploads past their expiry date (CVAT: TMP_FILE_OR_DIR_RETENTION_DAYS = 3)."""
    for up in Upload.objects.filter(expires_at__lt=now()):
        delete_quietly([up.storage_key])
        up.delete()


class UploadCreateView(APIView):
    """POST /tasks/{id}/dataset/uploads/ - start a chunked upload."""

    @extend_schema(
        request=None,
        parameters=[
            OpenApiParameter("Upload-Length", int, OpenApiParameter.HEADER, required=True),
            OpenApiParameter("Upload-Metadata", str, OpenApiParameter.HEADER, required=True),
            OpenApiParameter("Tus-Resumable", str, OpenApiParameter.HEADER, required=True),
        ],
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT,
                   403: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    def post(self, request, task_id):
        from .rq import can_import  # rq imports services; keep this module light

        task = member_task(request.user, task_id)
        if not can_import(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới được import dữ liệu.")
        # A dataset may only be loaded into an empty task. The service repeats
        # this check under a task row lock before inserting images.
        if repo.count_images(task["_id"]):
            return _error(409, "task_has_images",
                          "Task đã có ảnh, không thể import thêm ảnh mới.")
        try:
            length = int(request.headers.get("Upload-Length", ""))
        except ValueError:
            return _error(400, "validation_error", "Thiếu header Upload-Length (dung lượng file, byte).")
        filename = _filename(request.headers.get("Upload-Metadata", ""))
        if not filename.lower().endswith(ALLOWED_EXT):
            return _error(400, "unsupported_file", "Chỉ nhận 1 file .zip hoặc 1 ảnh JPG/PNG.")
        if length <= 0:
            return _error(400, "validation_error", "File rỗng.")
        if length > settings.IMPORT_MAX_ZIP_BYTES:
            return _error(413, "archive_too_large",
                          f"File {_mb(length)} vượt giới hạn {_mb(settings.IMPORT_MAX_ZIP_BYTES)} (IMPORT_MAX_ZIP_MB).")
        free = get_store().free_bytes()
        if free is not None and free < length:
            return _error(507, "insufficient_storage",
                          f"Ổ đĩa chứa thư mục storage chỉ còn {_mb(free)}, không đủ cho file {_mb(length)}.")
        purge_expired_uploads()
        t = now()
        up = Upload(task_id=task["_id"], owner_id=request.user.id, filename=filename, length=length,
                    created_at=t, updated_at=t, expires_at=t + timedelta(hours=settings.UPLOAD_EXPIRY_HOURS))
        up.storage_key = upload_key(up.id)
        up.save()
        resp = Response(upload_json(up), status=201)
        resp["Location"] = f"/api/v1/uploads/{up.id}/"
        resp["Tus-Resumable"] = TUS_VERSION
        return resp


class UploadDetailView(APIView):
    """HEAD/GET (offset), PATCH (append a chunk), DELETE (cancel) one upload."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def head(self, request, upload_id):
        up = get_upload(request.user.id, upload_id)
        if up is None:
            return HttpResponse(status=404)
        resp = HttpResponse(status=200)
        resp["Upload-Offset"] = str(offset_of(up))
        resp["Upload-Length"] = str(up.length)
        resp["Tus-Resumable"] = TUS_VERSION
        resp["Cache-Control"] = "no-store"
        return resp

    @extend_schema(responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, upload_id):
        up = get_upload(request.user.id, upload_id)
        if up is None:
            return _error(404, "upload_not_found", "Không tìm thấy upload (đã hết hạn hoặc đã import).")
        return Response(upload_json(up))

    @extend_schema(
        request=OpenApiTypes.BINARY,
        parameters=[
            OpenApiParameter("Upload-Offset", int, OpenApiParameter.HEADER, required=True),
            OpenApiParameter("Tus-Resumable", str, OpenApiParameter.HEADER, required=True),
        ],
        responses={204: None, 400: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    def patch(self, request, upload_id):
        if not (request.content_type or "").startswith("application/offset+octet-stream"):
            return _error(415, "unsupported_media_type", "Content-Type phải là application/offset+octet-stream.")
        try:
            client_offset = int(request.headers.get("Upload-Offset", ""))
        except ValueError:
            return _error(400, "validation_error", "Thiếu header Upload-Offset.")
        try:
            body_length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            body_length = 0
        if body_length > settings.UPLOAD_CHUNK_MAX_BYTES:
            return _error(413, "chunk_too_large",
                          f"Mỗi phần tối đa {_mb(settings.UPLOAD_CHUNK_MAX_BYTES)} (UPLOAD_CHUNK_MAX_MB).")
        pk = as_uuid(upload_id)
        with transaction.atomic():
            # one PATCH at a time per upload
            up = Upload.objects.select_for_update().filter(pk=pk, owner_id=request.user.id).first() if pk else None
            if up is None:
                return _error(404, "upload_not_found", "Không tìm thấy upload (đã hết hạn hoặc đã import).")
            # An upload may have been opened before another import completed.
            # Keep HEAD/GET/DELETE available, but stop accepting more bytes.
            if repo.count_images(up.task_id):
                return _error(409, "task_has_images",
                              "Task đã có ảnh, không thể tiếp tục upload dataset.")
            store = get_store()
            offset = store.size(up.storage_key)
            if client_offset != offset:
                resp = _error(409, "offset_mismatch", f"Server đã có {offset} byte; gửi tiếp từ đó.", offset=offset)
                resp["Upload-Offset"] = str(offset)
                return resp
            room = up.length - offset
            if body_length > room:
                return _error(400, "validation_error", "Phần gửi lên vượt quá Upload-Length của file.")
            try:
                store.append(up.storage_key, request.stream if body_length else _Empty(), body_length)
            except (UnreadablePostError, OSError):
                pass  # connection dropped: what arrived is kept, the client resumes from HEAD/GET
            t = now()
            Upload.objects.filter(pk=up.pk).update(
                updated_at=t, expires_at=t + timedelta(hours=settings.UPLOAD_EXPIRY_HOURS))
            new_offset = store.size(up.storage_key)
        resp = HttpResponse(status=204)
        resp["Upload-Offset"] = str(new_offset)
        resp["Tus-Resumable"] = TUS_VERSION
        return resp

    @extend_schema(responses={204: None})
    def delete(self, request, upload_id):
        up = get_upload(request.user.id, upload_id)
        if up is not None:
            delete_quietly([up.storage_key])
            up.delete()
        return Response(status=204)


class _Empty:
    @staticmethod
    def read(_n=-1) -> bytes:
        return b""
