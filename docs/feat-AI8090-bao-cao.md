# Báo cáo nhánh `feat/AI8090`

Tài liệu này mô tả toàn bộ phần AI đã làm để nhóm nắm được kiến trúc, cổng, API, model, cách chạy, và việc còn lại trước khi merge vào `main`.

- Repo: `khangnm1340/hkdn_sgod_group9`
- Nhánh: `feat/AI8090`
- Remote: `origin/feat/AI8090`
- Mỗi thay đổi được commit riêng theo từng file
- Ngày lập báo cáo: 29/12/2026
- Mục tiêu nhánh: chuẩn bị phần AI để merge vào `main`, giữ nguyên phần deploy Azure của nhóm

Nhánh này **chưa merge vào `main`**. Website/backend chính thức của nhóm vẫn theo hướng Azure trên `main`.

---

## 1. Tóm tắt cho nhóm trưởng

Hệ thống Label Space có 2 phần tách nhau:

1. **Phần nhẹ, chạy trên server Azure của nhóm**
   - Frontend React
   - Backend Django
   - API
   - Native Functions
   - Auto-Label tổ chức
   - Lưu file local hoặc S3 theo cấu hình `main`

2. **Phần nặng, chạy trên máy GPU**
   - Nuclio dashboard
   - Các model AI
   - AI gateway cổng `8090`

Azure **không chạy model**. Backend Azure gọi về máy GPU qua:

```text
https://models.ai-label.asia
```

Người dùng chỉ nói chuyện với website/backend. Backend mới gọi model.

Các cách Auto-Label hiện còn dùng:

| Cách | Ý nghĩa | Chạy ở đâu |
| --- | --- | --- |
| Nuclio | Model OCR / face / LaTeX trên máy GPU | Máy GPU |
| Native | Gọi API model bên ngoài do user tự đăng ký | Backend gọi URL ngoài |
| Auto-Label tổ chức | Chạy AI cho cả Task Organization | Backend gọi Nuclio |

Đã bỏ khỏi code nhánh này:

- ONNX chạy trên trình duyệt
- Tesseract / WASM trên trình duyệt

ONNX vẫn còn, nhưng chỉ nằm **bên trong container Nuclio** trên máy GPU. Người dùng không tải model về máy mình.

---

## 2. Kiến trúc luồng gọi AI

```text
Người dùng
   |
   v
Website + Backend Django
   |  /api/lambda/...
   |  /api/functions/...
   |  /api/v1/tasks/{id}/auto-label/
   v
AI gateway :8090
   |  Bearer token
   v
Nuclio dashboard :8070   (chỉ localhost)
   |
   +-- paddleocr-vietocr :32769
   +-- yolov8n-face      :32768
   +-- easyocr           :32010
   +-- latex-ocr         :32012
   +-- mineru-latex      (có trong code, chưa thấy deploy trên máy hiện tại)
```

Khi backend chạy cùng máy với Nuclio:

```env
NUCLIO_HOST=http://127.0.0.1:8070
```

Khi backend chạy trên Azure:

```env
NUCLIO_HOST=https://models.ai-label.asia
NUCLIO_AUTH_TOKEN=<token gateway>
AI_LABEL_PROVIDER=datasets.nuclio_provider.predict
NUCLIO_FUNCTION_TIMEOUT=600
```

Gateway không mở dashboard Nuclio ra internet. Azure chỉ được gọi 2 API có token:

- `GET /api/functions`
- `POST /api/function_invocations`

`GET /health` mở để kiểm tra sống, không cần token.

---

## 3. Những việc đã làm trên nhánh này

### 3.1. Gom model vào repo

Model Nuclio nằm trong `ai/nuclio/functions/`:

- `paddleocr-vietocr`
- `yolov8n-face`
- `easyocr`
- `latex-ocr`
- `mineru-latex`

Thư mục cũ `nuclio/` ở gốc repo đã chuyển vào `ai/nuclio/`.

Tên hiển thị của LaTeX OCR là `latex-ocr(pi2tex)`. ID function vẫn là `latex-ocr`.

### 3.2. Chạy GPU

Có file CPU và GPU riêng:

- `function.yaml` / `requirements.txt`: CPU
- `function-gpu.yaml` / `requirements-gpu.txt`: GPU

