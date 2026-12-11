from __future__ import annotations

import cv2
import numpy as np


def decode_image(data: bytes) -> tuple[np.ndarray, int, int]:
    """Decode image bytes → BGR ndarray + (width, height)."""
    arr = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Cannot decode image (unsupported or corrupt file)")
    height, width = image.shape[:2]
    return image, int(width), int(height)
