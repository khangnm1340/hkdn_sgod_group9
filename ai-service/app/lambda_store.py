"""In-memory lambda request queue (đủ cho demo / MVP, không cần Redis)."""

from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.schemas import AnnotationOut, LambdaRequestStatus


@dataclass
class LambdaJob:
    request_id: str
    function: str
    status: str = "queued"
    progress: float = 0.0
    message: str | None = None
    image_file_name: str | None = None
    annotations: list[AnnotationOut] = field(default_factory=list)
    annotation_document: dict[str, Any] | None = None
    pushed_to_backend: bool = False
    error: str | None = None
    cancel_requested: bool = False
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    image_bytes: bytes | None = None
    image_id: str | None = None
    auth_token: str | None = None
    push_to_backend: bool = False
    min_confidence: float = 0.3

    def to_status(self) -> LambdaRequestStatus:
        return LambdaRequestStatus(
            request_id=self.request_id,
            function=self.function,
            status=self.status,
            progress=self.progress,
            message=self.message,
            image_file_name=self.image_file_name,
            annotations=self.annotations,
            annotation_document=self.annotation_document,
            pushed_to_backend=self.pushed_to_backend,
            error=self.error,
        )


class LambdaStore:
    def __init__(self) -> None:
        self._jobs: dict[str, LambdaJob] = {}
        self._lock = threading.Lock()

    def create(self, function: str, **kwargs: Any) -> LambdaJob:
        request_id = str(uuid.uuid4())
        job = LambdaJob(request_id=request_id, function=function, **kwargs)
        with self._lock:
            self._jobs[request_id] = job
        return job

    def get(self, request_id: str) -> LambdaJob | None:
        with self._lock:
            return self._jobs.get(request_id)

    def cancel(self, request_id: str) -> LambdaJob | None:
        with self._lock:
            job = self._jobs.get(request_id)
            if job is None:
                return None
            if job.status in ("finished", "failed", "cancelled"):
                return job
            job.cancel_requested = True
            if job.status == "queued":
                job.status = "cancelled"
                job.message = "cancelled"
                job.progress = 1.0
            return job


STORE = LambdaStore()


async def run_job(job: LambdaJob) -> None:
    """Worker chạy EasyOCR cho một lambda request."""
    from app.backend_client import build_annotation_document, push_annotations
    from app.detectors import detect_text
    from app.image_util import decode_image

    if job.cancel_requested or job.status == "cancelled":
        job.status = "cancelled"
        job.message = "cancelled"
        return

    job.status = "running"
    job.progress = 0.1
    job.message = "decoding image"

    try:
        if not job.image_bytes:
            raise RuntimeError("No image bytes on job")
        image_bgr, width, height = decode_image(job.image_bytes)
        name = job.image_file_name or "image.jpg"
        job.progress = 0.3

        if job.cancel_requested:
            job.status = "cancelled"
            job.message = "cancelled"
            return

        if job.function != "easyocr":
            raise RuntimeError(f"Unknown function: {job.function} (only easyocr is supported)")

        job.message = "running EasyOCR"
        annotations = await asyncio.to_thread(
            detect_text,
            image_bgr,
            image_file_name=name,
            min_confidence=job.min_confidence,
        )

        job.progress = 0.85
        job.annotations = annotations
        job.annotation_document = build_annotation_document(
            image_file_name=name,
            width=width,
            height=height,
            annotations=annotations,
        )

        if job.push_to_backend and job.image_id:
            job.message = "pushing to backend"
            await push_annotations(
                image_id=job.image_id,
                annotations=annotations,
                auth_token=job.auth_token,
                replace=True,
            )
            job.pushed_to_backend = True

        job.status = "finished"
        job.progress = 1.0
        job.message = f"done ({len(annotations)} boxes)"
        job.image_bytes = None
    except Exception as exc:  # noqa: BLE001 — surface to client status
        job.status = "failed"
        job.error = str(exc)
        job.message = "failed"
        job.progress = 1.0
        job.image_bytes = None