`ai/nuclio/deploy.sh` tự chọn GPU nếu máy có `nvidia-smi`.

Máy đang dùng để chạy model có GPU NVIDIA. 4 model đang deploy hiện tại đều `ready`.

### 3.3. Tách cổng model

Để Azure gọi về được mà không mở dashboard:

- Dashboard Nuclio: `8070`, chỉ dùng nội bộ
- Gateway: `8090`, có Bearer token
- Public: `https://models.ai-label.asia` trỏ về gateway

Code gateway: `deploy/models/ai_gateway.py`

Lý do có gateway: invoke qua dashboard local từng bị lỗi, nên gateway hỏi dashboard lấy `httpPort` rồi gọi thẳng cổng function.

### 3.4. Nối backend với Nuclio

- `backend/lambda_ai/client.py`: backend gọi Nuclio hoặc gateway
- Có header `Authorization: Bearer ...` khi có `NUCLIO_AUTH_TOKEN`
- Có `User-Agent: LabelSpace-Backend/1.0` để Cloudflare không chặn request mặc định của Python
- Timeout mặc định `600` giây

### 3.5. Nối Auto-Label tổ chức

Trước đây Auto-Label tổ chức có sẵn API, nhưng chưa gắn model của nhóm.

Nhánh này thêm:

- `backend/datasets/nuclio_provider.py`
- mặc định `AI_LABEL_PROVIDER=datasets.nuclio_provider.predict`

Cách chọn model theo attribute của Task:

| Attribute của Task | Model được gọi |
| --- | --- |
| chỉ `face` | `yolov8n-face` |
| chỉ `ocr` | `paddleocr-vietocr` |
| có cả hai, hoặc không giới hạn | gọi cả hai |

EasyOCR, latex-ocr, mineru-latex dùng được ở Auto Annotate / trang Models. Auto-Label tổ chức hiện chọn `paddleocr-vietocr` và `yolov8n-face`.

### 3.6. Giao diện

Trang Tasks có 2 nút riêng:

- **Auto Annotate**: mở modal, chọn model Nuclio, chạy theo Task
- **Auto-Label**: gọi API tổ chức, chỉ hiện khi đang ở Organization

Trang Models liệt kê Nuclio và Native.

Trang Requests theo dõi request Auto Annotate.

Editor gọi Nuclio hoặc Native. Đã gỡ pipeline ONNX/Tesseract trên trình duyệt.

### 3.7. Bỏ ONNX trình duyệt

Đã xóa:

- `ai/onnx/`
- `onnxruntime-web`
- `tesseract.js`
- alias `@onnx`
- middleware Vite phục vụ `/onnx-models`

Lý do nhóm chọn hướng này: model nặng chạy trên máy GPU, máy người dùng không phải tải model.

### 3.8. Tách file deploy để không đè Azure

`main` đã có deploy website Azure:

- `compose.prod.yaml`
- `backend/Dockerfile`
- `deploy/Caddyfile`
- `deploy/Caddy.Dockerfile`
- `deploy/README.md`
- `deploy/backup.sh`
- `deploy/env.prod.example`
- `.github/workflows/deploy.yml`

Nhánh này **không sửa** các file đó. Phần máy model để riêng trong `deploy/models/`:

- `deploy/models/ai_gateway.py`
- `deploy/models/README.md`
- `deploy/models/cloudflared.example.yml`

### 3.9. Những file cố ý không push

Không đưa lên Git:

- `.env`
- token gateway
- `.claude/`
- `.cursor/`
- `deploy/nginx.conf` local
- `deploy/cloudflared.yml` local, vì file này đang ghi đường dẫn máy cá nhân

---

## 4. Cổng

### 4.1. Cổng chính của hệ thống

