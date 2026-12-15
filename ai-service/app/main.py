"""EasyOCR AI service — riêng khỏi Django backend.

Chạy từ thư mục ai-service/:
  uvicorn app.main:app --reload --host 0.0.0.0 --port 8100

FE gọi qua proxy Vite /ai → :8100 (xem frontend/vite.config.ts).
"""

from __future__ import annotations

import asyncio

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.config import get_settings
from app.detectors import detect_text
from app.image_util import decode_image
from app.schemas import DetectOcrResponse, HealthResponse

settings = get_settings()

app = FastAPI(
    title="AI Labeling Service (EasyOCR)",
    description=(
        "Nhận dạng chữ trên ảnh, trả annotation kind=ocr "
        "(bbox, points, transcription, confidence) khớp backend."
    ),
    version=__version__,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Kiểm tra service còn chạy."""
    return HealthResponse(
        status="ok",
        service="ai-labeling-ocr",
        version=__version__,
        detectors={
            "ocr": f"easyocr:{','.join(settings.easyocr_lang_list)}",
        },
    )


@app.post("/api/v1/detect/ocr", response_model=DetectOcrResponse)
async def detect_ocr(
    file: UploadFile = File(..., description="Ảnh jpg/png"),
    min_confidence: float = Form(0.3),
    image_file_name: str | None = Form(None),
):
    """Upload ảnh → chạy EasyOCR → danh sách box OCR."""
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty file")

    name = image_file_name or file.filename or "upload.jpg"
    try:
        image_bgr, _, _ = decode_image(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    annotations = await asyncio.to_thread(
        detect_text,
        image_bgr,
        image_file_name=name,
        min_confidence=min_confidence,
    )
    return DetectOcrResponse(
        image_file_name=name,
        count=len(annotations),
        annotations=annotations,
    )
