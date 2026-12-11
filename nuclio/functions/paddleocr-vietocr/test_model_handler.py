"""Unit tests for paddleocr-vietocr ModelHandler (no GPU / no model download required)."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from model_handler import ModelHandler, crop_text_region, sort_boxes_reading_order


def _make_png_bytes(width: int = 200, height: int = 100) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_sort_boxes_reading_order():
    box_bottom = [[10, 60], [80, 60], [80, 80], [10, 80]]
    box_top_right = [[100, 10], [180, 10], [180, 30], [100, 30]]
    box_top_left = [[10, 12], [80, 12], [80, 32], [10, 32]]

    ordered = sort_boxes_reading_order([box_bottom, box_top_right, box_top_left])
    assert ordered == [box_top_left, box_top_right, box_bottom]


def test_crop_text_region_clamps_to_image_bounds():
    img = Image.new("RGB", (100, 50), color=(0, 0, 0))
    box = [[0, 0], [99, 0], [99, 49], [0, 49]]
    crop, rect = crop_text_region(img, box, padding=4)
    assert crop.size == (100, 50)
    assert rect == [[0.0, 0.0], [99.0, 49.0]]


def test_model_handler_infer_with_mocks():
    detector = MagicMock()
    detector.ocr.return_value = [
        [
            [[100, 50], [180, 50], [180, 80], [100, 80]],
            [[10, 10], [90, 10], [90, 35], [10, 35]],
        ]
    ]
    recognizer = MagicMock()
    recognizer.predict.side_effect = [
        ("HÓA ĐƠN", 0.962),
        ("BÁN LẺ", 0.915),
    ]

    handler = ModelHandler(detector=detector, recognizer=recognizer, padding=3)
    out = handler.infer(_make_png_bytes(200, 100))

    assert len(out["annotations"]) == 2
    first = out["annotations"][0]
    assert first["kind"] == "ocr"
    assert first["shape"] == "rectangle"
    assert first["points"] == [[10.0, 10.0], [90.0, 35.0]]
    assert first["transcription"] == "HÓA ĐƠN"
    assert first["confidence"] == 0.962

    metrics = out["metrics"]
    assert metrics["inference_ms"] >= 0.0
    assert isinstance(metrics["ram_mb"], float)
    assert isinstance(metrics["vram_mb"], float)
