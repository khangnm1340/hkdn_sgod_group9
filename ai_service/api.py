from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from face_service import FUNCTION_ID, FaceDetector, IMAGE_EXTS, MAX_IMAGE_BYTES
from request_manager import LambdaRequestManager

MAX_BATCH_UPLOAD_BYTES = (
    int(os.getenv("FACE_MAX_UPLOAD_MB", "500")) * 1024 * 1024
)

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
_env_origins = os.getenv("FACE_CORS_ORIGINS", "").strip()
CORS_ORIGINS = (
    [o.strip() for o in _env_origins.split(",") if o.strip()]
    if _env_origins
    else DEFAULT_CORS_ORIGINS
)

face_detector: FaceDetector | None = None
request_manager: LambdaRequestManager | None = None


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Doc file upload theo tung chunk 1MB de chan som file qua nang, tranh tran RAM."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File tai len vuot gioi han cho phep ({max_bytes // (1024 * 1024)} MB)",
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(status_code=400, detail="File tai len rong")
    return b"".join(chunks)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global face_detector, request_manager
    face_detector = FaceDetector()
    request_manager = LambdaRequestManager(face_detector)
    yield
    if request_manager is not None:
        request_manager.executor.shutdown(wait=False, cancel_futures=True)
    request_manager = None
    face_detector = None


app = FastAPI(title="Auto-Annotate AI API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Health"])
def health():
    return {
        "status": "ok",
        "service": "face-api",
        "model_loaded": face_detector is not None,
    }


@app.get("/api/lambda/functions", tags=["Lambda AI"])
def list_lambda_functions():
    return [
        {
            "id": FUNCTION_ID,
            "name": "YOLOv8n Face Detector",
            "kind": "detector",
            "labels": ["face"],
            "default_threshold": 0.5,
            "ready": face_detector is not None,
        }
    ]


@app.post("/api/lambda/requests", status_code=202, tags=["Lambda AI"])
async def create_lambda_request(
    function: str = Form(FUNCTION_ID),
    threshold: float = Form(0.5, gt=0.0, le=1.0),
    job_id: str | None = Form(None),
    file: UploadFile = File(...),
):
    if request_manager is None:
        raise HTTPException(status_code=503, detail="Service chua san sang")
    if function != FUNCTION_ID:
        raise HTTPException(status_code=404, detail=f"Khong tim thay model: {function}")

    file_name = Path(file.filename or "image.jpg").name
    ext = Path(file_name).suffix.lower()
    if ext != ".zip" and ext not in IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Dinh dang '{ext or file_name}' khong duoc ho tro (chi nhan .jpg, .jpeg, .png hoac .zip)",
        )

    max_limit = MAX_BATCH_UPLOAD_BYTES if ext == ".zip" else MAX_IMAGE_BYTES
    raw_bytes = await _read_upload_bounded(file, max_limit)

    return request_manager.create_request(
        function_id=function,
        raw_bytes=raw_bytes,
        file_name=file_name,
        threshold=threshold,
        job_id=job_id,
    )


@app.get("/api/lambda/requests/{request_id}", tags=["Lambda AI"])
def get_lambda_request_status(request_id: str):
    if request_manager is None:
        raise HTTPException(status_code=503, detail="Service chua san sang")

    req = request_manager.get_request(request_id)
    if req is None:
        raise HTTPException(
            status_code=404, detail=f"Khong tim thay request: {request_id}"
        )
    return req


@app.delete("/api/lambda/requests/{request_id}", tags=["Lambda AI"])
def cancel_lambda_request(request_id: str):
    if request_manager is None:
        raise HTTPException(status_code=503, detail="Service chua san sang")

    req = request_manager.cancel_request(request_id)
    if req is None:
        raise HTTPException(
            status_code=404, detail=f"Khong tim thay request: {request_id}"
        )
    return req


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("FACE_API_HOST", "127.0.0.1")
    port = int(os.getenv("FACE_API_PORT", "8001"))
    uvicorn.run("api:app", host=host, port=port, reload=False)
