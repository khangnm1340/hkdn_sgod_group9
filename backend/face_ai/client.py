"""HTTP client for communicating with the YOLOv8n face AI service."""

from __future__ import annotations

import time
from typing import Any

import requests
from django.conf import settings


class FaceAIError(Exception):
    """Base error raised when the face AI service fails to process a request."""


class FaceAIUnavailableError(FaceAIError):
    """Raised when the face AI service is unreachable or times out."""


def _base_url() -> str:
    return getattr(settings, "FACE_AI_URL", "http://127.0.0.1:8001").rstrip("/")


def _timeout() -> int:
    return int(getattr(settings, "FACE_AI_TIMEOUT", 30))


def check_health() -> dict[str, Any]:
    """Query the face AI service /health endpoint."""
    url = f"{_base_url()}/health"
    try:
        resp = requests.get(url, timeout=5)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise FaceAIUnavailableError(f"Face AI service is unavailable: {exc}") from exc


def _submit_and_poll(
    file_bytes: bytes,
    filename: str,
    *,
    threshold: float = 0.5,
    job_id: str | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Submit an image or ZIP archive to ai_service and poll until finished."""
    base = _base_url()
    effective_timeout = int(timeout) if timeout is not None else _timeout()
    deadline = time.monotonic() + effective_timeout

    form_data: dict[str, str] = {"function": "yolov8n-face", "threshold": str(threshold)}
    if job_id:
        form_data["job_id"] = str(job_id)

    try:
        create_resp = requests.post(
            f"{base}/api/lambda/requests",
            data=form_data,
            files={"file": (filename, file_bytes)},
            timeout=min(effective_timeout, 60),
        )
        create_resp.raise_for_status()
        req_id = create_resp.json()["id"]
    except requests.RequestException as exc:
        raise FaceAIUnavailableError(f"Cannot submit request to Face AI service: {exc}") from exc

    status_url = f"{base}/api/lambda/requests/{req_id}"
    while time.monotonic() < deadline:
        try:
            poll_resp = requests.get(status_url, timeout=10)
            poll_resp.raise_for_status()
            payload = poll_resp.json()
        except requests.RequestException as exc:
            raise FaceAIUnavailableError(f"Lost connection to Face AI service: {exc}") from exc

        status = payload.get("status")
        if status == "finished":
            return payload
        if status in ("failed", "cancelled"):
            raise FaceAIError(payload.get("error") or payload.get("message") or "Face detection failed.")

        time.sleep(0.2)

    raise FaceAIUnavailableError(f"Face AI request timed out after {effective_timeout}s.")


def detect_faces(
    image_bytes: bytes,
    filename: str,
    threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """Send one image to ai_service and poll until face detection finishes."""
    payload = _submit_and_poll(image_bytes, filename, threshold=threshold)
    result = payload.get("result") or {}
    return list(result.get("annotations") or [])


def detect_faces_batch(
    zip_bytes: bytes,
    filename: str = "job_images.zip",
    *,
    threshold: float = 0.5,
    job_id: str | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Send a ZIP archive of job images to ai_service and return the finished payload."""
    effective_timeout = timeout if timeout is not None else max(_timeout(), 180)
    return _submit_and_poll(
        zip_bytes,
        filename,
        threshold=threshold,
        job_id=job_id,
        timeout=effective_timeout,
    )