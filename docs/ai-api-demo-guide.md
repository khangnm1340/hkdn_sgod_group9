# Hướng dẫn Demo AI Auto-Annotation & API Reference

## 1. Khởi chạy hệ thống Demo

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
   Mở trực tiếp `demo-ui/index.html` bằng trình duyệt hoặc chạy static server:
   ```bash
   python -m http.server 5500 --directory demo-ui
   ```
   Sau đó truy cập `http://127.0.0.1:5500`.

---

## 2. Danh sách 12 API Endpoint & Ví dụ `curl`

### A. Nhóm Lambda API (`/api/lambda/...`)

1. **Danh sách model**: `GET /api/lambda/functions`
   ```bash
   curl http://127.0.0.1:8000/api/lambda/functions
   ```
2. **Chi tiết model**: `GET /api/lambda/functions/{func_id}`
   ```bash
   curl http://127.0.0.1:8000/api/lambda/functions/paddleocr-vietocr
   ```
3. **Inference trực tiếp 1 ảnh**: `POST /api/lambda/functions/{func_id}`
   ```bash
   curl -X POST http://127.0.0.1:8000/api/lambda/functions/paddleocr-vietocr \
     -F "image=@sample.jpg"
   ```
4. **Danh sách request Auto-Annotation**: `GET /api/lambda/requests`
   ```bash
   curl http://127.0.0.1:8000/api/lambda/requests
   ```
5. **Tạo request Auto-Annotation toàn tập**: `POST /api/lambda/requests`
   ```bash
   curl -X POST http://127.0.0.1:8000/api/lambda/requests \
     -H "Content-Type: application/json" \
     -d '{"function_id": "paddleocr-vietocr", "task_id": "<task-uuid>"}'
   ```
6. **Xem tiến trình & RAM/VRAM**: `GET /api/lambda/requests/{id}`
   ```bash
   curl http://127.0.0.1:8000/api/lambda/requests/<request-uuid>
   ```
7. **Hủy request**: `DELETE /api/lambda/requests/{id}`
   ```bash
   curl -X DELETE http://127.0.0.1:8000/api/lambda/requests/<request-uuid>
   ```

### B. Nhóm Functions API (`/api/functions/...`)

8. **Danh sách Native Functions**: `GET /api/functions/`
9. **Tạo Native Function**: `POST /api/functions/`
   ```bash
   curl -X POST http://127.0.0.1:8000/api/functions/ \
     -H "Content-Type: application/json" \
     -d '{"name": "PaddleOCR + VietOCR", "provider": "nuclio", "url": "http://127.0.0.1:8070", "kind": "ocr"}'
   ```
10. **Chi tiết Native Function**: `GET /api/functions/{id}`
11. **Xóa Native Function**: `DELETE /api/functions/{id}`
12. **Lấy ảnh Preview**: `GET /api/functions/{id}/preview`
