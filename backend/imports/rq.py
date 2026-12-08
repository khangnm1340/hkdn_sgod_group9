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
``raw-images/staging/{rq_id}.zip`` (or, after a chunked upload, at
``raw-images/staging/uploads/{upload_id}.upload``) and deleted when the request
ends; an export is kept at ``exports/{rq_id}.zip`` until ``expiry_date``.
Like CVAT, a request running longer than REQUESTS_TIMEOUT_HOURS (4 h) fails.

Also like CVAT: a queued request can be cancelled; a started one stops at its next
progress step (the import is rolled back, nothing is half written). Work lost
because the backend restarted is marked failed at once (``fail_lost_on_restart``),
and an export of an unchanged project reuses the finished ZIP (``enqueue_export``).
"""

from __future__ import annotations

import logging
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.conf import settings
from django.db import connections, transaction

from datasets import repo
from store import objects
from store.db import as_uuid, new_id, now
from store.objects import delete_quietly, get_store

from . import services
from .models import BackgroundRequest

log = logging.getLogger(__name__)

QUEUED, STARTED, FINISHED, FAILED = "queued", "started", "finished", "failed"
IMPORT_DATASET, EXPORT_DATASET = "import:dataset", "export:dataset"

CANCELLED_MESSAGE = "Đã hủy theo yêu cầu."

_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()
# Requests run on this process's thread pool, so anything queued/started before the
# process began can never finish (the backend was restarted). Checked once, lazily.
_BOOT = now()
_boot_checked = False


class RequestCancelled(Exception):
    """The request was cancelled while it was running (raised at a progress step)."""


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


def _update_running(rq_id: str, **fields) -> None:
    """Update a started request; if it is no longer started (cancelled), stop the work."""
    if not BackgroundRequest.objects.filter(pk=rq_id, status=STARTED).update(**fields):
        raise RequestCancelled()


def _start(rq_id: str, message: str) -> bool:
    """queued -> started, atomically (a cancel between the two loses: nothing runs)."""
    return bool(BackgroundRequest.objects.filter(pk=rq_id, status=QUEUED).update(
        status=STARTED, started_date=now(), progress=0.05, message=message))


def _progress_setter(rq_id: str, lo: float, hi: float):
    """Map a 0..1 sub-step onto [lo, hi] and store it at most every 5 %.

    Each store is also the cancel check: a cancelled request raises RequestCancelled here.
    """
    last = [-1.0]

    def set_progress(frac: float) -> None:
        p = round(lo + (hi - lo) * max(0.0, min(1.0, frac)), 2)
        if p - last[0] >= 0.05 or frac >= 1:
            last[0] = p
            _update_running(rq_id, progress=p)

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
    fail_lost_on_restart()
    fail_stale()
    pk = as_uuid(rq_id)
    r = BackgroundRequest.objects.filter(pk=pk, owner_id=owner_id).first() if pk else None
    return _doc(r) if r else None


def list_requests(owner_id: int, limit: int = 50) -> list[dict]:
    fail_lost_on_restart()
    fail_stale()
    return [_doc(r) for r in BackgroundRequest.objects.filter(owner_id=owner_id).order_by("-created_date")[:limit]]


def fail_stale() -> None:
    """A request queued/started longer than REQUESTS_TIMEOUT_HOURS is marked failed.

    CVAT gives import/export jobs 4 hours. Here it also covers work lost when the
    backend was restarted (the thread pool lives in the Django process).
    """
    limit = now() - timedelta(hours=getattr(settings, "REQUESTS_TIMEOUT_HOURS", 4))
    for r in BackgroundRequest.objects.filter(status__in=[QUEUED, STARTED], created_date__lt=limit):
        _fail(str(r.id), f"Quá thời gian xử lý ({settings.REQUESTS_TIMEOUT_HOURS} giờ) hoặc backend đã khởi động "
                         "lại khi đang chạy. Hãy chạy lại.", None)
        delete_quietly([k for k in (r.staged_key,) if k])


def fail_lost_on_restart() -> None:
    """Once per process: queued/started requests created before it started are lost
    (their thread pool died with the old process) -> failed now, not after 4 hours.

    Assumes one backend process (``runserver``, or one gunicorn worker); set
    REQUESTS_FAIL_ON_RESTART=False when several processes share the database.
    """
    global _boot_checked
    if _boot_checked or getattr(settings, "REQUESTS_SYNC", False) \
            or not getattr(settings, "REQUESTS_FAIL_ON_RESTART", True):
        return
    _boot_checked = True
    for r in BackgroundRequest.objects.filter(status__in=[QUEUED, STARTED], created_date__lt=_BOOT):
        _fail(str(r.id), "Backend đã khởi động lại khi request đang chờ/chạy nên việc này bị dừng. Hãy chạy lại.",
              None)
        delete_quietly([k for k in (r.staged_key,) if k])
        _update(str(r.id), staged_key=None)


def cancel_request(owner_id: int, rq_id: str) -> tuple[bool, dict | None]:
    """Cancel a queued or started request of ``owner_id`` -> (cancelled?, request).

    Queued: it never runs (its staged file is deleted). Started: the worker stops at its
    next progress step and rolls back (an import writes nothing, an export keeps no ZIP).
    """
    pk = as_uuid(rq_id)
    r = BackgroundRequest.objects.filter(pk=pk, owner_id=owner_id).first() if pk else None
    if r is None:
        return False, None
    done = BackgroundRequest.objects.filter(pk=pk, status__in=[QUEUED, STARTED]).update(
        status=FAILED, finished_date=now(), message=CANCELLED_MESSAGE)
    if done and r.status == QUEUED and r.staged_key:
        delete_quietly([r.staged_key])
        _update(str(pk), staged_key=None)
    r.refresh_from_db()
    return bool(done), _doc(r)


def purge_expired() -> None:
    """Drop finished/failed requests past their expiry date, and their files; also stale work and
    unfinished chunked uploads past their expiry."""
    from .uploads import purge_expired_uploads

    fail_lost_on_restart()
    fail_stale()
    for r in BackgroundRequest.objects.filter(status__in=[FINISHED, FAILED], expiry_date__lt=now()):
        delete_quietly([k for k in (r.result_key, r.staged_key) if k])
        r.delete()
    purge_expired_uploads()


# ------------------------------------------------------------------ import


def enqueue_import(dataset: dict, owner_id: int, fmt: str, filename: str, data: bytes | None = None, *,
                   fileobj=None, staged_key: str | None = None) -> dict:
    """Create the request and queue the work (HTTP 202).

    The file is either already in the storage folder (``staged_key``: a finished chunked
    upload, taken over as is) or written there now from ``fileobj`` / ``data``.
    """
    rq_id = new_id()
    if staged_key is None:
        staged_key = objects.key("images", f"staging/{rq_id}.zip")
        if fileobj is not None:
            get_store().put_file(staged_key, fileobj, "application/zip")
        else:
            get_store().put(staged_key, data or b"", "application/zip")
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
    if r is None or not _start(rq_id, "Đang kiểm tra dữ liệu…"):
        return  # gone, already run, or cancelled while queued
    staged_key = r.staged_key
    counts = {"images": 0, "annotations": 0}
    try:
        dataset = repo.get_dataset(r.project_id)
        if dataset is None:
            raise LookupError("Task không còn tồn tại.")
        # read the staged file in place (seekable), no copy: it may be several GB
        with get_store().open(staged_key) as fh:
            try:
                zf = zipfile.ZipFile(fh)
            except zipfile.BadZipFile:
                _fail(rq_id, "Tệp tải lên không phải ZIP hợp lệ.", None)
                return
            with zf:
                analysis = services.analyze_archive(zf, r.format)
                _update_running(rq_id, progress=0.25)  # also the cancel check after the long validation
                new_labels: list[str] = []
                if analysis.ok:
                    services.remap_generic_labels(analysis, repo.project_labels(dataset))
                    new_labels = services.check_labels(analysis, repo.project_labels(dataset))
                report = analysis.report()
                if not analysis.ok:
                    _fail(rq_id, f"Dữ liệu không hợp lệ: {analysis.errors_count} lỗi.", report)
                    return
                _update_running(rq_id, progress=0.3, message="Đang lưu ảnh vào thư mục storage…", report=report)
                counts = services.import_into_dataset(zf, analysis, dataset, r.owner_id, rq_id,
                                                      progress=_progress_setter(rq_id, 0.3, 0.95))
                if new_labels:  # project had no labels: take the file's (CVAT does the same)
                    repo.set_labels_if_empty(dataset["_id"], repo.labels_from_names(new_labels))
        # the data is committed: report it as finished even if a cancel arrived just now
        _update(rq_id, status=FINISHED, progress=1.0, finished_date=now(), result_id=dataset["_id"],
                        message=f"Đã import {counts['images']} ảnh, {counts['annotations']} annotations "
                                f"vào task \"{dataset['name']}\" (format {analysis.format}).")
    except RequestCancelled:
        log.info("import request %s cancelled", rq_id)  # status/message already set by cancel_request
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
    # never overwrite a finished request or a cancel
    BackgroundRequest.objects.filter(pk=rq_id, status__in=[QUEUED, STARTED]).update(**fields)


# ------------------------------------------------------------------ export


def enqueue_export(dataset: dict, owner_id: int, fmt: str, save_images: bool, filename: str,
                   job: dict | None = None) -> dict:
    """Queue an export of a project, or of one job's images when ``job`` is given.

    Reused instead of redone (like CVAT's export cache):
      * an identical export still running (CVAT answers 409 with its rq_id);
      * an identical export already finished, when the project has not changed since
        (``datasets.updated_at``), no import into it is running, its ZIP is still in
        storage and has at least REUSE_MIN_HOURS left. The download name is updated.
    """
    job_id = job["_id"] if job else None
    same = BackgroundRequest.objects.filter(
        owner_id=owner_id, op_type=EXPORT_DATASET, project_id=dataset["_id"],
        job_id=job_id, format=fmt, save_images=save_images,
    )
    running = same.filter(status__in=[QUEUED, STARTED]).first()
    if running is not None:
        return _doc(running)
    reused = _reusable_export(same, dataset)
    if reused is not None:
        if filename and filename != reused.filename:
            _update(str(reused.id), filename=filename)
            reused.filename = filename
        return {**_doc(reused), "reused": True}
    op = {"type": EXPORT_DATASET, "target": "job" if job else "project", "project_id": dataset["_id"],
          "job_id": job_id, "format": fmt, "save_images": save_images, "filename": filename}
    r = _new_request(owner_id, op)
    _submit(run_export, str(r.id))
    return _doc(r)


REUSE_MIN_HOURS = 1


def _reusable_export(same, dataset: dict) -> BackgroundRequest | None:
    if not getattr(settings, "EXPORT_REUSE", True):
        return None
    if BackgroundRequest.objects.filter(op_type=IMPORT_DATASET, project_id=dataset["_id"],
                                        status__in=[QUEUED, STARTED]).exists():
        return None  # an import is about to change the project
    r = same.filter(status=FINISHED, finished_date__gte=dataset["updated_at"],
                    expiry_date__gt=now() + timedelta(hours=REUSE_MIN_HOURS)).order_by("-finished_date").first()
    if r is None or not r.result_key or get_store().size(r.result_key) == 0:
        return None
    return r


def run_export(rq_id: str) -> None:
    r = _get(rq_id)
    if r is None or not _start(rq_id, "Đang đóng gói dataset…"):
        return
    key = objects.key("exports", f"{rq_id}.zip")
    try:
        dataset = repo.get_dataset(r.project_id)
        if dataset is None:
            raise LookupError("Task không còn tồn tại.")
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
            _update_running(rq_id, progress=0.92)  # cancel check before writing the ZIP
            get_store().put_file(key, fh, "application/zip")  # streamed, never read whole into memory
        t = now()
        _update(rq_id, status=FINISHED, progress=1.0, finished_date=t, result_key=key,
                expiry_date=t + timedelta(hours=_expiry_hours()), message="Export hoàn tất.")
    except RequestCancelled:
        log.info("export request %s cancelled", rq_id)
        delete_quietly([key])
    except Exception as exc:
        log.exception("export request %s failed", rq_id)
        delete_quietly([key])
        _fail(rq_id, f"Export thất bại: {exc}", None)


def can_import(dataset: dict, user_id: int) -> bool:
    """Import into a whole project: its owner only (a job's assignee imports into the job)."""
    return repo.is_owner(dataset, user_id)