| Cổng | Bind hiện tại trên máy GPU | Dịch vụ | Ai được gọi |
| --- | --- | --- | --- |
| `5432` | `127.0.0.1` | PostgreSQL | Backend local |
| `8000` | `127.0.0.1` | Django backend | Nginx / frontend |
| `8088` | `127.0.0.1` | Nginx local đang phục vụ web thử | Cloudflare Tunnel |
| `5173` | local dev | Vite frontend khi chạy `npm run dev` | Máy lập trình |
| `8070` | `0.0.0.0` | Nuclio dashboard | Chỉ nên dùng localhost |
| `8090` | `0.0.0.0` | AI gateway | Azure / internet qua tên miền model |
| `32769` | `0.0.0.0` | paddleocr-vietocr | Gateway hoặc backend local |
| `32768` | `0.0.0.0` | yolov8n-face | Gateway hoặc backend local |
| `32010` | `0.0.0.0` | easyocr | Gateway hoặc backend local |
| `32012` | `0.0.0.0` | latex-ocr | Gateway hoặc backend local |

Ghi chú:

- Cổng function Nuclio có thể đổi nếu container được tạo lại. Gateway không hard-code cổng; nó hỏi dashboard để lấy `httpPort`.
- EasyOCR và latex-ocr đang ghi cổng cố định trong YAML: `32010` và `32012`.
- Paddle và YOLO hiện đang nhận cổng `32769` và `32768`.
- Dashboard `8070` không có đăng nhập. Không public cổng này.
- Gateway `8090` là cổng public dành cho model.

### 4.2. Tên miền

| Tên miền | Vai trò |
| --- | --- |
| Domain Azure của nhóm | Website + backend chính thức trên `main` |
| `https://ai-label.asia` | Web thử đang chạy trên máy GPU / Cloudflare Tunnel |
| `https://models.ai-label.asia` | Cổng model public, trỏ gateway `8090` |

Azure chỉ cần gọi `models.ai-label.asia`. Domain website của nhóm giữ nguyên trên Azure.

### 4.3. Trạng thái đang chạy lúc lập báo cáo

| Kiểm tra | Kết quả |
| --- | --- |
| `https://ai-label.asia` | HTTP 200 |
| `https://models.ai-label.asia/health` | `{"ok": true, "service": "ai-gateway"}` |
| Gateway local `:8090/health` | OK |
| Nuclio `paddleocr-vietocr` | ready, port `32769`, project `default` |
| Nuclio `yolov8n-face` | ready, port `32768`, project `default` |
| Nuclio `easyocr` | ready, port `32010`, project `annotation-ai` |
| Nuclio `latex-ocr` | ready, port `32012`, project `annotation-ai` |
| Nuclio `mineru-latex` | có trong code nhánh, chưa thấy trong danh sách function đang chạy |

2 project Nuclio `default` và `annotation-ai` không làm backend lỗi. Backend đọc hết function đang deploy, không phụ thuộc tên project.

---

## 5. Model

| ID | Tên hiển thị | Việc làm | Project hiện tại | Cổng hiện tại | GPU |
| --- | --- | --- | --- | --- | --- |
| `paddleocr-vietocr` | PaddleOCR + VietOCR (Vietnamese OCR) | OCR tiếng Việt, trả bbox + chữ | `default` | `32769` | Có file GPU |
| `yolov8n-face` | YOLOv8n-face (Face Detection) | Phát hiện mặt, trả bbox | `default` | `32768` | Có file GPU |
| `easyocr` | EasyOCR (Vietnamese + English) | OCR Anh + Việt | `annotation-ai` | `32010` | Có file GPU |
| `latex-ocr` | `latex-ocr(pi2tex)` | OCR công thức, trả LaTeX | `annotation-ai` | `32012` | Có file GPU |
| `mineru-latex` | MinerU 4.5 (Table & Math LaTeX OCR - ONNX) | Bảng + công thức LaTeX | `default` khi deploy bằng script | Nuclio tự cấp nếu chưa deploy | Code CPU trong YAML hiện tại |

### 5.1. Input / output chung

Backend gửi vào Nuclio:

```json
{
  "image": "<base64>"
}
```

Model trả annotation dạng:

```json
{
  "function_id": "paddleocr-vietocr",
  "image_file_name": "upload.jpg",
  "annotations": [
    {
      "id": "annotation-001",
      "kind": "ocr",
      "shape": "rectangle",
      "points": [[10, 20], [80, 40]],
      "bbox": [10, 20, 70, 20],
      "transcription": "xin chào",
      "confidence": 0.93
    }
  ],
  "metrics": {
    "inference_ms": 1200.5,
    "ram_mb": 800.0,
    "vram_mb": 512.0
  }
}
```

`bbox` là `[x, y, width, height]`.

