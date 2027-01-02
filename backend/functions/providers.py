"""Provider adapters for invoking 3rd-party AI, VLM, and LLM endpoints."""

from __future__ import annotations

import base64
import json
import re
from typing import Any


def _detect_provider(provider: str, url: str) -> str:
    p = (provider or "").strip().lower()
    u = (url or "").strip().lower()

    if "roboflow.com" in u or p == "roboflow":
        return "roboflow"
    if "anthropic.com" in u or p in {"anthropic", "claude"}:
        return "anthropic"
    if "aiplatform.googleapis.com" in u or p in {"vertex", "vertexai", "google-vertex"}:
        return "vertex"
    if "generativelanguage.googleapis.com" in u or ":generatecontent" in u or p in {"gemini", "google"}:
        return "gemini"
    if "bedrock-runtime" in u or p in {"bedrock", "aws", "amazon-bedrock"}:
        return "bedrock"
    if "openai.azure.com" in u or "services.ai.azure.com" in u or p in {"azure", "azure-ai"}:
        return "azure"
    if (
        "openai.com" in u
        or "openrouter.ai" in u
        or "/chat/completions" in u
        or p in {"openai", "openrouter", "meta", "llama", "qwen", "vlm", "llm"}
    ):
        return "openai_compat"
    return "binary"


def _default_model_for(provider: str, url: str) -> str:
    p = (provider or "").strip().lower()
    u = (url or "").strip().lower()
    if "openrouter.ai" in u or p == "openrouter":
        return "openai/gpt-4o-mini"
    if p in {"meta", "llama"}:
        return "meta-llama/llama-3.2-11b-vision-instruct"
    if p == "qwen":
        return "qwen/qwen2.5-vl-72b-instruct"
    if p in {"anthropic", "claude"}:
        return "claude-3-5-sonnet-latest"
    return "gpt-4o-mini"


def _build_vlm_prompt(kind: str, width: int, height: int) -> str:
    if kind == "face":
        return (
            "Detect all faces in this image. "
            "Use normalized 0..1000 coordinates with box_2d as [ymin, xmin, ymax, xmax]. "
            'Return ONLY valid JSON: {"annotations":[{"kind":"face","box_2d":[ymin,xmin,ymax,xmax],"transcription":null,"confidence":0.95}]}.'
        )
    return (
        "Detect text paragraphs/lines, whole tables (one box per table, NOT individual cells), and math formulas in this image. "
        "For each region, put its exact content in 'transcription': "
        "use LaTeX ($...$) for math formulas, Markdown table for tables, and plain text for Vietnamese/English. "
        "NEVER put 'ocr' or leave 'transcription' empty. "
        "Use normalized 0..1000 coordinates with box_2d as [ymin, xmin, ymax, xmax]. "
        'Return ONLY valid JSON with no markdown: '
        '{"annotations":[{"kind":"ocr","box_2d":[ymin,xmin,ymax,xmax],"transcription":"content","confidence":0.95}]}.'
    )


