"""Nuclio HTTP entrypoint for mineru-latex."""

from __future__ import annotations

import base64
import json
from typing import Any

from model_handler import ModelHandler


def init_context(context: Any) -> None:
    """Load MinerU 4.5 ONNX pipeline once per worker."""
    context.logger.info("Initializing mineru-latex ModelHandler...")
    context.user_data.model = ModelHandler(tier="basic")
    context.logger.info("mineru-latex ModelHandler initialized.")


def handler(context: Any, event: Any) -> Any:
    """Handle HTTP inference request with raw image bytes or JSON base64."""
    body = event.body
    if isinstance(body, (bytes, bytearray)):
        try:
            payload = json.loads(body.decode("utf-8"))
            image_b64 = payload.get("image", "")
            image_bytes = base64.b64decode(image_b64)
        except Exception:
            image_bytes = bytes(body)
    elif isinstance(body, dict):
        image_bytes = base64.b64decode(body.get("image", ""))
    elif isinstance(body, str):
        try:
            payload = json.loads(body)
            image_bytes = base64.b64decode(payload.get("image", ""))
        except Exception:
            image_bytes = base64.b64decode(body)
    else:
        return context.Response(
            body=json.dumps({"error": "Unsupported request body"}),
            content_type="application/json",
            status_code=400,
        )

    result = context.user_data.model.infer(image_bytes)
    return context.Response(
        body=json.dumps(result, ensure_ascii=False),
        content_type="application/json",
        status_code=200,
    )