"""YOLOv8n-face inference handler for Nuclio."""

from __future__ import annotations

import io
import os
import time
from typing import Any

import psutil
import torch
from huggingface_hub import hf_hub_download
from PIL import Image, ImageOps
from ultralytics import YOLO


class ModelHandler:
    """Loads YOLOv8n-face weights once and runs face detection."""

    def __init__(self, conf_threshold: float = 0.25) -> None:
        self.conf_threshold = conf_threshold
        self.device = 0 if torch.cuda.is_available() else "cpu"
        model_path = hf_hub_download(
            repo_id="arnabdhar/YOLOv8-Face-Detection",
            filename="model.pt",
        )
        self.model = YOLO(model_path)

    def infer(self, image_bytes: bytes) -> dict[str, Any]:
        t0 = time.perf_counter()

        with Image.open(io.BytesIO(image_bytes)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            results = self.model.predict(
                im,
                conf=self.conf_threshold,
                device=self.device,
                verbose=False,
            )

        annotations: list[dict[str, Any]] = []
        if results:
            boxes = results[0].boxes
            if boxes is not None:
                xyxy_list = boxes.xyxy.tolist()
                conf_list = boxes.conf.tolist()
                for xyxy, conf in zip(xyxy_list, conf_list):
                    x1, y1, x2, y2 = [round(float(v), 3) for v in xyxy]
                    annotations.append(
                        {
                            "kind": "face",
                            "shape": "rectangle",
                            "points": [[x1, y1], [x2, y2]],
                            "confidence": round(float(conf), 4),
                        }
                    )

        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        ram_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
        vram_mb = (
            round(torch.cuda.max_memory_allocated(self.device) / (1024 * 1024), 2)
            if torch.cuda.is_available()
            else 0.0
        )

        return {
            "annotations": annotations,
            "metrics": {
                "inference_ms": inference_ms,
                "ram_mb": ram_mb,
                "vram_mb": vram_mb,
            },
        }