def build_provider_request(
    *,
    provider: str,
    url: str,
    api_key: str,
    kind: str,
    image_bytes: bytes,
    width: int,
    height: int,
    mime_type: str = "image/jpeg",
    model_name: str | None = None,
) -> tuple[str, dict[str, str], bytes]:
    """Build (target_url, headers, body_bytes) for any supported AI/VLM/LLM provider."""
    mode = _detect_provider(provider, url)
    b64_image = base64.b64encode(image_bytes).decode("ascii")
    prompt = _build_vlm_prompt(kind, width, height)
    model = (model_name or "").strip() or _default_model_for(provider, url)

    if mode == "roboflow":
        target_url = url
        if api_key and "api_key=" not in target_url:
            sep = "&" if "?" in target_url else "?"
            target_url = f"{target_url}{sep}api_key={api_key}"
        return target_url, {"Content-Type": "application/x-www-form-urlencoded"}, b64_image.encode("ascii")

    if mode == "anthropic":
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if api_key:
            headers["x-api-key"] = api_key
        body = {
            "model": model,
            "max_tokens": 1024,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": mime_type, "data": b64_image},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
        return url, headers, json.dumps(body).encode("utf-8")

    if mode in {"gemini", "vertex"}:
        target_url = url
        headers = {"Content-Type": "application/json"}
        if mode == "gemini" and api_key:
            headers["x-goog-api-key"] = api_key
        elif mode == "vertex" and api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": b64_image}},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
            },
        }
        return target_url, headers, json.dumps(body).encode("utf-8")

    if mode == "bedrock":
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        img_format = "png" if "png" in mime_type else "jpeg"
        body = {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"text": prompt},
                        {"image": {"format": img_format, "source": {"bytes": b64_image}}},
                    ],
                }
            ]
        }
        return url, headers, json.dumps(body).encode("utf-8")

    if mode in {"openai_compat", "azure"}:
        headers = {"Content-Type": "application/json"}
        if api_key:
            if mode == "azure":
                headers["api-key"] = api_key
            else:
                headers["Authorization"] = f"Bearer {api_key}"
        body = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64_image}"}},
                    ],
                }
            ],
            "max_tokens": 1024,
        }
        return url, headers, json.dumps(body).encode("utf-8")

    # Default: binary / Hugging Face / custom inference endpoint
    headers = {"Content-Type": "application/octet-stream"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return url, headers, image_bytes


def _extract_vlm_text(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None

    # OpenAI / OpenRouter / Azure / Llama / Qwen
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        msg = (choices[0] or {}).get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"]
            return "\n".join(p for p in parts if p)

    # Anthropic (Claude)
    content_blocks = payload.get("content")
    if isinstance(content_blocks, list) and content_blocks:
        texts = [b.get("text", "") for b in content_blocks if isinstance(b, dict) and b.get("type") == "text"]
        if texts:
            return "\n".join(texts)

    # Google Gemini / Vertex AI
    candidates = payload.get("candidates")
    if isinstance(candidates, list) and candidates:
        parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
        if texts:
            return "\n".join(texts)

    # Amazon Bedrock Converse
    output = payload.get("output")
    if isinstance(output, dict):
        msg_content = (output.get("message") or {}).get("content") or []
        texts = [c.get("text", "") for c in msg_content if isinstance(c, dict) and isinstance(c.get("text"), str)]
        if texts:
            return "\n".join(texts)

    return None


def _scale_normalized_points(items: list[dict[str, Any]], width: int, height: int) -> list[dict[str, Any]]:
    if width <= 0 or height <= 0:
        return items
    for item in items:
        if "transcription" not in item or item["transcription"] is None:
            alt = item.get("text")
            if alt is not None:
                item["transcription"] = str(alt)
        box_2d = item.pop("box_2d", None)
        if isinstance(box_2d, (list, tuple)) and len(box_2d) == 4:
            ymin, xmin, ymax, xmax = [float(v) for v in box_2d]
            item["shape"] = "rectangle"
            item["points"] = [
                [round(xmin * width / 1000.0, 2), round(ymin * height / 1000.0, 2)],
                [round(xmax * width / 1000.0, 2), round(ymax * height / 1000.0, 2)],
            ]
            continue
        pts = item.get("points")
        if not isinstance(pts, list):
            continue
        scaled = []
        for pt in pts:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                x = float(pt[0]) * width / 1000.0
                y = float(pt[1]) * height / 1000.0
                scaled.append([round(x, 2), round(y, 2)])
        if scaled:
            item["points"] = scaled
    return items


def is_vlm_provider(provider: str, url: str) -> bool:
    return _detect_provider(provider, url) in {"anthropic", "gemini", "vertex", "bedrock", "azure", "openai_compat"}


def _parse_json_from_text(text: str) -> Any | None:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        return None


def normalize_provider_response(
    payload: Any,
    default_kind: str,
    width: int = 1000,
    height: int = 1000,
) -> list[dict[str, Any]]:
    """Normalize responses from CV endpoints, Roboflow, Hugging Face, and VLM/LLM providers."""
    if isinstance(payload, dict) and isinstance(payload.get("annotations"), list):
        return payload["annotations"]

    if isinstance(payload, dict) and isinstance(payload.get("predictions"), list):
        items: list[dict[str, Any]] = []
        for pred in payload["predictions"]:
            if not isinstance(pred, dict):
                continue
            if all(k in pred for k in ("x", "y", "width", "height")):
                cx = float(pred["x"])
                cy = float(pred["y"])
                w = float(pred["width"])
                h = float(pred["height"])
                label = str(pred.get("class") or default_kind or "face").lower()
                kind = "face" if "face" in label or default_kind == "face" else "ocr"
                items.append(
                    {
                        "kind": kind,
                        "shape": "rectangle",
                        "points": [[cx - w / 2.0, cy - h / 2.0], [cx + w / 2.0, cy + h / 2.0]],
                        "confidence": float(pred.get("confidence", 1.0)),
                        "transcription": None if kind == "face" else str(pred.get("class", "")),
                    }
                )
        return items

    if isinstance(payload, list):
        items = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            box = entry.get("box")
            if isinstance(box, dict) and all(k in box for k in ("xmin", "ymin", "xmax", "ymax")):
                label = str(entry.get("label") or default_kind or "face").lower()
                kind = "face" if "face" in label or default_kind == "face" else "ocr"
                items.append(
                    {
                        "kind": kind,
                        "shape": "rectangle",
                        "points": [[float(box["xmin"]), float(box["ymin"])], [float(box["xmax"]), float(box["ymax"])]],
                        "confidence": float(entry.get("score", 1.0)),
                        "transcription": None if kind == "face" else str(entry.get("label", "")),
                    }
                )
        return items

    vlm_text = _extract_vlm_text(payload)
    if vlm_text is not None:
        parsed = _parse_json_from_text(vlm_text)
        if isinstance(parsed, dict) and isinstance(parsed.get("annotations"), list):
            return _scale_normalized_points(parsed["annotations"], width, height)
        if isinstance(parsed, list):
            return _scale_normalized_points(parsed, width, height)
        if vlm_text.strip():
            return [
                {
                    "kind": "ocr" if default_kind != "face" else "face",
                    "shape": "rectangle",
                    "points": [[0, 0], [max(1, width), max(1, height)]],
                    "transcription": None if default_kind == "face" else vlm_text.strip(),
                    "confidence": 1.0,
                }
            ]

    return []
