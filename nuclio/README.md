# Nuclio Serverless AI Runbook (`paddleocr-vietocr`)

Tài liệu hướng dẫn cài đặt, khởi chạy hạ tầng Nuclio AI (`paddleocr-vietocr`), Backend Django, Demo UI và danh sách API/Schema cho team.

---

## 1. Requirements

- **OS:** Windows 10/11 + **WSL2 (Ubuntu)**
- **Docker:** Docker Desktop (bật WSL2 integration cho Ubuntu)
- **Nuclio CLI:** `nuctl` **v1.18.0** (Linux amd64) cài tại `/usr/local/bin/nuctl`
- **Python:** Python 3.12+ (đã có `backend/.venv` hoặc dùng `uv`)

---

## 2. Setup khi pull code về

### Bước 1: Bật Docker Desktop & cài `nuctl` (chỉ làm 1 lần trên máy mới)

1. Mở **Docker Desktop** trên Windows.
2. Trong Ubuntu (WSL2), cài `nuctl` v1.18.0:

   ```bash
   curl -fL https://github.com/nuclio/nuclio/releases/download/1.18.0/nuctl-1.18.0-linux-amd64 -o /tmp/nuctl
   chmod +x /tmp/nuctl
   sudo mv /tmp/nuctl /usr/local/bin/nuctl
   nuctl version
   ```

### Bước 2: Bật Nuclio Dashboard & deploy `paddleocr-vietocr`

Chạy 1 lệnh duy nhất từ WSL2:

```bash
bash nuclio/deploy.sh
```

*(Lần đầu build image sẽ mất ~10–15 phút để cài thư viện và tải weights; các lần sau rất nhanh).*

1. **Backend Django**:

   ```bash
   cd backend
   uv run python manage.py runserver 127.0.0.1:8000
   ```

2. **Nuclio (tùy chọn)**:

   ```bash
   cd nuclio
   docker compose -f docker-compose.nuclio.yml up -d
   ```

3. **Demo UI (không cần đăng nhập/JWT)**:
   Mở trực tiếp `demo-ui/index.html` bằng trình duyệt hoặc chạy static server (Windows PowerShell):

   ```powershell
   backend\.venv\Scripts\python.exe -m http.server 5500 -d demo-ui
   ```

---

## 3. Đường dẫn truy cập

| Dịch vụ | URL |
| :--- | :--- |
| **Swagger UI (API Docs)** | `http://127.0.0.1:8000/api/docs/` |
| **OpenAPI Schema** | `http://127.0.0.1:8000/api/schema/` |
| **Demo UI** | `http://127.0.0.1:5500` |
| **Nuclio Dashboard** | `http://localhost:8070` |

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
