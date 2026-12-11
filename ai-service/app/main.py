"""AI labeling microservice — EasyOCR only.

Chạy riêng khỏi Django backend:
  cd ai-service && uvicorn app.main:app --reload --port 8100
"""

from __future__ import annotations

import asyncio

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.backend_client import (
    BackendError,
    build_annotation_document,
    download_image_bytes,
)
from app.config import get_settings
from app.detectors import detect_text
from app.image_util import decode_image
from app.lambda_store import STORE, run_job
from app.schemas import (
    DetectOcrResponse,
    HealthResponse,
    LambdaFunctionInfo,
    LambdaRequestCreate,
    LambdaRequestCreated,
    LambdaRequestStatus,
)

settings = get_settings()

app = FastAPI(
    title="AI Labeling Service (EasyOCR)",
    description=(
        "EasyOCR labeling riêng khỏi Django backend. "
        "Trả annotation JSON (bbox/points/transcription/confidence); "
        "có thể đẩy ngược lên /api/v1/images/{id}/annotations/."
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

LAMBDA_FUNCTIONS: list[LambdaFunctionInfo] = [
    LambdaFunctionInfo(
        id="easyocr",
        name="EasyOCR Text",
        description="Detect and recognize text with EasyOCR. Output kind=ocr.",
        kind="ocr",
    ),
]


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service="ai-labeling-ocr",
        version=__version__,
        backend_base_url=settings.backend_base_url,
        detectors={
            "ocr": f"easyocr:{','.join(settings.easyocr_lang_list)}",
        },
    )


@app.get("/")
def index():
    return {
        "service": "ai-labeling-ocr",
        "docs": "/docs",
        "health": "/health",
        "backend": settings.backend_base_url,
    }


@app.post("/api/v1/detect/ocr", response_model=DetectOcrResponse)
async def detect_ocr_endpoint(
    file: UploadFile = File(..., description="Image file (jpg/png)"),
    min_confidence: float = Form(0.3),
    image_file_name: str | None = Form(None),
):
    """Đồng bộ: upload ảnh → danh sách OCR annotation JSON (EasyOCR)."""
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


@app.get("/api/lambda/functions", response_model=list[LambdaFunctionInfo])
def list_lambda_functions() -> list[LambdaFunctionInfo]:
    return LAMBDA_FUNCTIONS


def _validate_function(fn: str) -> str:
    known = {f.id for f in LAMBDA_FUNCTIONS}
    if fn not in known:
        raise HTTPException(400, f"Unknown function. Choose one of: {sorted(known)}")
    return fn


async def _enqueue(
    *,
    background_tasks: BackgroundTasks,
    function: str,
    image_bytes: bytes,
    image_file_name: str,
    image_id: str | None,
    auth_token: str | None,
    push_to_backend: bool,
    min_confidence: float,
) -> LambdaRequestCreated:
    if not image_bytes:
        raise HTTPException(400, "Empty image")
    if push_to_backend and not image_id:
        raise HTTPException(400, "push_to_backend=true requires image_id")
    job = STORE.create(
        function=function,
        image_bytes=image_bytes,
        image_file_name=image_file_name,
        image_id=image_id,
        auth_token=auth_token,
        push_to_backend=push_to_backend,
        min_confidence=min_confidence,
    )
    background_tasks.add_task(run_job, job)
    return LambdaRequestCreated(
        request_id=job.request_id,
        status=job.status,
        poll_url=f"/api/lambda/requests/{job.request_id}",
    )


@app.post("/api/lambda/requests", response_model=LambdaRequestCreated, status_code=202)
async def create_lambda_request(
    body: LambdaRequestCreate,
    background_tasks: BackgroundTasks,
):
    """Tạo job OCR bằng JSON — lấy ảnh từ backend `image_id` hoặc `image_url`."""
    fn = _validate_function(body.function)
    if not body.image_id and not body.image_url:
        raise HTTPException(
            400,
            "JSON mode needs image_id or image_url. "
            "To upload a file use POST /api/lambda/requests/upload",
        )
    try:
        image_bytes, fetched_name = await download_image_bytes(
            image_id=body.image_id,
            image_url=body.image_url,
            auth_token=body.auth_token,
        )
    except BackendError as exc:
        raise HTTPException(502, str(exc)) from exc

    name = body.image_file_name or fetched_name
    return await _enqueue(
        background_tasks=background_tasks,
        function=fn,
        image_bytes=image_bytes,
        image_file_name=name,
        image_id=body.image_id,
        auth_token=body.auth_token,
        push_to_backend=body.push_to_backend,
        min_confidence=body.min_confidence,
    )


@app.post(
    "/api/lambda/requests/upload",
    response_model=LambdaRequestCreated,
    status_code=202,
)
async def create_lambda_request_upload(
    background_tasks: BackgroundTasks,
    function: str = Form("easyocr", description="easyocr"),
    file: UploadFile = File(...),
    image_id: str | None = Form(None),
    image_file_name: str | None = Form(None),
    push_to_backend: bool = Form(False),
    auth_token: str | None = Form(None),
    min_confidence: float = Form(0.3),
):
    """Tạo job OCR bằng multipart upload file ảnh."""
    fn = _validate_function(function)
    image_bytes = await file.read()
    name = image_file_name or file.filename or "upload.jpg"
    return await _enqueue(
        background_tasks=background_tasks,
        function=fn,
        image_bytes=image_bytes,
        image_file_name=name,
        image_id=image_id,
        auth_token=auth_token,
        push_to_backend=push_to_backend,
        min_confidence=min_confidence,
    )


@app.get("/api/lambda/requests/{request_id}", response_model=LambdaRequestStatus)
def get_lambda_request(request_id: str) -> LambdaRequestStatus:
    job = STORE.get(request_id)
    if job is None:
        raise HTTPException(404, "Request not found")
    return job.to_status()


@app.delete("/api/lambda/requests/{request_id}", response_model=LambdaRequestStatus)
def cancel_lambda_request(request_id: str) -> LambdaRequestStatus:
    job = STORE.cancel(request_id)
    if job is None:
        raise HTTPException(404, "Request not found")
    return job.to_status()


@app.post("/api/v1/detect/ocr/document")
async def detect_ocr_document(
    file: UploadFile = File(...),
    min_confidence: float = Form(0.3),
    image_file_name: str | None = Form(None),
):
    """Giống detect/ocr nhưng bọc trong document annotation-platform."""
    data = await file.read()
    name = image_file_name or file.filename or "upload.jpg"
    try:
        image_bgr, width, height = decode_image(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    annotations = await asyncio.to_thread(
        detect_text,
        image_bgr,
        image_file_name=name,
        min_confidence=min_confidence,
    )
    return build_annotation_document(
        image_file_name=name,
        width=width,
        height=height,
        annotations=annotations,
    )
