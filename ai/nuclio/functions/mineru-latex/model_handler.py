from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any

import psutil
from PIL import Image, ImageOps
from mineru.parser import MinerUParser


def _get_process_vram_mb() -> float:
    """Đo VRAM tiến trình hiện tại đang dùng qua nvidia-smi (hỗ trợ cả ONNX WebGPU/Vulkan/CUDA)."""
    pid = str(os.getpid())
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,used_gpu_memory",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and parts[0] == pid:
                return round(float(parts[1]), 2)
    except Exception:
        pass
    return 0.0


class ModelHandler:
    """MinerU 4.5 Pipeline (tier='basic': Layout + Table + Formula LaTeX + OCR) chuẩn Label Space 1.0."""

    def __init__(self, tier: str = "basic") -> None:
        # tier="basic" dùng bộ pipeline model nhỏ (~400 MB) chạy qua ONNX Runtime / WebGPU,
        # vừa nhanh vừa nhẹ, không cần VLM nặng nhiều GB VRAM.
        self.parser = MinerUParser(
            tier=tier,  # type: ignore[arg-type]
            parse_mode="ocr",
            image_analysis=False,
        )

    def infer(
        self,
        image_bytes: bytes,
        file_name: str = "image.png",
        image_id: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()

        image = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
        w, h = image.size
        width_f, height_f = float(w), float(h)

        image_entry: dict[str, Any] = {
            "file_name": file_name,
            "width": int(w),
            "height": int(h),
        }
        if image_id is not None:
            image_entry["image_id"] = image_id

        suffix = Path(file_name).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg"}:
            suffix = ".png"

        # MinerUParser.parse nhận đường dẫn file trên ổ đĩa -> ghi tạm rồi xóa sạch sau khi đọc
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            image.save(tmp_path)

        try:
            parse_res = self.parser.parse(tmp_path)
            structured = parse_res.structured_content()
        finally:
            tmp_path.unlink(missing_ok=True)

        annotations: list[dict[str, Any]] = []
        anno_idx = 1

        pages = structured.get("pages") or []
        if pages:
            blocks = pages[0].get("blocks") or []
            for block in blocks:
                box = block.get("bbox")
                text = str(block.get("content") or "").strip()
                if not text or not box or len(box) < 4:
                    continue

                # MinerU 4.5 chuẩn hóa bbox trong khoảng [0.0, 1.0] -> nhân lại với width, height thật của ảnh
                nx1, ny1, nx2, ny2 = [float(v) for v in box[:4]]
                raw_x1 = nx1 * width_f
                raw_y1 = ny1 * height_f
                raw_x2 = nx2 * width_f
                raw_y2 = ny2 * height_f

                x1 = round(max(0.0, min(width_f, raw_x1)), 3)
                y1 = round(max(0.0, min(height_f, raw_y1)), 3)
                x2 = round(max(0.0, min(width_f, raw_x2)), 3)
                y2 = round(max(0.0, min(height_f, raw_y2)), 3)
                if x2 <= x1 or y2 <= y1:
                    continue

                bw = round(x2 - x1, 3)
                bh = round(y2 - y1, 3)
                if x1 + bw > width_f:
                    bw = round(width_f - x1, 3)
                if y1 + bh > height_f:
                    bh = round(height_f - y1, 3)
                if bw <= 0 or bh <= 0:
                    continue

                anno: dict[str, Any] = {
                    "id": f"annotation-{anno_idx:03d}",
                    "image_file_name": file_name,
                    "kind": "ocr",
                    "shape_type": "rectangle",
                    "points": [[x1, y1], [x2, y2]],
                    "bbox": [x1, y1, bw, bh],
                    "transcription": text,
                    "confidence": 1.0,
                }
                if image_id is not None:
                    anno["image_id"] = image_id

                annotations.append(anno)
                anno_idx += 1

        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        ram_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
        vram_mb = _get_process_vram_mb()

        return {
            "format": "annotation-platform",
            "version": 1,
            "images": [image_entry],
            "annotations": annotations,
            "metrics": {
                "inference_ms": inference_ms,
                "ram_mb": ram_mb,
                "vram_mb": vram_mb,
            },
        }
