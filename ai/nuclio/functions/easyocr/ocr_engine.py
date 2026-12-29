"""EasyOCR CRAFT + latin_g2 chạy bằng ONNX Runtime, không cần PyTorch."""

from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from craft_utils import adjustResultCoordinates, getDetBoxes
from imgproc import normalizeMeanVariance, resize_aspect_ratio

IMG_H = 64
MODEL_DIR = Path(os.environ.get("ONNX_MODEL_DIR", Path(__file__).resolve().parent / "models"))


def _prepend_nvidia_libs() -> None:
    """onnxruntime-gpu cần CUDA/cuDNN từ các gói pip nvidia-*."""
    try:
        import nvidia
    except ImportError:
        return
    lib_dirs = [str(path) for path in Path(nvidia.__file__).resolve().parent.glob("*/lib")]
    if not lib_dirs:
        return
    current = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = ":".join(lib_dirs + ([current] if current else []))


def onnx_providers() -> list[str]:
    _prepend_nvidia_libs()
    if hasattr(ort, "preload_dlls"):
        try:
            ort.preload_dlls()
        except Exception:
            pass
    want_gpu = os.environ.get("ONNX_GPU", "0").strip() in ("1", "true", "True", "yes")
    available = ort.get_available_providers()
    if want_gpu and "CUDAExecutionProvider" in available:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _session(path: Path) -> ort.InferenceSession:
    if not path.is_file():
        raise FileNotFoundError(f"Missing ONNX model: {path}")
    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(str(path), sess_options=opts, providers=onnx_providers())


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    x = x - np.max(x, axis=axis, keepdims=True)
    e = np.exp(x)
    return e / np.sum(e, axis=axis, keepdims=True)


def _custom_mean(values: np.ndarray) -> float:
    if values.size == 0:
        return 0.0
    return float(values.prod() ** (2.0 / np.sqrt(len(values))))


def group_text_box(
    polys,
    slope_ths=0.1,
    ycenter_ths=0.5,
    height_ths=0.5,
    width_ths=0.5,
    add_margin=0.1,
    sort_output=True,
):
    horizontal_list, free_list, combined_list, merged_list = [], [], [], []
    for poly in polys:
        slope_up = (poly[3] - poly[1]) / np.maximum(10, (poly[2] - poly[0]))
        slope_down = (poly[5] - poly[7]) / np.maximum(10, (poly[4] - poly[6]))
        if max(abs(slope_up), abs(slope_down)) < slope_ths:
            x_max = max([poly[0], poly[2], poly[4], poly[6]])
            x_min = min([poly[0], poly[2], poly[4], poly[6]])
            y_max = max([poly[1], poly[3], poly[5], poly[7]])
            y_min = min([poly[1], poly[3], poly[5], poly[7]])
            horizontal_list.append([x_min, x_max, y_min, y_max, 0.5 * (y_min + y_max), y_max - y_min])
        else:
            height = np.linalg.norm([poly[6] - poly[0], poly[7] - poly[1]])
            width = np.linalg.norm([poly[2] - poly[0], poly[3] - poly[1]])
            margin = int(1.44 * add_margin * min(width, height))
            theta13 = abs(np.arctan((poly[1] - poly[5]) / np.maximum(10, (poly[0] - poly[4]))))
            theta24 = abs(np.arctan((poly[3] - poly[7]) / np.maximum(10, (poly[2] - poly[6]))))
            free_list.append(
                [
                    [poly[0] - np.cos(theta13) * margin, poly[1] - np.sin(theta13) * margin],
                    [poly[2] + np.cos(theta24) * margin, poly[3] - np.sin(theta24) * margin],
                    [poly[4] + np.cos(theta13) * margin, poly[5] + np.sin(theta13) * margin],
                    [poly[6] - np.cos(theta24) * margin, poly[7] + np.sin(theta24) * margin],
                ]
            )
    if sort_output:
        horizontal_list = sorted(horizontal_list, key=lambda item: item[4])

    new_box = []
    for poly in horizontal_list:
        if not new_box:
            b_height = [poly[5]]
            b_ycenter = [poly[4]]
            new_box.append(poly)
        elif abs(np.mean(b_ycenter) - poly[4]) < ycenter_ths * np.mean(b_height):
            b_height.append(poly[5])
            b_ycenter.append(poly[4])
            new_box.append(poly)
        else:
            combined_list.append(new_box)
            new_box = [poly]
            b_height = [poly[5]]
            b_ycenter = [poly[4]]
    if new_box:
        combined_list.append(new_box)

    for boxes in combined_list:
        if len(boxes) == 1:
            box = boxes[0]
            margin = int(add_margin * min(box[1] - box[0], box[5]))
            merged_list.append([box[0] - margin, box[1] + margin, box[2] - margin, box[3] + margin])
            continue
        boxes = sorted(boxes, key=lambda item: item[0])
        merged_box, new_box = [], []
        for box in boxes:
            if not new_box:
                b_height = [box[5]]
                x_max = box[1]
                new_box.append(box)
            elif (abs(np.mean(b_height) - box[5]) < height_ths * np.mean(b_height)) and (
                (box[0] - x_max) < width_ths * (box[3] - box[2])
            ):
                b_height.append(box[5])
                x_max = box[1]
                new_box.append(box)
            else:
                merged_box.append(new_box)
                new_box = [box]
                b_height = [box[5]]
                x_max = box[1]
        if new_box:
            merged_box.append(new_box)
        for mbox in merged_box:
            if len(mbox) != 1:
                x_min = min(mbox, key=lambda x: x[0])[0]
                x_max = max(mbox, key=lambda x: x[1])[1]
                y_min = min(mbox, key=lambda x: x[2])[2]
                y_max = max(mbox, key=lambda x: x[3])[3]
                margin = int(add_margin * min(x_max - x_min, y_max - y_min))
                merged_list.append([x_min - margin, x_max + margin, y_min - margin, y_max + margin])
            else:
                box = mbox[0]
                margin = int(add_margin * min(box[1] - box[0], box[3] - box[2]))
                merged_list.append([box[0] - margin, box[1] + margin, box[2] - margin, box[3] + margin])
    return merged_list, free_list


