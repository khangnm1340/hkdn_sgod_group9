"""Background requests for dataset import / export, modelled on CVAT's ``/api/requests``.

CVAT runs these as RQ jobs in Redis. Here a request is a row of the PostgreSQL
table ``requests`` (model :class:`imports.models.BackgroundRequest`) and the work
runs on a small thread pool inside the Django process (``REQUESTS_WORKERS``,
default 2). ``REQUESTS_SYNC=True`` runs the work inline, which the tests use.

Request (as a dict, see ``_doc``)::

    {_id: rq_id, owner_id, status: queued|started|finished|failed, progress: 0..1,
     message, operation: {type: "import:dataset"|"export:dataset", target: "project"|"job",
     project_id, job_id, format, save_images, filename},
     created_date, started_date, finished_date, expiry_date,
     staged_key?  (import: uploaded file), result_key? (export: ZIP),
     result_id?   (import: project id), report?  (import: validation report)}

Files (local storage folder, settings.STORAGE_DIR): an import is staged at
``raw-images/staging/{rq_id}.zip`` and deleted when the request ends; an
export is kept at ``exports/{rq_id}.zip`` until ``expiry_date``.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.conf import settings
from django.db import connections, transaction

from datasets import repo
from datasets.constants import Role
from store import objects
from store.db import as_uuid, new_id, now
from store.objects import delete_quietly, get_store

from . import services
from .models import BackgroundRequest

log = logging.getLogger(__name__)

QUEUED, STARTED, FINISHED, FAILED = "queued", "started", "finished", "failed"
IMPORT_DATASET, EXPORT_DATASET = "import:dataset", "export:dataset"

_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def _run_in_thread(fn, rq_id: str) -> None:
    try:
        fn(rq_id)
    finally:
        connections.close_all()  # this worker thread's own database connection


def _submit(fn, rq_id: str) -> None:
    global _pool
    if getattr(settings, "REQUESTS_SYNC", False):
        fn(rq_id)
        return
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=getattr(settings, "REQUESTS_WORKERS", 2),
                                       thread_name_prefix="label-space-rq")
    # start only once the request row is committed, so the worker can read it
    transaction.on_commit(lambda: _pool.submit(_run_in_thread, fn, rq_id))


def _expiry_hours() -> int:
    return getattr(settings, "REQUESTS_EXPIRY_HOURS", 24)


def _doc(r: BackgroundRequest) -> dict:
    return {
        "_id": str(r.id), "owner_id": r.owner_id, "status": r.status, "progress": r.progress,
        "message": r.message,
        "operation": {"type": r.op_type, "target": r.target, "project_id": str(r.project_id) if r.project_id else None,
                      "job_id": str(r.job_id) if r.job_id else None, "format": r.format,
                      "save_images": r.save_images, "filename": r.filename},
        "created_date": r.created_date, "started_date": r.started_date, "finished_date": r.finished_date,
        "expiry_date": r.expiry_date, "staged_key": r.staged_key, "result_key": r.result_key,
        "result_id": r.result_id, "report": r.report,
    }


def _update(rq_id: str, **fields) -> None:
    BackgroundRequest.objects.filter(pk=rq_id).update(**fields)


def _progress_setter(rq_id: str, lo: float, hi: float):
    """Map a 0..1 sub-step onto [lo, hi] and store it at most every 5 %."""
    last = [-1.0]

    def set_progress(frac: float) -> None:
        p = round(lo + (hi - lo) * max(0.0, min(1.0, frac)), 2)
        if p - last[0] >= 0.05 or frac >= 1:
            last[0] = p
            _update(rq_id, progress=p)

    return set_progress


def _new_request(owner_id: int, op: dict, rq_id: str | None = None, **extra) -> BackgroundRequest:
    t = now()
    return BackgroundRequest.objects.create(
        id=rq_id or new_id(), owner_id=owner_id, status=QUEUED, progress=0.0, message="",
        op_type=op["type"], target=op.get("target", "project"), project_id=op["project_id"],
        job_id=op.get("job_id"), format=op["format"], save_images=op.get("save_images"),
        filename=op.get("filename") or "", created_date=t, expiry_date=t + timedelta(hours=_expiry_hours()),
        **extra,
    )


def _get(rq_id: str) -> BackgroundRequest | None:
    pk = as_uuid(rq_id)
    return BackgroundRequest.objects.filter(pk=pk).first() if pk else None


def get_request(owner_id: int, rq_id: str) -> dict | None:
    pk = as_uuid(rq_id)
    r = BackgroundRequest.objects.filter(pk=pk, owner_id=owner_id).first() if pk else None
    return _doc(r) if r else None


def list_requests(owner_id: int, limit: int = 50) -> list[dict]:
    return [_doc(r) for r in BackgroundRequest.objects.filter(owner_id=owner_id).order_by("-created_date")[:limit]]


def purge_expired() -> None:
    """Drop finished/failed requests past their expiry date, and their files."""
    for r in BackgroundRequest.objects.filter(status__in=[FINISHED, FAILED], expiry_date__lt=now()):
        delete_quietly([k for k in (r.result_key, r.staged_key) if k])
        r.delete()


# ------------------------------------------------------------------ import


def enqueue_import(dataset: dict, owner_id: int, fmt: str, filename: str, data: bytes) -> dict:
    """Stage the upload in the storage folder, create the request and queue the work (HTTP 202)."""
    rq_id = new_id()
    staged_key = objects.key("images", f"staging/{rq_id}.zip")
    get_store().put(staged_key, data, "application/zip")
    op = {"type": IMPORT_DATASET, "target": "project", "project_id": dataset["_id"], "format": fmt,
          "filename": filename}
    try:
        r = _new_request(owner_id, op, rq_id=rq_id, staged_key=staged_key)
    except Exception:
        delete_quietly([staged_key])
        raise
    _submit(run_import, rq_id)
    return _doc(r)


def run_import(rq_id: str) -> None:
    r = _get(rq_id)
    if r is None or r.status != QUEUED:
        return
    _update(rq_id, status=STARTED, started_date=now(), progress=0.05, message="Đang kiểm tra dữ liệu…")
    staged_key = r.staged_key
    counts = {"images": 0, "annotations": 0}
    try:
        dataset = repo.get_dataset(r.project_id)
        if dataset is None:
            raise LookupError("Project không còn tồn tại.")
        with tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024) as fh:
            get_store().download(staged_key, fh)
            fh.seek(0)
            try:
                zf = zipfile.ZipFile(fh)
            except zipfile.BadZipFile:
                _fail(rq_id, "Tệp tải lên không phải ZIP hợp lệ.", None)
                return
            with zf:
                analysis = services.analyze_archive(zf, r.format)
                new_labels: list[str] = []
                if analysis.ok:
                    new_labels = services.check_labels(analysis, repo.project_labels(dataset))
                report = analysis.report()
                if not analysis.ok:
                    _fail(rq_id, f"Dữ liệu không hợp lệ: {analysis.errors_count} lỗi.", report)
                    return
                _update(rq_id, progress=0.3, message="Đang lưu ảnh vào thư mục storage…", report=report)
                counts = services.import_into_dataset(zf, analysis, dataset, r.owner_id, rq_id,
                                                      progress=_progress_setter(rq_id, 0.3, 0.95))
                if new_labels:  # project had no labels: take the file's (CVAT does the same)
                    repo.set_labels_if_empty(dataset["_id"], repo.labels_from_names(new_labels))
        _update(rq_id, status=FINISHED, progress=1.0, finished_date=now(), result_id=dataset["_id"],
                message=f"Đã import {counts['images']} ảnh, {counts['annotations']} annotations "
                        f"vào project \"{dataset['name']}\" (format {analysis.format}).")
    except Exception as exc:  # the request must always end, whatever happened
        log.exception("import request %s failed", rq_id)
        _fail(rq_id, f"Import thất bại: {exc}", None)
    finally:
        delete_quietly([staged_key])
        _update(rq_id, staged_key=None)


def _fail(rq_id: str, message: str, report: dict | None) -> None:
    fields = {"status": FAILED, "finished_date": now(), "message": message}
    if report is not None:
        fields["report"] = report
    _update(rq_id, **fields)


# ------------------------------------------------------------------ export


def enqueue_export(dataset: dict, owner_id: int, fmt: str, save_images: bool, filename: str,
                   job: dict | None = None) -> dict:
    """Queue an export of a project, or of one job's images when ``job`` is given.

    An identical export still running is reused (CVAT answers 409 with its rq_id).
    """
    job_id = job["_id"] if job else None
    running = BackgroundRequest.objects.filter(
        owner_id=owner_id, status__in=[QUEUED, STARTED], op_type=EXPORT_DATASET, project_id=dataset["_id"],
        job_id=job_id, format=fmt, save_images=save_images,
    ).first()
    if running is not None:
        return _doc(running)
    op = {"type": EXPORT_DATASET, "target": "job" if job else "project", "project_id": dataset["_id"],
          "job_id": job_id, "format": fmt, "save_images": save_images, "filename": filename}
    r = _new_request(owner_id, op)
    _submit(run_export, str(r.id))
    return _doc(r)


def run_export(rq_id: str) -> None:
    r = _get(rq_id)
    if r is None or r.status != QUEUED:
        return
    _update(rq_id, status=STARTED, started_date=now(), progress=0.05, message="Đang đóng gói dataset…")
    key = objects.key("exports", f"{rq_id}.zip")
    try:
        dataset = repo.get_dataset(r.project_id)
        if dataset is None:
            raise LookupError("Project không còn tồn tại.")
        job = None
        if r.job_id:
            job = repo.get_job(r.job_id)
            if job is None or job["dataset_id"] != dataset["_id"]:
                raise LookupError("Job không còn tồn tại.")
        try:
            fh = services.export_archive(dataset, r.format, bool(r.save_images),
                                         progress=_progress_setter(rq_id, 0.05, 0.9), job=job)
        except services.ExportTooLarge:
            _fail(rq_id, "Dataset vượt giới hạn dung lượng export (EXPORT_MAX_MB). "
                         "Bỏ chọn Save images hoặc chia nhỏ dataset.", None)
            return
        with fh:
            get_store().put(key, fh.read(), "application/zip")
        t = now()
        _update(rq_id, status=FINISHED, progress=1.0, finished_date=t, result_key=key,
                expiry_date=t + timedelta(hours=_expiry_hours()), message="Export hoàn tất.")
    except Exception as exc:
        log.exception("export request %s failed", rq_id)
        delete_quietly([key])
        _fail(rq_id, f"Export thất bại: {exc}", None)


def can_import(dataset: dict, user_id: int) -> bool:
    return repo.role_of(dataset, user_id) in (Role.OWNER, Role.ANNOTATOR)
