import os
from pathlib import Path
import threading

import cv2
import numpy as np
from ultralytics import YOLO

# Dong bo voi dinh dang anh duoc ho tro tren Label Space Backend (imports/services.py)
IMAGE_EXTS = {".jpg", ".jpeg", ".png"}

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = Path(
    os.getenv("FACE_MODEL_PATH", str(BASE_DIR / "yolov8n-face.pt"))
)

# Gioi han an toan anh don le (theo Doc/Import-Export: <= 100MB, canh <= 20.000px)
MAX_IMAGE_BYTES = int(os.getenv("FACE_MAX_IMAGE_MB", "100")) * 1024 * 1024
MAX_IMAGE_SIDE = int(os.getenv("FACE_MAX_IMAGE_SIDE", "20000"))
FUNCTION_ID = "yolov8n-face"


class FaceDetector:
    """Quan ly model YOLOv8n-face (load 1 lan, thread-safe khi suy luan)."""

    def __init__(self, model_path: Path = DEFAULT_MODEL_PATH):
        if not model_path.exists():
            raise FileNotFoundError(f"Khong tim thay model: {model_path}")
        self.model_path = model_path
        self.model = YOLO(str(model_path))
        # Khoa suy luan de endpoint sync (1 anh) va worker ngam (ZIP) khong tranh chap model
        self._infer_lock = threading.Lock()

    def decode_image(self, image_bytes: bytes, file_name: str) -> np.ndarray:
        if not image_bytes:
            raise ValueError(f"File anh rong: {file_name}")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise ValueError(
                f"Anh '{file_name}' vuot gioi han dung luong ({MAX_IMAGE_BYTES // (1024 * 1024)} MB)"
            )

        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Khong doc duoc anh hop le: {file_name}")

        h, w = img.shape[:2]
        if w < 1 or h < 1:
            raise ValueError(f"Kich thuoc anh khong hop le: {file_name}")
        if max(w, h) > MAX_IMAGE_SIDE:
            raise ValueError(
                f"Anh '{file_name}' qua lon ({w}x{h}); toi da {MAX_IMAGE_SIDE}px moi canh"
            )
        return img

    def detect_bytes(
        self,
        image_bytes: bytes,
        file_name: str,
        conf_thres: float = 0.5,
        image_id: str | None = None,
    ) -> tuple[dict, list[dict]]:
        """Detect khuon mat tren 1 anh va tra ve (image_entry, annotations) chuan Label Space 1.0."""
        img = self.decode_image(image_bytes, file_name)
        h, w = img.shape[:2]

        image_entry: dict = {
            "file_name": file_name,
            "width": int(w),
            "height": int(h),
        }
        if image_id is not None:
            image_entry["image_id"] = image_id

        with self._infer_lock:
            results = self.model(img, conf=conf_thres, verbose=False)

        annotations: list[dict] = []
        width_f, height_f = float(w), float(h)
        anno_idx = 1

        for box in results[0].boxes:
            raw_x1, raw_y1, raw_x2, raw_y2 = [float(v) for v in box.xyxy[0].tolist()]

            # Clamp toa do vao [0, width] x [0, height] va lam tron 3 chu so thap phan
            # (khop voi datasets/repo.py r3() va annotations/geometry.py validate_shape())
            x1 = round(max(0.0, min(width_f, raw_x1)), 3)
            y1 = round(max(0.0, min(height_f, raw_y1)), 3)
            x2 = round(max(0.0, min(width_f, raw_x2)), 3)
            y2 = round(max(0.0, min(height_f, raw_y2)), 3)

            # Bo qua box suy bien (Django yeu cau x1 < x2 va y1 < y2 nghiem ngat)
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

            # Luu y quan trong: KHONG dua key "transcription" vao annotation kind="face"
            # vi imports/services.py cua Django se reject neu "transcription" in ann.
            anno: dict = {
                "id": f"annotation-{anno_idx:03d}",
                "image_file_name": file_name,
                "kind": "face",
                "shape_type": "rectangle",
                "points": [[x1, y1], [x2, y2]],
                "bbox": [x1, y1, bw, bh],
                "confidence": round(float(box.conf[0]), 3),
            }
            if image_id is not None:
                anno["image_id"] = image_id

            annotations.append(anno)
            anno_idx += 1

        return image_entry, annotations
