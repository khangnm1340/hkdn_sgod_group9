"""Schemas matching Label Space annotation JSON (OCR)."""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class Kind(str, Enum):
    ocr = "ocr"


class Shape(str, Enum):
    rectangle = "rectangle"
    polygon = "polygon"


class AnnotationOut(BaseModel):
    """Annotation JSON khớp format backend / client."""

    id: str = Field(default_factory=lambda: f"annotation-{uuid4().hex[:8]}")
    image_file_name: str
    kind: Kind = Kind.ocr
    shape: Shape = Shape.rectangle
    points: list[list[float]]
    bbox: list[float] = Field(
        ...,
        description="[x, y, width, height] — top-left + size",
        min_length=4,
        max_length=4,
    )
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
        transcription: str | None = None,
        annotation_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        kind: Kind = Kind.ocr,
    ) -> AnnotationOut:
        x = round(float(x1), 2)
        y = round(float(y1), 2)
        w = round(float(x2 - x1), 2)
        h = round(float(y2 - y1), 2)
        conf = None if confidence is None else round(float(confidence), 3)
        return cls(
            id=annotation_id or f"annotation-{uuid4().hex[:8]}",
            image_file_name=image_file_name,
            kind=kind,
            shape=Shape.rectangle,
            points=[[x, y], [round(x + w, 2), round(y + h, 2)]],
            bbox=[x, y, w, h],
            transcription=transcription,
            confidence=conf,
            attributes=attributes or {},
        )

    def to_backend_write(self) -> dict[str, Any]:
        """Payload cho PUT /api/v1/images/{id}/annotations/ của Django backend."""
        return {
            "kind": Kind.ocr.value,
            "shape_type": self.shape.value,
            "points": self.points,
            "bbox": self.bbox,
            "transcription": self.transcription or "",
            "text_value": self.transcription or "",
            "attributes": {
                **self.attributes,
                **({"confidence": self.confidence} if self.confidence is not None else {}),
            },
        }


class DetectOcrResponse(BaseModel):
    image_file_name: str
    count: int
    annotations: list[AnnotationOut]


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    backend_base_url: str
    detectors: dict[str, str]


class LambdaFunctionInfo(BaseModel):
    id: str
    name: str
    description: str
    kind: str
    supports_upload: bool = True
    supports_backend_image: bool = True


class LambdaRequestCreate(BaseModel):
    """Tạo job OCR bất đồng bộ (kiểu CVAT lambda)."""

    function: str = Field("easyocr", description="easyocr")
    image_file_name: str | None = None
    image_id: str | None = None
    image_url: str | None = None
    push_to_backend: bool = False
    task_id: str | None = None
    auth_token: str | None = None
    min_confidence: float = 0.3


class LambdaRequestStatus(BaseModel):
    request_id: str
    function: str
    status: str  # queued | running | finished | failed | cancelled
    progress: float = 0.0
    message: str | None = None
    image_file_name: str | None = None
    annotations: list[AnnotationOut] = Field(default_factory=list)
    annotation_document: dict[str, Any] | None = None
    pushed_to_backend: bool = False
    error: str | None = None


class LambdaRequestCreated(BaseModel):
    request_id: str
    status: str
    poll_url: str
