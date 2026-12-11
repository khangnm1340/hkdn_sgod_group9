"""Text detection / recognition with EasyOCR."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from app.config import get_settings
from app.schemas import AnnotationOut, Kind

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

        langs = get_settings().easyocr_lang_list
        _READER = easyocr.Reader(langs, gpu=False)
        return _READER


def detect_text(
    image_bgr: np.ndarray,
    *,
    image_file_name: str,
    min_confidence: float = 0.3,
) -> list[AnnotationOut]:
    """Run EasyOCR; return OCR annotations in Label Space JSON shape."""
    reader = _reader()
    # EasyOCR expects RGB
    rgb = image_bgr[:, :, ::-1]
    results = reader.readtext(rgb)

    out: list[AnnotationOut] = []
    for bbox_pts, text, conf in results:
        conf_f = float(conf)
        if conf_f < min_confidence:
            continue
        xs = [float(p[0]) for p in bbox_pts]
        ys = [float(p[1]) for p in bbox_pts]
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        out.append(
            AnnotationOut.from_xyxy(
                image_file_name=image_file_name,
                kind=Kind.ocr,
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                confidence=conf_f,
                transcription=str(text),
            )
        )
    return out
