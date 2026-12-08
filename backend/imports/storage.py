"""Đọc / ghi file ảnh qua Django ``default_storage`` (thư mục MEDIA_ROOT).

``Image.relative_path`` là key của file; tasks/views.py (ImageFileView) cũng mở file bằng key này.
"""

from __future__ import annotations

import logging

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

log = logging.getLogger(__name__)


def key_of(ref) -> str:
    """Key trong storage của một ảnh (ở đây chính là ``Image.relative_path``)."""
    return ref if isinstance(ref, str) else str(ref.get("path", ""))


class _DefaultStorage:
    def get(self, key: str) -> bytes:
        with default_storage.open(key, "rb") as fh:
            return fh.read()

    def put(self, key: str, data: bytes) -> str:
        """Ghi file; trả về key thật (storage có thể đổi tên nếu trùng)."""
        return default_storage.save(key, ContentFile(data))


def get_store() -> _DefaultStorage:
    return _DefaultStorage()


def delete_quietly(keys) -> None:
    """Xóa các file vừa ghi khi import thất bại; lỗi xóa chỉ ghi log."""
    for k in keys:
        try:
            default_storage.delete(k)
        except Exception:
            log.warning("could not delete %s", k, exc_info=True)