def four_point_transform(image, rect):
    rect = np.array(rect, dtype="float32")
    tl, tr, br, bl = rect
    max_width = max(int(np.linalg.norm(br - bl)), int(np.linalg.norm(tr - tl)))
    max_height = max(int(np.linalg.norm(tr - br)), int(np.linalg.norm(tl - bl)))
    dst = np.array(
        [[0, 0], [max_width - 1, 0], [max_width - 1, max_height - 1], [0, max_height - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(image, matrix, (max_width, max_height))


def _resize_crop(img: np.ndarray, model_height: int = IMG_H) -> np.ndarray:
    height, width = img.shape[:2]
    ratio = width / max(height, 1)
    if ratio < 1.0:
        ratio = 1.0 / ratio
        return cv2.resize(img, (model_height, int(model_height * ratio)), interpolation=cv2.INTER_LANCZOS4)
    return cv2.resize(img, (int(model_height * ratio), model_height), interpolation=cv2.INTER_LANCZOS4)


def _normalize_pad(gray: np.ndarray, img_h: int, img_w: int) -> np.ndarray:
    image = Image.fromarray(gray).convert("L")
    w, h = image.size
    ratio = w / float(h)
    resized_w = img_w if math.ceil(img_h * ratio) > img_w else max(1, math.ceil(img_h * ratio))
    resized = image.resize((resized_w, img_h), Image.BICUBIC)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    padded = np.zeros((img_h, img_w), dtype=np.float32)
    padded[:, :resized_w] = arr
    if resized_w < img_w:
        padded[:, resized_w:] = arr[:, resized_w - 1 : resized_w]
    return padded[None, None, :, :]


class EasyOcrOnnx:
    def __init__(self, model_dir: Path | None = None):
        model_dir = Path(model_dir or MODEL_DIR)
        self.detector = _session(model_dir / "craft_mlt_25k.onnx")
        self.recognizer = _session(model_dir / "latin_g2.onnx")
        self.character = ["[blank]"] + list((model_dir / "latin_g2_characters.txt").read_text(encoding="utf-8"))
        self.lang_char = set((model_dir / "en_vi_lang_char.txt").read_text(encoding="utf-8"))
        # Chỉ lọc ký tự ngoài ngôn ngữ. Không được xóa class blank (index 0).
        self.ignore_idx = [
            i + 1 for i, char in enumerate(self.character[1:]) if char not in self.lang_char
        ]
        self.providers = self.detector.get_providers()

    def readtext(self, rgb: np.ndarray) -> list[tuple[list[list[float]], str, float]]:
        if rgb.ndim == 2:
            gray = rgb
            rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2RGB)
        else:
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        horizontal, free = self._detect(rgb)
        results: list[tuple[list[list[float]], str, float]] = []
        for box in horizontal:
            x_min, x_max, y_min, y_max = [int(v) for v in box]
            x_min, y_min = max(0, x_min), max(0, y_min)
            x_max, y_max = min(gray.shape[1], x_max), min(gray.shape[0], y_max)
            if x_max <= x_min or y_max <= y_min:
                continue
            crop = _resize_crop(gray[y_min:y_max, x_min:x_max])
            text, conf = self._recognize(crop)
            results.append(([[x_min, y_min], [x_max, y_min], [x_max, y_max], [x_min, y_max]], text, conf))
        for poly in free:
            crop = four_point_transform(gray, poly)
            if crop.size == 0:
                continue
            text, conf = self._recognize(_resize_crop(crop))
            results.append(([[float(p[0]), float(p[1])] for p in poly], text, conf))
        results.sort(key=lambda item: item[0][0][1])
        return results

    def _detect(self, rgb: np.ndarray) -> tuple[list, list]:
        resized, target_ratio, _ = resize_aspect_ratio(
            rgb, 2560, interpolation=cv2.INTER_LINEAR, mag_ratio=1.0
        )
        ratio = 1 / target_ratio
        tensor = np.transpose(normalizeMeanVariance(resized), (2, 0, 1))[None, ...].astype(np.float32)
        outputs = self.detector.run(None, {self.detector.get_inputs()[0].name: tensor})
        score = outputs[0][0]
        boxes, polys, _ = getDetBoxes(score[:, :, 0], score[:, :, 1], 0.7, 0.4, 0.4, False)
        boxes = adjustResultCoordinates(boxes, ratio, ratio)
        polys_out = []
        for box in boxes:
            poly = np.array(box).astype(np.int32).reshape((-1))
            polys_out.append(poly)
        horizontal, free = group_text_box(polys_out)
        horizontal = [b for b in horizontal if max(b[1] - b[0], b[3] - b[2]) > 20]
        free = [b for b in free if max(np.ptp([c[0] for c in b]), np.ptp([c[1] for c in b])) > 20]
        return horizontal, free

    def _recognize(self, gray_crop: np.ndarray) -> tuple[str, float]:
        img_w = max(IMG_H, gray_crop.shape[1] if gray_crop.shape[0] == IMG_H else int(IMG_H * gray_crop.shape[1] / max(gray_crop.shape[0], 1)))
        tensor = _normalize_pad(gray_crop, IMG_H, img_w)
        inputs = self.recognizer.get_inputs()
        feeds = {inputs[0].name: tensor}
        if len(inputs) > 1:
            feeds[inputs[1].name] = np.zeros((1, max(1, img_w // 10) + 1), dtype=np.int64)
        logits = self.recognizer.run(None, feeds)[0]
        probs = _softmax(logits, axis=2)
        probs[:, :, self.ignore_idx] = 0.0
        denom = np.clip(probs.sum(axis=2, keepdims=True), 1e-8, None)
        probs = probs / denom
        indices = probs.argmax(axis=2)[0]
        confs = probs.max(axis=2)[0]
        chars = []
        kept = []
        prev = None
        for idx, conf in zip(indices.tolist(), confs.tolist()):
            if idx != prev and idx != 0 and idx not in self.ignore_idx:
                chars.append(self.character[idx] if idx < len(self.character) else "")
                kept.append(conf)
            prev = idx
        text = "".join(chars)
        conf = _custom_mean(np.array(kept, dtype=np.float32)) if kept else 0.0
        return text, conf