Face dùng `kind=face`. OCR / LaTeX dùng `kind=ocr`, chữ hoặc LaTeX nằm ở `transcription`.

### 5.2. File model lớn

Các file ONNX của EasyOCR và LaTeX được commit vì function cần chúng để chạy:

| File | Dung lượng |
| --- | --- |
| `ai/nuclio/functions/easyocr/models/craft_mlt_25k.onnx` | khoảng 79 MB |
| `ai/nuclio/functions/latex-ocr/models/decoder.onnx` | khoảng 49 MB |
| `ai/nuclio/functions/latex-ocr/models/encoder.onnx` | khoảng 85 MB |
| `ai/nuclio/functions/latex-ocr/models/image_resizer.onnx` | khoảng 37 MB |

GitHub cảnh báo file trên 50 MB. Các file này vẫn dưới giới hạn 100 MB nên push được.

### 5.3. Lệnh deploy model trên máy GPU

```bash
bash ai/nuclio/deploy.sh
```

Script làm 4 bước:

1. Bật Nuclio dashboard
2. Deploy PaddleOCR và YOLO, tự chọn GPU nếu có
3. Deploy EasyOCR và LaTeX-OCR
4. Deploy MinerU

Kiểm tra:

```bash
nuctl get function --platform local
```

---

## 6. API

Frontend gọi API qua `baseURL: '/api'`.

Swagger local: `http://127.0.0.1:8000/api/docs/`

### 6.1. Nuclio Lambda API

Các API này nằm trong backend Django, không nằm trong dashboard Nuclio.

Hiện tại các view Lambda đang để `AllowAny`.

| Method | Endpoint | Việc làm |
| --- | --- | --- |
| `GET` | `/api/lambda/functions` | Liệt kê model Nuclio |
| `GET` | `/api/lambda/functions/{func_id}` | Chi tiết 1 model |
| `POST` | `/api/lambda/functions/{func_id}` | Chạy 1 ảnh |
| `POST` | `/api/lambda/functions/{func_id}/invoke` | Alias của lệnh chạy 1 ảnh |
| `GET` | `/api/lambda/requests` | Danh sách request Auto Annotate |
| `POST` | `/api/lambda/requests` | Tạo request chạy cả Task |
| `GET` | `/api/lambda/requests/{request_id}` | Xem tiến độ / kết quả |
| `DELETE` | `/api/lambda/requests/{request_id}` | Hủy request đang chờ hoặc đang chạy |

Body chạy 1 ảnh, chọn 1 trong 3 cách:

```json
{ "image_id": "<uuid>" }
```

```json
{ "image_base64": "<base64>" }
```

hoặc multipart field `image`.

Có thể gửi thêm `save_to_db=true` để lưu annotation vào ảnh.

Body chạy cả Task:

```json
{
  "function_id": "paddleocr-vietocr",
  "task_id": "<uuid>"
}
```

Ví dụ:

```bash
curl http://127.0.0.1:8000/api/lambda/functions

curl -X POST http://127.0.0.1:8000/api/lambda/functions/paddleocr-vietocr \
  -F "image=@sample.jpg"

curl -X POST http://127.0.0.1:8000/api/lambda/requests \
  -H "Content-Type: application/json" \
  -d '{"function_id":"yolov8n-face","task_id":"<task_id>"}'
```

### 6.2. Native Functions API

Native dùng để đăng ký model bên ngoài. Backend nhận URL + API key, rồi gọi hộ.

Các API này yêu cầu đăng nhập.

| Method | Endpoint | Việc làm |
| --- | --- | --- |
| `GET` | `/api/functions/` | Danh sách Native Function của user |
| `POST` | `/api/functions/` | Đăng ký function mới |
| `GET` | `/api/functions/{id}` | Chi tiết |
| `DELETE` | `/api/functions/{id}` | Xóa |
| `POST` | `/api/functions/{id}/invoke` | Chạy 1 ảnh qua URL ngoài |
| `GET` | `/api/functions/{id}/preview` | Ảnh preview |

Native **không chạy trên máy GPU**. Nó chỉ là cầu nối từ backend tới API ngoài.

Hiện Native dùng được về mặt code. Nếu chưa ai đăng ký function thì danh sách trống, giao diện sẽ không có model Native để chọn.

