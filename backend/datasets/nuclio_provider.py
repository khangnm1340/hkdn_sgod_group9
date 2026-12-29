"""Organization Auto-Label provider backed by the Nuclio models."""

from __future__ import annotations

from typing import Any

from datasets import repo
from lambda_ai.adapters import normalize_to_sample_json
from lambda_ai.client import NuclioClient

OCR_FUNCTION = "paddleocr-vietocr"
FACE_FUNCTION = "yolov8n-face"


def functions_for_task(task: dict[str, Any] | None) -> list[str]:
    """Pick Nuclio models from the task attribute kinds."""
    attributes = (task or {}).get("attributes") or {}
    kinds = {key for key in attributes if key in {"ocr", "face"}} if isinstance(attributes, dict) else set()
    if kinds == {"face"}:
        return [FACE_FUNCTION]
    if kinds == {"ocr"}:
        return [OCR_FUNCTION]
    return [OCR_FUNCTION, FACE_FUNCTION]


def predict(image_bytes: bytes, *, image_id, job_id, task_id) -> list[dict[str, Any]]:
    """Run the selected Nuclio models and return organization Auto-Label predictions."""
    del job_id
    image = repo.get_image(str(image_id))
    if image is None:
        raise ValueError(f"Image '{image_id}' not found.")
    task = repo.get_task(str(task_id))
    width = int(image.get("width") or 0)
    height = int(image.get("height") or 0)
    image_file_name = image.get("original_filename") or f"{image_id}.jpg"

    client = NuclioClient()
    predictions: list[dict[str, Any]] = []
    for function_id in functions_for_task(task):
        raw = client.invoke_function(function_id, image_bytes)
        normalized = normalize_to_sample_json(
            raw.get("annotations") or [],
            image_file_name,
            width,
            height,
        )
        for item in normalized:
            prediction = {
                "kind": item["kind"],
                "shape_type": item["shape"],
                "points": item["points"],
                "bbox": item["bbox"],
                "confidence": item["confidence"],
            }
            if item["kind"] == "ocr":
                prediction["transcription"] = item.get("transcription") or ""
            predictions.append(prediction)
    return predictions
