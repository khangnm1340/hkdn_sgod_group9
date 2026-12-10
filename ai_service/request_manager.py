from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re
import threading
import time
import uuid
import zipfile

from face_service import FaceDetector, IMAGE_EXTS, MAX_IMAGE_BYTES

# Gioi han an toan cho file ZIP va bo nho request (tham chieu Doc/Import-Export)
MAX_ZIP_FILES = int(os.getenv("FACE_MAX_ZIP_FILES", "100000"))
MAX_COMPRESSION_RATIO = int(os.getenv("FACE_MAX_ZIP_RATIO", "200"))
MAX_TOTAL_UNCOMPRESSED_BYTES = (
    int(os.getenv("FACE_MAX_TOTAL_UNCOMPRESSED_MB", "2048")) * 1024 * 1024
)
REQUEST_TTL_SECONDS = int(os.getenv("FACE_REQUEST_TTL_SECONDS", "3600"))
MAX_STORED_REQUESTS = int(os.getenv("FACE_MAX_STORED_REQUESTS", "200"))

_JUNK_RE = re.compile(
    r"(^|/)(__MACOSX/|\.DS_Store$|Thumbs\.db$|desktop\.ini$)",
    re.IGNORECASE,
)
_INTERNAL_KEYS = {"cancel_requested", "_finished_ts"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_unsafe_zip_path(name: str) -> bool:
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        return True
    if len(name) > 1 and name[1] == ":":
        return True
    return any(part == ".." for part in name.split("/"))


def _wrapper_prefix(names: list[str]) -> str:
    """Bo thu muc boc ngoai duy nhat (giong imports/services.py _wrapper_prefix cua Django)."""
    if not names or any("/" not in n for n in names):
        return ""
    tops = {n.split("/", 1)[0] for n in names}
    return f"{tops.pop()}/" if len(tops) == 1 else ""


def _read_zip_member_bounded(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int
) -> bytes:
    """Doc gioi han dung luong that cua entry trong ZIP de chong zip bomb."""
    if (
        info.compress_size
        and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
    ):
        raise ValueError(
            f"Ti le nen bat thuong o '{info.filename}' (nghi ngo zip bomb)"
        )
    with zf.open(info) as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise ValueError(
            f"Anh '{info.filename}' vuot gioi han dung luong ({limit // (1024 * 1024)} MB)"
        )
    return data


class LambdaRequestManager:
    def __init__(self, detector: FaceDetector):
        self.detector = detector
        # max_workers=1 de cac batch request chay tuan tu, khong chiem dung qua nhieu RAM/VRAM
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="face-rq")
        self.requests: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _public_snapshot_locked(self, req: dict) -> dict:
        snap = {k: copy.deepcopy(v) for k, v in req.items() if k not in _INTERNAL_KEYS}
        snap["cancellable"] = snap["status"] in ("queued", "started")
        return snap

    def _cleanup_locked(self) -> None:
        """Don dep cac request da ket thuc qua han hoac vuot so luong luu tru toi da."""
        now_mono = time.monotonic()
        expired_ids = [
            rid
            for rid, r in self.requests.items()
            if r.get("_finished_ts") is not None
            and (now_mono - r["_finished_ts"]) > REQUEST_TTL_SECONDS
        ]
        for rid in expired_ids:
            self.requests.pop(rid, None)

        if len(self.requests) > MAX_STORED_REQUESTS:
            finished = sorted(
                (
                    (r["_finished_ts"], rid)
                    for rid, r in self.requests.items()
                    if r.get("_finished_ts") is not None
                ),
                key=lambda item: item[0],
            )
            excess = len(self.requests) - MAX_STORED_REQUESTS
            for _, rid in finished[:excess]:
                self.requests.pop(rid, None)

    def get_request(self, req_id: str) -> dict | None:
        with self._lock:
            self._cleanup_locked()
            req = self.requests.get(req_id)
            if req is None:
                return None
            return self._public_snapshot_locked(req)

    def list_requests(
        self,
        job_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        with self._lock:
            self._cleanup_locked()
            items = list(self.requests.values())
            if job_id is not None:
                items = [r for r in items if r.get("job_id") == job_id]
            if status is not None:
                items = [r for r in items if r.get("status") == status]
            items.sort(key=lambda r: r["created_at"], reverse=True)
            return [self._public_snapshot_locked(r) for r in items[: max(1, limit)]]

    def cancel_request(self, req_id: str) -> dict | None:
        with self._lock:
            req = self.requests.get(req_id)
            if req is None:
                return None

            if req["status"] == "queued":
                req["cancel_requested"] = True
                req["status"] = "cancelled"
                req["message"] = "Da huy theo yeu cau."
                req["ended_at"] = _now_iso()
                req["_finished_ts"] = time.monotonic()
            elif req["status"] == "started":
                req["cancel_requested"] = True
                req["message"] = "Dang dung theo yeu cau..."

            return self._public_snapshot_locked(req)

    def create_request(
        self,
        function_id: str,
        raw_bytes: bytes,
        file_name: str,
        threshold: float = 0.5,
        job_id: str | None = None,
        task_id: str | None = None,
    ) -> dict:
        req_id = str(uuid.uuid4())
        record = {
            "id": req_id,
            "function": function_id,
            "task_id": task_id,
            "job_id": job_id,
            "file_name": file_name,
            "threshold": threshold,
            "status": "queued",
            "progress": 0,
            "progress_ratio": 0.0,
            "processed_images": 0,
            "skipped_images": 0,
            "total_images": 0,
            "message": "Dang xep hang xu ly.",
            "created_at": _now_iso(),
            "started_at": None,
            "ended_at": None,
            "error": None,
            "result": None,
            "cancel_requested": False,
            "_finished_ts": None,
        }
        with self._lock:
            self._cleanup_locked()
            self.requests[req_id] = record
            snapshot = self._public_snapshot_locked(record)

        self.executor.submit(
            self._run_worker, req_id, raw_bytes, file_name, threshold
        )
        return snapshot

    def _is_cancelled(self, req_id: str) -> bool:
        with self._lock:
            req = self.requests.get(req_id)
            if req is None:
                return True
            if req["cancel_requested"]:
                if req["status"] != "cancelled":
                    req["status"] = "cancelled"
                    req["message"] = "Da huy theo yeu cau."
                    req["ended_at"] = _now_iso()
                    req["_finished_ts"] = time.monotonic()
                return True
            return False

    def _run_worker(
        self,
        req_id: str,
        raw_bytes: bytes,
        file_name: str,
        threshold: float,
    ) -> None:
        with self._lock:
            req = self.requests.get(req_id)
            if req is None:
                return
            if req["cancel_requested"] or req["status"] != "queued":
                req["status"] = "cancelled"
                req["message"] = "Da huy theo yeu cau."
                req["ended_at"] = req["ended_at"] or _now_iso()
                req["_finished_ts"] = req["_finished_ts"] or time.monotonic()
                return
            req["status"] = "started"
            req["started_at"] = _now_iso()
            req["message"] = "Dang phan tich anh..."

        try:
            is_zip = file_name.lower().endswith(".zip")
            image_entries: list[dict] = []
            all_annotations: list[dict] = []
            anno_counter = 1
            skipped_images = 0

            if is_zip:
                try:
                    zf_ctx = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
                except zipfile.BadZipFile:
                    raise ValueError("File .zip khong hop le hoac bi hong")

                with zf_ctx as zf:
                    infos = zf.infolist()
                    if len(infos) > MAX_ZIP_FILES:
                        raise ValueError(
                            f"File .zip co {len(infos)} muc, vuot gioi han {MAX_ZIP_FILES}"
                        )

                    valid_files: list[zipfile.ZipInfo] = []
                    for info in sorted(infos, key=lambda x: x.filename):
                        if _is_unsafe_zip_path(info.filename):
                            raise ValueError(
                                f"Duong dan khong an toan trong .zip: '{info.filename}'"
                            )
                        if info.is_dir() or _JUNK_RE.search(info.filename):
                            continue
                        if info.flag_bits & 0x1:
                            raise ValueError(
                                f"File '{info.filename}' trong .zip duoc ma hoa, khong ho tro"
                            )
                        valid_files.append(info)

                    prefix = _wrapper_prefix([i.filename for i in valid_files])
                    image_infos = [
                        (i.filename[len(prefix) :], i)
                        for i in valid_files
                        if Path(i.filename).suffix.lower() in IMAGE_EXTS
                    ]
                    if not image_infos:
                        raise ValueError(
                            "Khong tim thay anh JPG/PNG hop le nao ben trong file .zip"
                        )

                    total_items = len(image_infos)
                    with self._lock:
                        self.requests[req_id]["total_images"] = total_items

                    total_uncompressed = 0
                    # Doc tung anh mot ngay trong vong lap de khong bung toan bo ZIP ra RAM cung luc
                    for idx, (logical_name, info) in enumerate(image_infos, start=1):
                        if self._is_cancelled(req_id):
                            return

                        try:
                            img_bytes = _read_zip_member_bounded(
                                zf, info, MAX_IMAGE_BYTES
                            )
                            total_uncompressed += len(img_bytes)
                            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                                raise RuntimeError(
                                    "Tong dung luong giai nen vuot gioi han cho phep"
                                )
                            entry, annos = self.detector.detect_bytes(
                                image_bytes=img_bytes,
                                file_name=logical_name,
                                conf_thres=threshold,
                            )
                            image_entries.append(entry)
                            for anno in annos:
                                anno["id"] = f"annotation-{anno_counter:03d}"
                                all_annotations.append(anno)
                                anno_counter += 1
                        except RuntimeError as exc:
                            raise ValueError(str(exc)) from exc
                        except ValueError:
                            skipped_images += 1

                        pct = int(idx * 100 / total_items)
                        ratio = round(idx / total_items, 4)
                        with self._lock:
                            req = self.requests[req_id]
                            req["processed_images"] = idx
                            req["skipped_images"] = skipped_images
                            req["progress"] = pct
                            req["progress_ratio"] = ratio
            else:
                ext = Path(file_name).suffix.lower()
                if ext not in IMAGE_EXTS:
                    raise ValueError(
                        f"Dinh dang file '{file_name}' khong duoc ho tro (chi nhan .jpg, .jpeg, .png hoac .zip)"
                    )
                with self._lock:
                    self.requests[req_id]["total_images"] = 1

                if self._is_cancelled(req_id):
                    return

                entry, annos = self.detector.detect_bytes(
                    image_bytes=raw_bytes,
                    file_name=file_name,
                    conf_thres=threshold,
                )
                image_entries.append(entry)
                for anno in annos:
                    anno["id"] = f"annotation-{anno_counter:03d}"
                    all_annotations.append(anno)
                    anno_counter += 1

                with self._lock:
                    req = self.requests[req_id]
                    req["processed_images"] = 1
                    req["progress"] = 100
                    req["progress_ratio"] = 1.0

            if not image_entries:
                raise ValueError("Khong doc duoc anh JPG/PNG hop le nao")

            if self._is_cancelled(req_id):
                return

            result_payload = {
                "format": "annotation-platform",
                "version": 1,
                "images": image_entries,
                "annotations": all_annotations,
            }
            with self._lock:
                req = self.requests[req_id]
                if req["cancel_requested"]:
                    req["status"] = "cancelled"
                    req["message"] = "Da huy theo yeu cau."
                    req["ended_at"] = _now_iso()
                    req["_finished_ts"] = time.monotonic()
                    return
                req["result"] = result_payload
                req["progress"] = 100
                req["progress_ratio"] = 1.0
                req["status"] = "finished"
                req["message"] = (
                    f"Hoan tat: {len(image_entries)} anh, {len(all_annotations)} khuon mat."
                )
                req["ended_at"] = _now_iso()
                req["_finished_ts"] = time.monotonic()

        except Exception as exc:
            with self._lock:
                req = self.requests.get(req_id)
                if req is not None:
                    req["status"] = "failed"
                    req["error"] = str(exc)
                    req["message"] = str(exc)
                    req["ended_at"] = _now_iso()
                    req["_finished_ts"] = time.monotonic()
