"""Schemas OCR — khớp field annotation của backend (main).

Backend write dùng: kind, shape_type, points|bbox, text_value|transcription.
AI chỉ hỗ trợ kind=ocr, shape_type=rectangle.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class AnnotationOut(BaseModel):
    """Một annotation OCR — tên field giống backend AnnotationWrite/Read."""

    id: str = Field(default_factory=lambda: f"annotation-{uuid4().hex[:8]}")
    image_file_name: str
    kind: Literal["ocr"] = "ocr"
    shape_type: Literal["rectangle"] = "rectangle"
    points: list[list[float]]
    bbox: list[float] = Field(
        ...,
        description="[x, y, width, height] — giống backend",
        min_length=4,
        max_length=4,
    )
    text_value: str | None = None
    transcription: str | None = None
    confidence: float | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_xyxy(
        cls,
        *,
        image_file_name: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        confidence: float | None = None,
        text: str | None = None,
    ) -> AnnotationOut:
        x = round(float(x1), 2)
        y = round(float(y1), 2)
        w = round(float(x2 - x1), 2)
        h = round(float(y2 - y1), 2)
        conf = None if confidence is None else round(float(confidence), 3)
        value = "" if text is None else str(text)
        return cls(
            image_file_name=image_file_name,
            points=[[x, y], [round(x + w, 2), round(y + h, 2)]],
            bbox=[x, y, w, h],
            text_value=value,
            transcription=value,
            confidence=conf,
            attributes={"confidence": conf} if conf is not None else {},
        )


class DetectOcrResponse(BaseModel):
    image_file_name: str
    count: int
    annotations: list[AnnotationOut]


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    detectors: dict[str, str]
