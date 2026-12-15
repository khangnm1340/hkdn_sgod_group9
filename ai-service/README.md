# AI service (EasyOCR)

Service **riêng** khỏi `backend/`. Port **8100**. FE Auto-Label gọi qua proxy `/ai`.

Swagger: http://127.0.0.1:8100/docs

## API

| Method | Path | Mô tả |
|--------|------|--------|
| `GET` | `/health` | Health check |
| `POST` | `/api/v1/detect/ocr` | Upload ảnh → box OCR (`kind=ocr`) |

### `POST /api/v1/detect/ocr`

Form: `file`, optional `min_confidence` (mặc định 0.3), `image_file_name`.

Trả về:

```json
{
  "image_file_name": "photo.png",
  "count": 1,
  "annotations": [
    {
      "id": "annotation-...",
      "image_file_name": "photo.png",
      "kind": "ocr",
      "shape_type": "rectangle",
      "points": [[40, 50], [320, 110]],
      "bbox": [40, 50, 280, 60],
      "text_value": "HELLO",
      "transcription": "HELLO",
      "confidence": 0.94
    }
  ]
}
```

`bbox` = `[x, y, width, height]` — khớp backend / FE.

## Chạy

```bash
cd ai-service
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install easyocr
cp .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8100
```

Model EasyOCR tải về `~/.EasyOCR/model/` lần đầu (không commit lên Git).

## Liên kết FE

1. Vite proxy `/ai` → `http://127.0.0.1:8100` (`frontend/vite.config.ts`)
2. `frontend/src/api/ai.ts` gọi `POST /ai/api/v1/detect/ocr`
3. Nút Auto-Label trên Jobs ghi annotation về Django
