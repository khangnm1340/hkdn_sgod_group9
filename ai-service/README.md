# AI Labeling Service (EasyOCR)

Service **riêng** khỏi Django `backend/`. Chỉ OCR. Port **8100**, liên kết API annotation tại `http://127.0.0.1:8000`.

## Endpoints

| Method | Path | Mô tả |
|--------|------|--------|
| `GET` | `/health` | Health check |
| `POST` | `/api/v1/detect/ocr` | Detect OCR bằng EasyOCR (upload ảnh, đồng bộ) |
| `POST` | `/api/v1/detect/ocr/document` | OCR + bọc document annotation-platform |
| `GET` | `/api/lambda/functions` | Danh sách hàm AI (`easyocr`) |
| `POST` | `/api/lambda/requests` | Tạo job (JSON: `image_id` / `image_url` từ backend) |
| `POST` | `/api/lambda/requests/upload` | Tạo job (multipart upload file) |
| `GET` | `/api/lambda/requests/{request_id}` | Trạng thái + annotation JSON |
| `DELETE` | `/api/lambda/requests/{request_id}` | Hủy job |

Swagger: http://127.0.0.1:8100/docs

## Format JSON

```json
{
  "id": "annotation-002",
  "image_file_name": "test_ocr.png",
  "kind": "ocr",
  "shape": "rectangle",
  "points": [[40.0, 50.0], [320.0, 110.0]],
  "bbox": [40.0, 50.0, 280.0, 60.0],
  "transcription": "HELLO OCR",
  "confidence": 0.939
}
```

- `bbox` = `[x, y, width, height]`
- `kind` luôn là `ocr`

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

## Liên kết với backend

```bash
curl -X POST http://127.0.0.1:8100/api/lambda/requests \
  -H 'Content-Type: application/json' \
  -d '{
    "function": "easyocr",
    "image_id": "<UUID_ANH>",
    "image_file_name": "photo.png",
    "push_to_backend": true,
    "auth_token": "<token_neu_can>"
  }'
```

Upload local:

```bash
curl -X POST http://127.0.0.1:8100/api/lambda/requests/upload \
  -F function=easyocr \
  -F file=@./photo.png \
  -F image_file_name=photo.png
```

Detect OCR đồng bộ:

```bash
curl -X POST http://127.0.0.1:8100/api/v1/detect/ocr \
  -F file=@./photo.png \
  -F image_file_name=photo.png
```

## Lambda functions

| id | Output |
|----|--------|
| `easyocr` | boxes `kind=ocr` + `transcription` + `confidence` |
