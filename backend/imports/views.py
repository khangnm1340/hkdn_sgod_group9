"""POST /imports/validate/, GET /imports/{id}/, POST /imports/{id}/confirm/.

Import batches are rows of the PostgreSQL table ``import_batches``; a validated ZIP
is staged in the storage folder at ``raw-images/staging/{batch_id}.zip`` until it
is confirmed or expires.
"""

import os
import posixpath
import tempfile
import zipfile
from datetime import timedelta

from django.conf import settings
from django.core.files import File
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from datasets.constants import BatchStatus
from datasets.repo import clean_labels
from store import objects
from store.db import as_uuid, new_id, now
from store.objects import delete_quietly, get_store

from .models import ImportBatch
from .services import analyze_archive, confirm_import

# Problems that mean "reject the upload outright" (HTTP 400, nothing staged),
# as opposed to content problems that produce a normal "failed" report.
FATAL_CODES = {
    "unsafe_path", "encrypted", "suspicious_ratio",
    "too_many_files", "too_large",
}


IMAGE_EXTS = (".jpg", ".jpeg", ".png")


class ImportValidateRequestSerializer(serializers.Serializer):
    dataset_name = serializers.CharField(max_length=150)
    file = serializers.FileField(required=False)
    files = serializers.ListField(child=serializers.FileField(), required=False)


class ImportConfirmRequestSerializer(serializers.Serializer):
    description = serializers.CharField(required=False, allow_blank=True)
    labels = serializers.ListField(child=serializers.DictField(), required=False)


def _zip_from_loose_files(files):
    """Pack multiple uploaded images (+ optional one .json) into a ZIP.

    Lets the "Create Task" dialog accept several images or a text/JSON file
    and feed them through exactly the same validation as a real ZIP.
    Returns (file, display_name) or raises ValueError with a user message.
    """
    # The caller reads this file before the request ends; it is deliberately
    # returned open so large loose uploads can spill to disk instead of RAM.
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)  # noqa: SIM115
    json_seen = False
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as zf:
        for f in files:
            base = posixpath.basename(f.name.replace("\\", "/"))
            ext = os.path.splitext(base)[1].lower()
            if ext in IMAGE_EXTS:
                zf.writestr(f"images/{base}", f.read())
            elif ext == ".json":
                if json_seen:
                    raise ValueError("Chỉ được chọn một tệp annotations .json.")
                json_seen = True
                zf.writestr("annotations.json", f.read())
            else:
                raise ValueError(f'Tệp "{base}" không được hỗ trợ: chỉ nhận ảnh JPG/PNG và một tệp JSON.')
    tmp.seek(0)
    annotation_file = next((f.name for f in files if os.path.splitext(f.name)[1].lower() == ".json"), None)
    display_base = annotation_file or files[0].name
    name = display_base if len(files) == 1 else f"{display_base} (+{len(files) - 1} tệp)"
    return File(tmp, name=name), name


def _error(status, code, message):
    return Response({"error": {"code": code, "message": message}}, status=status)


def purge_expired(user_id: int) -> None:
    """Delete staged archives that were never confirmed and have expired."""
    stale = ImportBatch.objects.filter(user_id=user_id, status=BatchStatus.VALIDATED, expires_at__lt=now())
    for batch in stale:
        if batch.staged_key:
            delete_quietly([batch.staged_key])
        batch.delete()


def _batch_doc(b: ImportBatch) -> dict:
    return {
        "_id": str(b.id), "user_id": b.user_id, "dataset_name": b.dataset_name,
        "original_filename": b.original_filename, "status": b.status, "report": b.report,
        "staged_key": b.staged_key, "dataset_id": str(b.dataset_id) if b.dataset_id else None,
        "created_at": b.created_at, "expires_at": b.expires_at, "confirmed_at": b.confirmed_at,
    }


def _payload(batch: dict) -> dict:
    report = batch.get("report") or {}
    return {
        "import_id": batch["_id"],
        "status": batch["status"],
        "batch_name": batch.get("original_filename", ""),
        "dataset_name": batch["dataset_name"],
        "summary": report.get("summary", {}),
        "errors": report.get("errors", []),
        "warnings": report.get("warnings", []),
        "expires_at": batch["expires_at"].isoformat().replace("+00:00", "Z"),
    }