Cách dùng trên web:

1. Đăng nhập
2. Vào `/models`
3. Thêm Native Function: tên, URL, API key, loại `ocr` hoặc `face`
4. Vào Editor hoặc chỗ gọi model, chọn function vừa tạo

### 6.3. Auto-Label tổ chức

| Method | Endpoint | Việc làm |
| --- | --- | --- |
| `POST` | `/api/v1/tasks/{task_id}/auto-label/` | Chạy AI cho Task Organization |

Điều kiện:

- Task thuộc Organization
- Ảnh đã được chia vào Job
- Job thủ công chưa bắt đầu
- Ảnh chưa có annotation
- Đã cấu hình `AI_LABEL_PROVIDER`

Kết quả:

- `202` nếu đưa ảnh vào hàng chờ
- `200` nếu đã xử lý xong
- `409` nếu chưa sẵn sàng hoặc chưa cấu hình provider

Có thể chạy lại bằng:

```bash
python manage.py run_ai_label <task_id>
```

### 6.4. API của gateway model

Gateway chạy trên máy GPU, cổng `8090`.

| Method | Endpoint | Auth | Việc làm |
| --- | --- | --- | --- |
| `GET` | `/health` | Không | Kiểm tra gateway sống |
| `GET` | `/api/functions` | Bearer token | Lấy danh sách function từ Nuclio |
| `POST` | `/api/function_invocations` | Bearer token + header `x-nuclio-function-name` | Chạy model |

Ví dụ public:

```bash
curl https://models.ai-label.asia/health

curl https://models.ai-label.asia/api/functions \
  -H "Authorization: Bearer <token>"
```

Không đưa token vào Git, chat nhóm, hoặc file báo cáo công khai.

### 6.5. API Nuclio nội bộ

Chỉ dùng trên máy GPU:

| Method | Endpoint | Việc làm |
| --- | --- | --- |
| `GET` | `http://127.0.0.1:8070/api/functions` | Dashboard liệt kê function |
| `POST` | `http://127.0.0.1:<function_port>` | Gọi thẳng 1 model |

Backend local đang gọi thẳng cổng function vì invoke qua dashboard local không ổn định. Azure không gọi các cổng này; Azure chỉ gọi gateway.

---

## 7. Biến môi trường cần biết

Không commit `.env`. Chỉ dùng `.env.example` làm mẫu.

### 7.1. Máy GPU, backend chạy cùng máy

```env
NUCLIO_HOST=http://127.0.0.1:8070
NUCLIO_FUNCTION_TIMEOUT=600
AI_LABEL_PROVIDER=datasets.nuclio_provider.predict
```

### 7.2. Backend Azure gọi về máy GPU

```env
NUCLIO_HOST=https://models.ai-label.asia
NUCLIO_AUTH_TOKEN=<token gateway>
NUCLIO_FUNCTION_TIMEOUT=600
AI_LABEL_PROVIDER=datasets.nuclio_provider.predict
```

### 7.3. S3 của `main`

Nhánh này đã giữ sẵn các biến S3 trong `settings.py` và `.env.example` để lúc merge không làm mất cấu hình lưu file của `main`:

```env
STORAGE_BACKEND=s3
S3_BUCKET=...
S3_REGION=...
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
```

Code upload S3 đầy đủ vẫn nằm trên `main` (`backend/store/s3.py`). Khi merge phải giữ phần đó.

---

## 8. Cách chạy

### 8.1. Máy GPU chạy model

```bash
bash ai/nuclio/deploy.sh
python3 deploy/models/ai_gateway.py
```

Token gateway đặt ở một trong các chỗ sau, không commit:

- biến `AI_GATEWAY_TOKEN`
- `deploy/models/ai-gateway.token`
- `deploy/ai-gateway.token`

### 8.2. Backend local

```bash
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver 127.0.0.1:8000
```

### 8.3. Frontend local

```bash
cd frontend
npm install
npm run dev
```

Mở `http://localhost:5173/`.

### 8.4. Việc Azure cần làm sau khi merge

