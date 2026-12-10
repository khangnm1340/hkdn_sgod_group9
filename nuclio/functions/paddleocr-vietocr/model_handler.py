"""PaddleOCR (PP-OCRv4) + VietOCR (vgg_transformer) inference handler."""

from __future__ import annotations

import io
import os
import time
from typing import Any

from PIL import Image


def _get_ram_mb() -> float:
    try:
        import psutil

        rss = psutil.Process(os.getpid()).memory_info().rss
        return round(rss / (1024 * 1024), 2)
    except Exception:
        return 0.0


def _get_vram_mb() -> float:
    try:
        import torch

        if torch.cuda.is_available():
            return round(torch.cuda.memory_allocated() / (1024 * 1024), 2)
    except Exception:
        pass
    return 0.0


def sort_boxes_reading_order(boxes: list[list[list[float]]], y_tolerance: float = 12.0) -> list[list[list[float]]]:
    """Sort 4-point boxes top-to-bottom, then left-to-right within the same line."""
    if not boxes:
        return []

    def _key(box: list[list[float]]) -> tuple[float, float]:
        min_y = min(p[1] for p in box)
        min_x = min(p[0] for p in box)
        return (round(min_y / y_tolerance), min_x)

    return sorted(boxes, key=_key)


def crop_text_region(
    image: Image.Image,
    box: list[list[float]],
    padding: int = 3,
) -> tuple[Image.Image, list[list[float]]]:
    """Crop a 4-point text box with padding clamped to image bounds.

    Returns (pil_crop, [[x1, y1], [x2, y2]]).
    """
    width, height = image.size
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]

    x1 = max(0.0, min(xs) - padding)
    y1 = max(0.0, min(ys) - padding)
    x2 = min(float(width), max(xs) + padding)
    y2 = min(float(height), max(ys) + padding)

    # Ensure valid non-empty crop box
    if x2 <= x1:
        x2 = min(float(width), x1 + 1.0)
    if y2 <= y1:
        y2 = min(float(height), y1 + 1.0)

    crop = image.crop((int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))))
    rect_points = [[round(min(xs), 2), round(min(ys), 2)], [round(max(xs), 2), round(max(ys), 2)]]
    return crop, rect_points


class ModelHandler:
    """Wraps PaddleOCR detector and VietOCR recognizer for Vietnamese OCR."""

    def __init__(self, detector: Any = None, recognizer: Any = None, padding: int = 3) -> None:
        self.padding = padding
        self.detector = detector if detector is not None else self._build_detector()
        self.recognizer = recognizer if recognizer is not None else self._build_recognizer()

    @staticmethod
    def _build_detector() -> Any:
        from paddleocr import PaddleOCR

        return PaddleOCR(
            use_angle_cls=False,
            lang="vi",
            det=True,
            rec=False,
            cls=False,
            det_db_thresh=0.25,
            det_db_box_thresh=0.45,
            det_db_unclip_ratio=1.8,
            det_limit_side_len=1280,
            show_log=False,
        )

    @staticmethod
    def _build_recognizer() -> Any:
        from vietocr.tool.config import Cfg
        from vietocr.tool.predictor import Predictor

        config = Cfg.load_config_from_name("vgg_transformer")
        config["cnn"]["pretrained"] = True
        config["predictor"]["beamsearch"] = False
        try:
            import torch

            config["device"] = "cuda:0" if torch.cuda.is_available() else "cpu"
        except Exception:
            config["device"] = "cpu"
        return Predictor(config)

    def _detect_boxes(self, image: Image.Image) -> list[list[list[float]]]:
        try:
            import numpy as np

            img_input: Any = np.array(image)
        except ImportError:
            img_input = image
        raw = self.detector.ocr(img_input, det=True, rec=False, cls=False)
        if not raw or not raw[0]:
            return []
        return [
            [[float(pt[0]), float(pt[1])] for pt in box]
            for box in raw[0]
            if box and len(box) >= 4
        ]

    def infer(self, image_bytes: bytes) -> dict[str, Any]:
        """Run detection + recognition and return standardized annotations + metrics."""
        t0 = time.perf_counter()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        boxes = sort_boxes_reading_order(self._detect_boxes(image))

        annotations: list[dict[str, Any]] = []
        for box in boxes:
            crop, rect_points = crop_text_region(image, box, padding=self.padding)
            result = self.recognizer.predict(crop, return_prob=True)
            if isinstance(result, tuple):
                text, prob = result[0], float(result[1])
            else:
                text, prob = str(result), 1.0

            text = (text or "").strip()
            if not text:
                continue

            annotations.append(
                {
                    "kind": "ocr",
                    "shape": "rectangle",
                    "points": rect_points,
                    "transcription": text,
                    "confidence": round(max(0.0, min(1.0, prob)), 4),
                }
            )

        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "annotations": annotations,
            "metrics": {
                "inference_ms": inference_ms,
                "ram_mb": _get_ram_mb(),
                "vram_mb": _get_vram_mb(),
            },
        }