def _own_batch(request, import_id) -> dict:
    pk = as_uuid(import_id)
    batch = ImportBatch.objects.filter(pk=pk, user_id=request.user.id).first() if pk else None
    if batch is None:
        raise Http404  # also hides other users' batches
    return _batch_doc(batch)


class ImportValidateView(APIView):
    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(request=ImportValidateRequestSerializer,
                   responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request):
        name = (request.data.get("dataset_name") or "").strip()
        if not name or len(name) > 150:
            return _error(400, "validation_error", "dataset_name là bắt buộc (tối đa 150 ký tự).")
        upload = request.FILES.get("file")
        loose = request.FILES.getlist("files")
        if upload is None and not loose:
            return _error(400, "validation_error", "Thiếu tệp tải lên (trường 'file' hoặc 'files').")
        if upload is not None:
            display_name, total = upload.name, upload.size
        else:
            total = sum(f.size for f in loose)
        if total > settings.IMPORT_MAX_ZIP_BYTES:
            return _error(400, "archive_too_large", "Dung lượng tải lên vượt giới hạn cho phép.")
        if upload is None:
            try:
                upload, display_name = _zip_from_loose_files(loose)
            except ValueError as exc:
                return _error(400, "unsupported_file", str(exc))

        purge_expired(request.user.id)
        try:
            with zipfile.ZipFile(upload) as zf:
                analysis = analyze_archive(zf)
        except zipfile.BadZipFile:
            return _error(400, "invalid_archive", "Tệp tải lên không phải ZIP hợp lệ.")

        fatal = [e for e in analysis.errors if e["code"] in FATAL_CODES]
        if fatal:
            return _error(400, fatal[0]["code"], f"ZIP bị từ chối, chưa lưu gì: {fatal[0]['message']}")

        batch_id = new_id()
        staged_key = None
        if analysis.ok:  # failed archives are not kept
            upload.seek(0)
            staged_key = objects.key("images", f"staging/{batch_id}.zip")
            get_store().put(staged_key, upload.read(), "application/zip")
        t = now()
        batch = ImportBatch.objects.create(
            id=batch_id,
            user_id=request.user.id,
            dataset_name=name,
            original_filename=display_name[:255],
            status=BatchStatus.VALIDATED if analysis.ok else BatchStatus.FAILED,
            report=analysis.report(),
            staged_key=staged_key,
            created_at=t,
            expires_at=t + timedelta(hours=settings.IMPORT_EXPIRY_HOURS),
        )
        return Response(_payload(_batch_doc(batch)), status=200)


class ImportDetailView(APIView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, import_id):
        return Response(_payload(_own_batch(request, import_id)))


class ImportConfirmView(APIView):
    @extend_schema(request=ImportConfirmRequestSerializer,
                   responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT})
    def post(self, request, import_id):
        batch = _own_batch(request, import_id)
        if batch["status"] == BatchStatus.IMPORTED:
            return _error(409, "already_imported", "Gói này đã được import.")
        if batch["status"] != BatchStatus.VALIDATED:
            return _error(400, "not_validated", "Chỉ có thể xác nhận gói đã validate thành công.")
        if batch["expires_at"] < now() or not batch.get("staged_key"):
            return _error(400, "import_expired", "Bản lưu tạm đã hết hạn. Hãy upload lại.")
        labels, problem = clean_labels(request.data.get("labels"))
        if problem:
            return _error(400, "validation_error", problem)
        try:
            description = str(request.data.get("description") or "")[:2000]
            dataset = confirm_import(batch, request.user.id, description, labels)
        except ValueError as exc:
            return _error(400, "invalid_archive", str(exc))
        return Response(
            {
                "dataset": {"id": dataset["_id"], "name": dataset["name"]},
                "image_count": repo.count_media(dataset["_id"]),
                "annotation_count": batch["report"]["summary"]["annotations_found"],
            },
            status=201,
        )
