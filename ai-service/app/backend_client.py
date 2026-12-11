"""Gọi Django annotation backend để tải ảnh / ghi annotation."""

from __future__ import annotations

from typing import Any

import httpx

from app.config import get_settings
from app.schemas import AnnotationOut


class BackendError(RuntimeError):
    pass


def _headers(auth_token: str | None) -> dict[str, str]:
    settings = get_settings()
    token = (auth_token or settings.backend_auth_token or "").strip()
    headers = {"Accept": "application/json"}
    if token:
        if token.lower().startswith("bearer "):
            headers["Authorization"] = token
        else:
            headers["Authorization"] = f"Bearer {token}"
    return headers


async def download_image_bytes(
    *,
    image_id: str | None = None,
    image_url: str | None = None,
    auth_token: str | None = None,
) -> tuple[bytes, str]:
    """Tải bytes ảnh từ URL hoặc GET /api/v1/images/{id}/file/."""
    settings = get_settings()
    if image_url:
        url = image_url
    elif image_id:
        url = f"{settings.backend_base_url.rstrip('/')}/api/v1/images/{image_id}/file/"
    else:
        raise BackendError("Provide image_id or image_url")

    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=_headers(auth_token))
        if resp.status_code >= 400:
            raise BackendError(f"Download image failed ({resp.status_code}): {resp.text[:300]}")
        name = image_id or url.rsplit("/", 1)[-1] or "image.jpg"
        if "?" in name:
            name = name.split("?", 1)[0]
        return resp.content, name


async def push_annotations(
    *,
    image_id: str,
    annotations: list[AnnotationOut],
    auth_token: str | None = None,
    replace: bool = True,
) -> dict[str, Any]:
    """Ghi annotation lên backend.

    replace=True → PUT thay toàn bộ box trên ảnh.
    """
    settings = get_settings()
    base = settings.backend_base_url.rstrip("/")
    payload = {"annotations": [a.to_backend_write() for a in annotations]}
    url = f"{base}/api/v1/images/{image_id}/annotations/"

    async with httpx.AsyncClient(timeout=60.0) as client:
        if replace:
            resp = await client.put(url, json=payload, headers=_headers(auth_token))
        else:
            # POST từng box nếu không replace
            last: dict[str, Any] = {}
            for item in payload["annotations"]:
                resp = await client.post(url, json=item, headers=_headers(auth_token))
                if resp.status_code >= 400:
                    raise BackendError(f"POST annotation failed ({resp.status_code}): {resp.text[:300]}")
                last = resp.json()
            return last

        if resp.status_code >= 400:
            raise BackendError(f"PUT annotations failed ({resp.status_code}): {resp.text[:300]}")
        return resp.json()


def build_annotation_document(
    *,
    image_file_name: str,
    width: int,
    height: int,
    annotations: list[AnnotationOut],
) -> dict[str, Any]:
    """Document kiểu annotation-platform v1 + confidence."""
    return {
        "format": "annotation-platform",
        "version": 1,
        "images": [
            {
                "file_name": image_file_name,
                "width": width,
                "height": height,
            }
        ],
        "annotations": [a.model_dump() for a in annotations],
    }
