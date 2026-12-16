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


def detect_faces(
    image_bytes: bytes,
    filename: str,
    threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """Send one image to ai_service and poll until face detection finishes."""
    base = _base_url()
    timeout = _timeout()
    deadline = time.monotonic() + timeout

    try:
        create_resp = requests.post(
            f"{base}/api/lambda/requests",
            data={"function": "yolov8n-face", "threshold": str(threshold)},
            files={"file": (filename, image_bytes)},
            timeout=min(timeout, 15),
        )
        create_resp.raise_for_status()
        req_id = create_resp.json()["id"]
    except requests.RequestException as exc:
        raise FaceAIUnavailableError(f"Cannot submit request to Face AI service: {exc}") from exc

    status_url = f"{base}/api/lambda/requests/{req_id}"
    while time.monotonic() < deadline:
        try:
            poll_resp = requests.get(status_url, timeout=5)
            poll_resp.raise_for_status()
            payload = poll_resp.json()
        except requests.RequestException as exc:
            raise FaceAIUnavailableError(f"Lost connection to Face AI service: {exc}") from exc

        status = payload.get("status")
        if status == "finished":
            result = payload.get("result") or {}
            return list(result.get("annotations") or [])
        if status in ("failed", "cancelled"):
            raise FaceAIError(payload.get("error") or payload.get("message") or "Face detection failed.")

        time.sleep(0.2)

    raise FaceAIUnavailableError(f"Face AI request timed out after {timeout}s.")