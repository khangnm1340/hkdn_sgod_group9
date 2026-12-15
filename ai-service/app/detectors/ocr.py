"""Nhận dạng chữ bằng EasyOCR."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from app.config import get_settings
from app.schemas import AnnotationOut

_READER: Any = None
_LOCK = threading.Lock()


def _reader():
    global _READER
    if _READER is not None:
        return _READER
    with _LOCK:
        if _READER is not None:
            return _READER
        import easyocr

        _READER = easyocr.Reader(get_settings().easyocr_lang_list, gpu=False)
        return _READER


def detect_text(
    image_bgr: np.ndarray,
    *,
    image_file_name: str,
    min_confidence: float = 0.3,
) -> list[AnnotationOut]:
    """Chạy EasyOCR; trả annotation kind=ocr."""
    reader = _reader()
    rgb = image_bgr[:, :, ::-1]
    results = reader.readtext(rgb)

    out: list[AnnotationOut] = []
    for bbox_pts, text, conf in results:
        conf_f = float(conf)
        if conf_f < min_confidence:
            continue
        xs = [float(p[0]) for p in bbox_pts]
        ys = [float(p[1]) for p in bbox_pts]
        out.append(
            AnnotationOut.from_xyxy(
                image_file_name=image_file_name,
                x1=min(xs),
                y1=min(ys),
                x2=max(xs),
                y2=max(ys),
                confidence=conf_f,
                text=str(text),
            )
        )
    return out
