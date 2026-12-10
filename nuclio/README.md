# Nuclio Serverless Runbook (`paddleocr-vietocr`)

Tài liệu hướng dẫn khởi chạy hạ tầng Nuclio cục bộ, triển khai function `paddleocr-vietocr` (tiếng Việt) và đăng ký thêm model AI mới.

## 1. Khởi chạy Nuclio Dashboard

```bash
cd nuclio
docker compose -f docker-compose.nuclio.yml up -d
```

Truy cập Nuclio Dashboard tại `http://localhost:8070`.

## 2. Triển khai `paddleocr-vietocr`

```bash
nuctl deploy paddleocr-vietocr \
  --path nuclio/functions/paddleocr-vietocr \
  --platform local
```

Nếu chưa cài `nuctl` hoặc đang chạy môi trường dev/test không có Docker, backend tự động fallback sang danh sách `NUCLIO_LOCAL_FUNCTIONS` trong `backend/config/settings.py`.

## 3. Hướng dẫn đăng ký thêm model AI mới

1. Tạo thư mục mới trong `nuclio/functions/<ten-model>/` gồm `function.yaml`, `main.py`, `model_handler.py`, `requirements.txt`.
2. Đảm bảo `handler(context, event)` trả về JSON đúng hợp đồng:
   ```json
   {
     "annotations": [
       {
         "kind": "ocr",
         "shape": "rectangle",
         "points": [[x1, y1], [x2, y2]],
         "transcription": "Văn bản (hoặc null nếu kind=face)",
         "confidence": 0.95
       }
     ],
     "metrics": {
       "inference_ms": 120.5,
       "ram_mb": 410.0,
       "vram_mb": 0.0
     }
   }
   ```
3. Deploy lên Nuclio bằng `nuctl deploy`, hoặc đăng ký qua API `POST /api/functions/` (hoặc tab **API Tester & Native Functions** trên `demo-ui/`).
