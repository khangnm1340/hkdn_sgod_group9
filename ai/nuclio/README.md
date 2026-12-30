# Nuclio Serverless AI Runbook

Tài liệu hướng dẫn cài đặt, khởi chạy hạ tầng Nuclio AI, Backend Django, Demo UI và danh sách API/Schema cho team.

Model Nuclio trong repo:

- `paddleocr-vietocr`
- `yolov8n-face`
- `easyocr`
- `latex-ocr`
- `mineru-latex`

---

## 1. Requirements

- **OS:** Linux hoặc Windows 10/11 + **WSL2 (Ubuntu)**
- **Docker:** Docker Engine hoặc Docker Desktop (bật WSL2 integration nếu dùng Windows)
- **Nuclio CLI:** `nuctl` **v1.18.0** (Linux amd64) cài tại `/usr/local/bin/nuctl`
- **Python:** Python 3.12+ & `uv`
- **Node.js:** Node.js 18+ & `npm`

---

## 2. Setup cho người lần đầu clone về

### Bước 1: Tạo file `.env` ở thư mục gốc

```bash
cp .env.example .env
```

*(Đảm bảo có `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `FRONTEND_URL`.)*

### Bước 2: Bật PostgreSQL bằng Docker

```bash
docker compose up -d db
```

### Bước 3: Cài `nuctl` & Deploy Nuclio (`paddleocr-vietocr`)

1. Cài `nuctl` v1.18.0 (chỉ làm 1 lần trên máy mới):

   ```bash
   curl -fL https://github.com/nuclio/nuclio/releases/download/1.18.0/nuctl-1.18.0-linux-amd64 -o /tmp/nuctl
   chmod +x /tmp/nuctl
   sudo mv /tmp/nuctl /usr/local/bin/nuctl
   nuctl version
   ```

2. Bật Nuclio Dashboard & deploy 4 model Nuclio:

   ```bash
   bash ai/nuclio/deploy.sh
   ```

   Nếu máy có GPU NVIDIA, script tự deploy cả 4 model bằng `function-gpu.yaml`.

   *(Lần đầu build image sẽ mất ~10–15 phút để cài thư viện và tải weights; các lần sau rất nhanh. Nếu lỡ tắt máy giữa chừng khiến function bị kẹt trạng thái `provisioning`, chạy `docker compose -f ai/nuclio/docker-compose.nuclio.yml down -v` rồi chạy lại `bash ai/nuclio/deploy.sh`.)*

### Bước 4: Chạy Backend Django

```bash
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver 127.0.0.1:8000
```

### Bước 5: Chạy Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

*(Lưu ý: Khi khởi động lại máy ở các lần sau, chỉ cần chạy `docker compose up -d db`, `docker compose -f ai/nuclio/docker-compose.nuclio.yml up -d` (hoặc `bash ai/nuclio/deploy.sh`), rồi bật Backend và Frontend.)*

---

## 3. Đường dẫn truy cập

| Dịch vụ | URL |
| :--- | :--- |
| **Frontend (FE)** | `http://localhost:5173/` |
| **Backend (BE)** | `http://127.0.0.1:8000/` |
| **Swagger UI (API Docs)** | `http://127.0.0.1:8000/api/docs/` |
| **OpenAPI Schema** | `http://127.0.0.1:8000/api/schema/` |
| **Nuclio Dashboard** | `http://127.0.0.1:8070/` |

---

## 4. Danh sách API phần AI

### A. Nuclio Lambda AI (`/api/lambda/`)

| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/lambda/functions` | Liệt kê các Nuclio functions đang chạy (tự fallback local nếu offline) |
| `GET` | `/api/lambda/functions/<func_id>` | Xem chi tiết function (kèm `httpPort` / `url`) |
| `POST` | `/api/lambda/functions/<func_id>` | Gọi trực tiếp model bằng `image_id`, multipart `image`, hoặc `image_base64` |
| `POST` | `/api/lambda/functions/<func_id>/invoke` | Invoke model (alias chuẩn) |
| `GET` | `/api/lambda/requests` | Danh sách lịch sử request AI |
| `POST` | `/api/lambda/requests` | Tạo batch/async request chạy AI |
| `GET` | `/api/lambda/requests/<request_id>` | Kiểm tra trạng thái & kết quả request AI |

### B. Native Functions (`/api/functions/`)

Quản lý & đăng ký model AI nội bộ (CRUD + invoke qua `/api/functions/` — xem chi tiết trong Swagger `/api/docs/`).

---

## 5. Model Schema (Input / Output Contract)

### Request (`POST /api/lambda/functions/paddleocr-vietocr`)

Gửi JSON với một trong các trường:

```json
{
  "image_base64": "<base64_encoded_image>"
}
```

*(Hoặc `image_id` của ảnh đã upload, hoặc `multipart/form-data` với field `image`).*

### Response (`200 OK`)

```json
{
  "function_id": "paddleocr-vietocr",
  "image_file_name": "upload.jpg",
  "annotations": [
    {
      "id": "annotation-001",
      "image_file_name": "upload.jpg",
      "kind": "ocr",
      "shape": "rectangle",
      "points": [[x1, y1], [x2, y2]],
      "bbox": [x, y, width, height],
      "transcription": "Văn bản tiếng Việt nhận diện được",
      "confidence": 0.9272
    }
  ],
  "metrics": {
    "inference_ms": 3278.29,
    "ram_mb": 1189.69,
    "vram_mb": 0.0
  }
}
```
