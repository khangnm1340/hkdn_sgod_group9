"""Nuclio function — LaTeX-OCR ONNX → LaTeX + annotation kind=ocr.

Input (một trong hai):
  1) JSON: {"image": "<base64>", "image_file_name": "formula.png"}
  2) Body = bytes ảnh thô; header X-Image-File-Name (optional)

Output JSON:
  {
    "image_file_name": "...",
    "latex": "\\\\frac{a}{b}",
    "count": 1,
    "annotations": [ AnnotationOut kind=ocr, transcription=latex, bbox full image ]
  }
"""

from __future__ import annotations

import base64
import io
import json
import uuid
from typing import Any

from PIL import Image


def _parse_event(event) -> tuple[bytes, str]:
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
                name = str(payload.get("image_file_name") or "formula.png")
                return data, name
        name = header("x-image-file-name") or "formula.png"
        return raw, name

    if isinstance(body, dict) and "image" in body:
        img_b64 = body["image"]
        if isinstance(img_b64, str) and img_b64.startswith("data:"):
            img_b64 = img_b64.split(",", 1)[-1]
        data = base64.b64decode(img_b64)
        name = str(body.get("image_file_name") or "formula.png")
        return data, name

    raise ValueError("Unsupported body; send JSON {image: base64} or raw image bytes")


def _annotation(
    *,
    image_file_name: str,
    latex: str,
    width: int,
    height: int,
) -> dict[str, Any]:
    w = float(width)
    h = float(height)
    return {
        "id": f"annotation-{uuid.uuid4().hex[:8]}",
        "image_file_name": image_file_name,
        "kind": "ocr",
        "shape_type": "rectangle",
        "points": [[0.0, 0.0], [w, h]],
        "bbox": [0.0, 0.0, w, h],
        "text_value": latex,
        "transcription": latex,
        "confidence": None,
        "attributes": {"source": "latex-ocr", "format": "latex"},
    }


def init_context(context):
    """Load LaTeX-OCR ONNX một lần / worker."""
    context.logger.info("Init LaTeX-OCR ONNX…")
    from latex_engine import LatexOcrOnnx

    model = LatexOcrOnnx()
    context.user_data.model = model
    context.logger.info(f"LaTeX-OCR ONNX ready providers={model.providers}")


def handler(context, event):
    try:
        data, name = _parse_event(event)
        image = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        return context.Response(
            body=json.dumps({"detail": str(exc)}),
            headers={},
            content_type="application/json",
            status_code=400,
        )

    model = context.user_data.model
    try:
        latex = str(model(image) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return context.Response(
            body=json.dumps({"detail": f"LaTeX-OCR failed: {exc}"}),
            headers={},
            content_type="application/json",
            status_code=500,
        )

    width, height = image.size
    annotations = (
        [_annotation(image_file_name=name, latex=latex, width=width, height=height)]
        if latex
        else []
    )
    payload = {
        "image_file_name": name,
        "latex": latex,
        "count": len(annotations),
        "annotations": annotations,
    }
    return context.Response(
        body=json.dumps(payload),
        headers={},
        content_type="application/json",
        status_code=200,
    )
