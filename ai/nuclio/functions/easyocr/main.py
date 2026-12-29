"""Nuclio function — EasyOCR ONNX → annotation JSON (khớp ai-service / backend).

Input (một trong hai):
  1) JSON: {"image": "<base64>", "image_file_name": "a.png", "min_confidence": 0.3}
  2) Body = bytes ảnh thô; header X-Image-File-Name, X-Min-Confidence (optional)

Output JSON:
  { "image_file_name", "count", "annotations": [ AnnotationOut... ] }
"""

from __future__ import annotations

import base64
import io
import json
import os
import uuid
from typing import Any

import numpy as np
from PIL import Image


def _langs() -> list[str]:
    raw = os.environ.get("EASYOCR_LANGS", "en,vi")
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    return parts or ["en"]


def _annotation_from_xyxy(
    *,
    image_file_name: str,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    confidence: float | None,
    text: str,
) -> dict[str, Any]:
    x = round(float(x1), 2)
    y = round(float(y1), 2)
    w = round(float(x2 - x1), 2)
    h = round(float(y2 - y1), 2)
    conf = None if confidence is None else round(float(confidence), 3)
    return {
        "id": f"annotation-{uuid.uuid4().hex[:8]}",
        "image_file_name": image_file_name,
        "kind": "ocr",
        "shape_type": "rectangle",
        "points": [[x, y], [round(x + w, 2), round(y + h, 2)]],
        "bbox": [x, y, w, h],
        "text_value": text,
        "transcription": text,
        "confidence": conf,
        "attributes": {"confidence": conf} if conf is not None else {},
    }


def _decode_image_rgb(data: bytes) -> np.ndarray:
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Cannot decode image: {exc}") from exc
    return np.asarray(img)


def _parse_event(event) -> tuple[bytes, str, float]:
    """Trả (image_bytes, file_name, min_confidence)."""
    headers = getattr(event, "headers", None) or {}

    def header(name: str) -> str | None:
        for k, v in headers.items():
            if str(k).lower() == name.lower():
                return v if isinstance(v, str) else str(v)
        return None

    body = event.body
    content_type = (header("content-type") or "").lower()

    if body is None:
        raise ValueError("Empty body")

    if isinstance(body, (bytes, bytearray)):
        raw = bytes(body)
        if "json" in content_type or (raw[:1] in (b"{", b"[")):
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = None
            if isinstance(payload, dict) and "image" in payload:
                img_b64 = payload["image"]
                if isinstance(img_b64, str) and img_b64.startswith("data:"):
                    img_b64 = img_b64.split(",", 1)[-1]
                data = base64.b64decode(img_b64)
                name = str(payload.get("image_file_name") or "upload.jpg")
                min_conf = float(payload.get("min_confidence", 0.3))
                return data, name, min_conf
        name = header("x-image-file-name") or "upload.jpg"
        min_conf = float(header("x-min-confidence") or 0.3)
        return raw, name, min_conf

    if isinstance(body, dict) and "image" in body:
        img_b64 = body["image"]
        if isinstance(img_b64, str) and img_b64.startswith("data:"):
            img_b64 = img_b64.split(",", 1)[-1]
        data = base64.b64decode(img_b64)
        name = str(body.get("image_file_name") or "upload.jpg")
        min_conf = float(body.get("min_confidence", 0.3))
        return data, name, min_conf

    raise ValueError("Unsupported body; send JSON {image: base64} or raw image bytes")


def init_context(context):
    """Load EasyOCR ONNX một lần / worker."""
    context.logger.info("Init EasyOCR ONNX…")
    from ocr_engine import EasyOcrOnnx

    langs = _langs()
    reader = EasyOcrOnnx()
    context.user_data.reader = reader
    context.user_data.langs = langs
    context.logger.info(
        f"EasyOCR ONNX ready langs={langs} providers={reader.providers}"
    )


def handler(context, event):
    try:
        data, name, min_confidence = _parse_event(event)
        rgb = _decode_image_rgb(data)
    except Exception as exc:  # noqa: BLE001
        return context.Response(
            body=json.dumps({"detail": str(exc)}),
            headers={},
            content_type="application/json",
            status_code=400,
        )

    reader = context.user_data.reader
    results = reader.readtext(rgb)

    annotations: list[dict[str, Any]] = []
    for bbox_pts, text, conf in results:
        conf_f = float(conf)
        if conf_f < min_confidence:
            continue
        xs = [float(p[0]) for p in bbox_pts]
        ys = [float(p[1]) for p in bbox_pts]
        annotations.append(
            _annotation_from_xyxy(
                image_file_name=name,
                x1=min(xs),
                y1=min(ys),
                x2=max(xs),
                y2=max(ys),
                confidence=conf_f,
                text=str(text),
            )
        )

    payload = {
        "image_file_name": name,
        "count": len(annotations),
        "annotations": annotations,
    }
    return context.Response(
        body=json.dumps(payload),
        headers={},
        content_type="application/json",
        status_code=200,
    )