1. Merge nhánh AI vào `main`, giữ file deploy Azure
2. Trên server Azure thêm `NUCLIO_HOST`, `NUCLIO_AUTH_TOKEN`, `AI_LABEL_PROVIDER`
3. Máy GPU giữ Nuclio + gateway `8090` + tunnel `models.ai-label.asia`
4. Kiểm tra Azure gọi được `https://models.ai-label.asia/health`
5. Thử Auto Annotate và Auto-Label trên web Azure

---

## 9. Giao diện liên quan AI

| Trang | Việc làm |
| --- | --- |
| `/models` | Xem model Nuclio, đăng ký Native Function |
| `/requests` | Xem request Auto Annotate |
| `/tasks` | Nút Auto Annotate và Auto-Label |
| Editor | Chạy model trên ảnh đang mở |

Auto Annotate dùng `/api/lambda/...`.

Auto-Label tổ chức dùng `/api/v1/tasks/{id}/auto-label/`.

---

## 10. File quan trọng

| File | Vai trò |
| --- | --- |
| `ai/nuclio/deploy.sh` | Deploy toàn bộ model |
| `ai/nuclio/functions/` | Code từng model |
| `deploy/models/ai_gateway.py` | Gateway cổng 8090 |
| `deploy/models/cloudflared.example.yml` | Mẫu tunnel chỉ mở hostname model |
| `backend/lambda_ai/` | API Nuclio của backend |
| `backend/functions/` | API Native |
| `backend/datasets/nuclio_provider.py` | Auto-Label tổ chức gọi Nuclio |
| `backend/config/settings.py` | `NUCLIO_*`, `AI_LABEL_PROVIDER`, biến S3 |
| `frontend/src/api/ai.ts` | Client gọi API AI |
| `frontend/src/pages/models/ModelsPage.tsx` | Trang Models |
| `frontend/src/pages/tasks/AutoAnnotateModal.tsx` | Modal Auto Annotate |

---

## 11. Việc chưa xong / cần nhóm biết

1. **Chưa merge vào `main`.** Khi merge phải giữ file Azure/S3 của `main` và xử lý `backend/config/settings.py`.
2. **`origin/main` đang đi trước** các commit deploy Azure và S3. Nhánh AI chưa chứa hết lịch sử đó.
3. **MinerU** đã có trong code nhánh, nhưng máy hiện tại chưa thấy function này đang chạy.
4. **Auto-Label tổ chức** hiện dùng PaddleOCR và YOLO. EasyOCR / LaTeX / MinerU dùng qua Auto Annotate.
5. **Native** đã có API và giao diện, nhưng cần từng người tự đăng ký URL model ngoài.
6. **Dashboard Nuclio `8070` không có mật khẩu.** Chỉ mở localhost.
7. **API Lambda hiện `AllowAny`.** Nếu public backend ra internet, nên siết quyền trước khi dùng thật.
8. **Cổng function đang bind `0.0.0.0`.** Public ra ngoài nên đi qua gateway `8090`, không mở từng cổng model.
9. **Web thử `ai-label.asia` vẫn đang chạy trên máy GPU.** Website chính thức của nhóm vẫn là domain Azure.
10. **File model lớn** đã push được, nhưng GitHub cảnh báo trên 50 MB. Nếu repo nặng, nhóm có thể chuyển sang Git LFS sau.
11. Một số docs cũ như `docs/ai-api-demo-guide.md` vẫn nhắc đường dẫn `nuclio/` và Demo UI cũ. Runbook mới nằm ở `ai/nuclio/README.md` và `deploy/models/README.md`.

---

## 12. Kết luận ngắn để báo cáo

Nhánh `feat/AI8090` đã chuẩn bị phần AI để nhóm dùng theo hướng:

- Model nặng chạy trên máy GPU
- Website, backend, Native, Auto-Label nằm ở backend
- Azure gọi model qua `https://models.ai-label.asia`, cổng gateway `8090`
- Có 4 model đang chạy: PaddleOCR+VietOCR, YOLOv8n-face, EasyOCR, latex-ocr(pi2tex)
- Có thêm MinerU trong code
- Đã bỏ ONNX/Tesseract trên trình duyệt
- Đã nối Auto-Label tổ chức vào Nuclio
- File deploy model để riêng, không đè file Azure của `main`

Bước tiếp theo của nhóm: review nhánh này, merge vào `main` và giữ deploy Azure, rồi cấu hình backend Azure gọi gateway model.
