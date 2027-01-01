from __future__ import annotations

import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Any

import numpy as np
import psutil
from PIL import Image, ImageOps
from mineru.parser import MinerUParser

_MATH_STRUCT_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt|binom|sum|int|iint|prod|lim)\b|\S\s*[_^]\s*\S"
)
_BAD_MFR_RE = re.compile(r"\\(?:phantom|overline)|^\\_$|^[_^]")
_WORD_RE = re.compile(r"[A-Za-zÀ-ỹ]{3,}")


def _cluster_line_positions(indices: np.ndarray, min_gap: int = 8) -> list[int]:
    """Gộp các pixel liên tiếp của cùng một đường kẻ bảng thành tọa độ tâm."""
    if indices.size == 0:
        return []
    groups: list[list[int]] = [[int(indices[0])]]
    for idx in indices[1:]:
        val = int(idx)
        if val - groups[-1][-1] <= min_gap:
            groups[-1].append(val)
        else:
            groups.append([val])
    return [int(round(sum(g) / len(g))) for g in groups]


def _detect_wired_grid(
    table_rgb: np.ndarray, num_rows: int, num_cols: int
) -> tuple[list[int], list[int]] | None:
    """Phát hiện tọa độ các đường kẻ ngang/dọc của bảng có viền (wired table)."""
    h, w = table_rgb.shape[:2]
    if h < 20 or w < 20:
        return None

    gray = table_rgb.mean(axis=2)
    dark = gray < 180.0

    h_idx = np.where(dark.mean(axis=1) > 0.55)[0]
    v_idx = np.where(dark.mean(axis=0) > 0.55)[0]

    h_lines = _cluster_line_positions(h_idx, min_gap=max(6, h // (num_rows * 6)))
    v_lines = _cluster_line_positions(v_idx, min_gap=max(6, w // (num_cols * 6)))

    if len(h_lines) == num_rows - 1:
        h_lines = [0, *h_lines, h - 1]
    if len(v_lines) == num_cols - 1:
        v_lines = [0, *v_lines, w - 1]

    if len(h_lines) != num_rows + 1 or len(v_lines) != num_cols + 1:
        return None
    return h_lines, v_lines


def _clean_cell_for_mfr(cell_rgb: np.ndarray) -> np.ndarray | None:
    """Cắt bỏ viền ô, chuẩn hóa nền màu (header) về trắng và crop sát nét chữ cho MFR."""
    ch, cw = cell_rgb.shape[:2]
    if ch < 12 or cw < 12:
        return None
    pad_y = max(4, min(14, ch // 10))
    pad_x = max(4, min(14, cw // 12))
    if ch - 2 * pad_y < 6 or cw - 2 * pad_x < 6:
        return None

    inner = cell_rgb[pad_y : ch - pad_y, pad_x : cw - pad_x]
    gray = inner.mean(axis=2)
    bg = float(np.percentile(gray, 90))
    if bg < 30.0:
        return None

    norm = np.clip((gray / bg) * 255.0, 0.0, 255.0).astype(np.uint8)
    mask = norm < 200
    if not mask.any():
        return None

    ys, xs = np.where(mask)
    margin = 8
    y0 = max(0, int(ys.min()) - margin)
    y1 = min(norm.shape[0], int(ys.max()) + margin + 1)
    x0 = max(0, int(xs.min()) - margin)
    x1 = min(norm.shape[1], int(xs.max()) + margin + 1)
    tight = norm[y0:y1, x0:x1]

    out = np.full((tight.shape[0] + 24, tight.shape[1] + 24, 3), 255, dtype=np.uint8)
    out[12:-12, 12:-12] = np.stack([tight, tight, tight], axis=-1)
    return out


def _refine_markdown_table_with_mfr(
    image_rgb: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    md_text: str,
) -> str:
    """Đọc lại các ô bảng ngắn bị OCR chữ thường bỏ sót phân số bằng PP-FormulaNet ONNX."""
    lines = [ln.strip() for ln in md_text.splitlines() if ln.strip()]
    if len(lines) < 3:
        return md_text
    if "|" not in lines[0] or not re.fullmatch(r"\|?[\s:-]+(?:\|[\s:-]+)+\|?", lines[1]):
        return md_text

    def split_row(line: str) -> list[str]:
        return [c.strip() for c in line.strip("|").split("|")]

    grid: list[list[str]] = [split_row(lines[0])]
    num_cols = len(grid[0])
    for ln in lines[2:]:
        if "|" not in ln:
            return md_text
        row = split_row(ln)
        if len(row) != num_cols:
            return md_text
        grid.append(row)

    num_rows = len(grid)
    table_crop = image_rgb[y1:y2, x1:x2]
    detected = _detect_wired_grid(table_crop, num_rows, num_cols)
    if detected is None:
        return md_text
    h_lines, v_lines = detected

    candidates: list[tuple[int, int, np.ndarray]] = []
    for r in range(num_rows):
        for c in range(num_cols):
            cell_text = grid[r][c]
            if not cell_text or "$" in cell_text or len(cell_text) < 2 or len(cell_text) > 14:
                continue
            if _WORD_RE.search(cell_text):
                continue
            cell_img = table_crop[h_lines[r] : h_lines[r + 1], v_lines[c] : v_lines[c + 1]]
            cleaned = _clean_cell_for_mfr(cell_img)
            if cleaned is not None:
                candidates.append((r, c, cleaned))

    if not candidates:
        return md_text

    try:
        from mineru.model.runtime.hybrid import HybridLocalModelContextSingleton

        mfr = HybridLocalModelContextSingleton().get_model().get_mfr_model()
        crops = [item[2] for item in candidates]
        preds = mfr._infer_batch(crops, batch_size=8)
    except Exception:
        return md_text

    changed = False
    for (r, c, _), raw_latex in zip(candidates, preds):
        latex = str(raw_latex or "").strip()
        if not latex or _BAD_MFR_RE.search(latex):
            continue
        if _MATH_STRUCT_RE.search(latex):
            grid[r][c] = f"${latex}$"
            changed = True

    if not changed:
        return md_text

    rebuilt = ["| " + " | ".join(grid[0]) + " |", lines[1]]
    for row in grid[1:]:
        rebuilt.append("| " + " | ".join(row) + " |")
    return "\n".join(rebuilt)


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
        image_rgb = np.array(image)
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

                if "|" in text and "\n" in text:
                    text = _refine_markdown_table_with_mfr(
                        image_rgb,
                        int(round(x1)),
                        int(round(y1)),
                        int(round(x2)),
                        int(round(y2)),
                        text,
                    )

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
