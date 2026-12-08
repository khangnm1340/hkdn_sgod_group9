"""Đọc Task / Image / Annotation thành dict cho services.py và formats.py.

media       {_id, dataset_id, order, original_filename, width, height, mime_type, size_bytes, sha256, storage}
annotation  {_id, media_id, kind, label, x1, y1, x2, y2, transcription}

Annotation lưu ``points``: rectangle = [[x1, y1], [x2, y2]], polygon = nhiều điểm.
Các định dạng export chỉ có khung chữ nhật, nên polygon được xuất bằng khung bao (min / max).
"""

from __future__ import annotations

import mimetypes
import posixpath

from annotations.models import Annotation
from datasets.models import Image

from .constants import Kind


def media_doc(img: Image) -> dict:
    name = img.original_filename or posixpath.basename(img.relative_path) or str(img.id)
    return {
        "_id": str(img.id), "dataset_id": str(img.dataset_id), "order": img.ordinal,
        "original_filename": name, "width": img.width, "height": img.height,
        "mime_type": mimetypes.guess_type(name)[0] or "image/jpeg",
        "size_bytes": img.size, "sha256": img.checksum, "storage": img.relative_path,
    }


def media_list(task) -> list[dict]:
    """Ảnh của task theo ordinal."""
    return [media_doc(i) for i in Image.objects.filter(task=task).order_by("ordinal", "created_at", "id")]


def project_labels(dataset: dict) -> list[dict]:
    """Model hiện tại không lưu label riêng; label = kind (ocr / face)."""
    return [{"name": Kind.OCR, "shape": "rectangle", "color": "#d97706"},
            {"name": Kind.FACE, "shape": "rectangle", "color": "#2563eb"}]


def _bbox(points) -> tuple[float, float, float, float]:
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def annotations_for(media_ids) -> list[dict]:
    ids = list(media_ids)
    if not ids:
        return []
    out = []
    for a in Annotation.objects.filter(image_id__in=ids).order_by("created_at", "id"):
        if not a.points:
            continue
        x1, y1, x2, y2 = _bbox(a.points)
        out.append({
            "_id": str(a.id), "media_id": str(a.image_id), "kind": a.kind, "label": a.kind,
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "transcription": a.transcription if a.kind == Kind.OCR else None,
        })
    return out
