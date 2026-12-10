# Kế hoạch triển khai Hệ thống AI Auto-Annotation (Nuclio + PaddleOCR/VietOCR + Demo UI)

Tài liệu này phân chia toàn bộ yêu cầu xây dựng hệ thống gán nhãn tự động AI trên nền tảng **Label Space** hiện có thành các **Implementation Units (M0 → M7)** nhỏ gọn, độc lập để **AI Agent** thực hiện tuần tự, kiểm soát bằng **unit test (`pytest`)** và **checkpoint commit (`jj`)** ở mỗi bước.

---

## 1. Nguyên tắc kiến trúc và ràng buộc triển khai

Việc mở rộng tính năng AI cần tuân thủ chặt chẽ cấu trúc hiện tại của codebase (Django + Django REST Framework, PostgreSQL, lưu trữ local `STORAGE_DIR`, `uv`, `jj`) và các yêu cầu ràng buộc đã thống nhất.

1. **Bảo toàn code và API hiện có**: Không chỉnh sửa các API (`/api/v1/...`), file, model, hoặc chức năng đã có sẵn khi không cần thiết. Các route mới (`/api/lambda/...` và `/api/functions/...`) chỉ được đăng ký bổ sung vào `backend/config/urls.py`.
2. **Tuyệt đối không đụng vào `frontend/`**: Không kết nối API vào thư mục `frontend/` hiện tại. Chỉ xây dựng một **UI Demo độc lập** (thư mục `demo-ui/` ở root) để kiểm thử API, hiển thị Dataset, ảnh và chỉ số hiệu năng.
3. **Tham chiếu CVAT và tận dụng Django có sẵn**: Tham chiếu thiết kế của CVAT đối với cụm `lambda` và `functions`, nhưng giữ phạm vi gọn nhẹ theo kiến trúc MVP. Ưu tiên gọi lại các hàm/tiện ích sẵn có của dự án và của nền tảng django như `datasets.repo`, `annotations.geometry.validate_shape`, `store.objects.get_store()`, `imports.rq` (pattern `ThreadPoolExecutor`), và `drf_spectacular`.
4. **Không Auth / Login trên UI Demo**: Giao diện Demo mở lên là vào thẳng màn hình test AI, không xây dựng luồng đăng nhập hay JWT. Các endpoint AI mới (`/api/lambda/...`, `/api/functions/...`) sử dụng `AllowAny` (hoặc ánh xạ user mặc định ở chế độ demo) để test trực tiếp mà không làm thay đổi cơ chế bảo mật của `/api/v1/`.
5. **Unit test và Checkpoint từng phần**: Mỗi cụm API hoặc module phải có unit test riêng chạy bằng `pytest`. Sau khi vượt qua toàn bộ test cũ và test mới của từng Unit, tạo ngay một checkpoint commit bằng `jj`.

---

## 2. Vị trí lưu trữ tạm thời của Dataset và Chuẩn JSON đầu ra

### 2.1. Vị trí lưu trữ của Dataset

Hệ thống tận dụng trực tiếp cơ chế lưu trữ đã định nghĩa trong `backend/store/objects.py` (`STORAGE_DIR`, mặc định `backend/storage/`) và PostgreSQL, không tạo thêm kho lưu trữ dư thừa.

| Thành phần dữ liệu | Vị trí lưu trữ | Vòng đời |
| :--- | :--- | :--- |
| Ảnh gốc của Dataset | `backend/storage/raw-images/{task_id}/{image_id}.{jpg\|png}` | Tồn tại cho đến khi xóa ảnh hoặc xóa Task |
| File ZIP import tạm | `backend/storage/raw-images/staging/{rq_id}.zip` | Tự động xóa sau khi import kết thúc |
| Chunk upload tạm (TUS) | `backend/storage/raw-images/staging/uploads/{upload_id}.upload` | Chuyển cho tiến trình import và xóa sau khi xong |
| Metadata Task, Image, Annotation | PostgreSQL (`datasets`, `media`, `annotations`) | Nguồn dữ liệu chính (Source of Truth) |
| Snapshot JSON từng ảnh | `backend/storage/annotations/{task_id}/{image_id}.json` | Ghi lại mỗi khi lưu annotation |
| File Export ZIP / JSON | `backend/storage/exports/{rq_id}.zip` | Giữ 24 giờ (`REQUESTS_EXPIRY_HOURS`) |

Khi chạy Auto-Annotation trên một `task_id`, worker đọc danh sách ảnh từ `datasets.repo.image_list(task_id)`, lấy bytes ảnh từ `STORAGE_DIR` qua `store.objects.get_store()`, gửi sang Nuclio để inference, chuẩn hóa kết quả theo `Mẫu json`, rồi lưu vào bảng `annotations` và ghi file JSON tổng hợp kết quả.

### 2.2. Chuẩn hóa JSON đầu ra theo `Mẫu json`

Mọi kết quả trả về từ inference trực tiếp (`POST /api/lambda/functions/{func_id}`) và Auto-Annotation (`GET /api/lambda/requests/{id}` / tải JSON từ Demo UI) đều phải chuẩn hóa theo cấu trúc sau:

```json
{
  "id": "annotation-002",
  "image_file_name": "lfw_002.jpg",
  "kind": "face",
  "shape": "rectangle",
  "points": [
    [77.76, 59.86],
    [168.15, 190.85]
  ],
  "bbox": [77.76, 59.86, 90.39, 130.99],
  "transcription": null,
  "confidence": 0.939
}
```

Quy tắc ánh xạ dữ liệu cần đảm bảo:

* `kind` nhận giá trị `"ocr"` hoặc `"face"` (theo `datasets.constants.Kind`).
* `shape` nhận giá trị `"rectangle"` hoặc `"polygon"` (theo `annotations.geometry.SHAPES`).
* `points` là mảng `[[x1, y1], [x2, y2]]` với rectangle hoặc `[[x1, y1], ..., [xn, yn]]` với polygon, được kiểm tra hợp lệ bằng `annotations.geometry.validate_shape`.
* `bbox` có dạng `[x, y, width, height]` tính theo pixel từ góc trên bên trái.
* `transcription` là chuỗi văn bản tiếng Việt đối với `"ocr"`, và `null` đối với `"face"`.
* `confidence` là số thực trong khoảng `[0.0, 1.0]`.

---

## 3. Danh sách API Endpoint cần xây dựng

### 3.1. Nhóm Lambda API (`/api/lambda/...`) — Gọi model AI trên Nuclio

| STT | Method | Endpoint | Chức năng |
| :--- | :--- | :--- | :--- |
| 1 | `GET` | `/api/lambda/functions` | Lấy danh sách AI model/function triển khai trên Nuclio |
| 2 | `GET` | `/api/lambda/functions/{func_id}` | Lấy thông tin chi tiết một model |
| 3 | `POST` | `/api/lambda/functions/{func_id}` | Gọi model để inference trực tiếp trên một ảnh |
| 4 | `GET` | `/api/lambda/requests` | Lấy danh sách các request AI |
| 5 | `GET` | `/api/lambda/requests/{id}` | Lấy trạng thái, tiến trình, tốc độ và RAM/VRAM của request |
| 6 | `POST` | `/api/lambda/requests` | Tạo yêu cầu Auto-Annotation cho toàn bộ Dataset/Task |
| 7 | `DELETE` | `/api/lambda/requests/{id}` | Hủy request AI đang chạy hoặc đang chờ |

### 3.2. Nhóm Functions API (`/api/functions/...`) — Quản lý Native Functions

| STT | Method | Endpoint | Operation ID | Chức năng |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `GET` | `/api/functions` | `functions_list` | Lấy danh sách các function |
| 2 | `POST` | `/api/functions` | `functions_create` | Tạo/đăng ký function mới |
| 3 | `GET` | `/api/functions/{id}` | `functions_retrieve` | Xem chi tiết một function |
| 4 | `DELETE` | `/api/functions/{id}` | `functions_destroy` | Xóa một function |
| 5 | `GET` | `/api/functions/{id}/preview` | `functions_retrieve_preview` | Lấy ảnh xem trước (preview) của function |

---

## 4. Phân chia Implementation Units cho AI Agent

Mỗi Unit được thiết kế để AI Agent hoàn thành theo chu trình: **Đọc code liên quan → Implement → Viết Unit Test → Chạy `pytest` → Checkpoint `jj`**.

### Unit M0: Chuẩn bị môi trường, nhánh `jj` và cấu hình Demo

* **Mục tiêu**: Khởi tạo nhánh làm việc sạch, xác nhận baseline test hiện tại pass và thêm cấu hình kết nối Nuclio.
* **Công việc**:
  1. Tạo bookmark mới bằng `jj` (ví dụ `feature/nuclio-ai-labeling`).
  2. Chạy `python -m pytest -q` trong `backend/` để xác nhận bộ test hiện tại pass 100%.
  3. Bổ sung biến cấu hình vào `backend/config/settings.py` và `.env.example`: `NUCLIO_HOST`, `NUCLIO_FUNCTION_TIMEOUT`, và tùy chọn `DEMO_MODE` phục vụ UI Demo không cần đăng nhập.
* **Checkpoint**: `jj describe -m "chore(m0): setup nuclio config and demo env" && jj new`

### Unit M1: Hạ tầng Nuclio Serverless và Model `paddleocr-vietocr`

* **Mục tiêu**: Dựng cụm Nuclio serverless và triển khai model **PaddleOCR (Detection) + VietOCR (Recognition)** cho tiếng Việt, ưu tiên **độ phủ và độ chính xác nội dung** trước khi tối ưu tốc độ và tài nguyên.
* **Thành phần tạo mới** (trong thư mục `nuclio/`):
  * `nuclio/docker-compose.nuclio.yml`: Cấu hình Nuclio dashboard và runtime local.
  * `nuclio/functions/paddleocr-vietocr/function.yaml`: Đặc tả Nuclio function (triggers, port, env, resources).
  * `nuclio/functions/paddleocr-vietocr/main.py`: Entrypoint `init_context()` và `handler(context, event)`.
  * `nuclio/functions/paddleocr-vietocr/model_handler.py`: Pipeline PaddleOCR + VietOCR và đo tài nguyên.
* **Tinh chỉnh đề xuất cho tiếng Việt (ưu tiên độ phủ & chính xác)**:
  1. **Detection (PaddleOCR)**: Hạ ngưỡng phát hiện để tránh bỏ sót chữ nhỏ hoặc chữ mờ (`det_db_thresh=0.25`, `det_db_box_thresh=0.45`, `det_db_unclip_ratio=1.8`, `det_limit_side_len=1280` hoặc `1600`). Hỗ trợ trả về polygon 4 điểm hoặc rectangle, sắp xếp box từ trên xuống dưới, trái sang phải.
  2. **Recognition (VietOCR)**: Sử dụng kiến trúc `vgg_transformer` (ưu tiên độ chính xác dấu tiếng Việt cao hơn `vgg_seq2seq`). Crop từng vùng văn bản kèm padding 2–4px để không cắt mất dấu thanh/mũ, gọi `predict(crop, return_prob=True)` để lấy `transcription` và `confidence`.
  3. **Đo tốc độ và tài nguyên**: Đo `inference_ms` bằng `time.perf_counter()`, đo RAM tiến trình (`psutil`) và VRAM (`torch.cuda` / `pynvml`, trả `0.0` nếu chạy CPU).
* **Kiểm thử & Checkpoint**: Viết unit test cho `model_handler.py` (crop padding, format output, đo metrics) và tạo checkpoint `jj`.

### Unit M2: Chuẩn hóa JSON (`Mẫu json`) và Annotation Adapter

* **Mục tiêu**: Xây dựng tầng chuyển đổi và kiểm tra dữ liệu giữa kết quả model AI với `Mẫu json` và bảng `annotations`.
* **Công việc**:
  1. Tạo `backend/lambda_ai/adapters.py` (hoặc `serializers.py`) chứa hàm `normalize_to_sample_json(raw_items, image_file_name)`.
  2. Tái sử dụng `annotations.geometry.validate_shape()` để kiểm tra tọa độ nằm trong kích thước ảnh (clamp nhẹ sai số biên nếu lệch 1–2px).
  3. Tạo hàm `save_auto_annotations()` gọi `datasets.repo.insert_annotations` và `imports.services.write_annotation_snapshots` trong `transaction.atomic()`.
* **Kiểm thử & Checkpoint**: Unit test kiểm tra đầy đủ trường hợp `ocr`, `face`, `rectangle`, `polygon`, tọa độ biên, và `confidence`; tạo checkpoint `jj`.

### Unit M3: Nhóm Lambda API — Functions và Inference trực tiếp

* **Mục tiêu**: Tạo Django app `backend/lambda_ai/`, gắn route `/api/lambda/` vào `backend/config/urls.py` và triển khai 3 endpoint đầu tiên.
* **Endpoints**:
  1. `GET /api/lambda/functions`: Lấy danh sách model trên Nuclio (có fallback danh sách từ cấu hình local nếu Nuclio dashboard chưa chạy).
  2. `GET /api/lambda/functions/{func_id}`: Trả chi tiết model (`id`, `name`, `kind`, `labels`, `status`).
  3. `POST /api/lambda/functions/{func_id}`: Nhận `image_id` (đọc từ `STORAGE_DIR`) hoặc upload ảnh trực tiếp, gọi Nuclio inference, trả về danh sách annotation theo `Mẫu json` kèm `metrics` (`inference_ms`, `ram_mb`, `vram_mb`).
* **Kiểm thử & Checkpoint**: Unit test cho 3 endpoint (mock HTTP Nuclio, test 404 khi `image_id` không tồn tại, test 502/503 khi Nuclio lỗi, test cấu trúc `Mẫu json`); tạo checkpoint `jj`.

### Unit M4: Nhóm Lambda API — Auto-Annotation toàn tập và Giám sát hiệu năng

* **Mục tiêu**: Chạy gán nhãn tự động cho toàn bộ ảnh trong Task/Dataset ở chế độ nền và theo dõi tiến trình + tài nguyên realtime.
* **Công việc**:
  1. Tạo model `LambdaRequest` lưu `id`, `function_id`, `task`, `status` (`queued`, `started`, `finished`, `failed`, `cancelled`), `total_images`, `processed_images`, `progress`, `metrics` (`total_time_sec`, `avg_time_per_image_sec`, `eta_sec`, `avg_vram_mb`, `peak_vram_mb`, `total_vram_mb`, `avg_ram_mb`, `peak_ram_mb`, `total_ram_mb`) và `results` (danh sách kết quả chuẩn `Mẫu json`).
  2. Sử dụng `ThreadPoolExecutor` (theo pattern của `imports/rq.py`) để xử lý tuần tự từng ảnh, cập nhật tiến trình và trung bình trượt RAM/VRAM/thời gian sau mỗi ảnh, đồng thời kiểm tra cờ hủy trước mỗi bước.
  3. Triển khai 4 endpoint: `GET /api/lambda/requests`, `GET /api/lambda/requests/{id}`, `POST /api/lambda/requests` (`202 Accepted`), và `DELETE /api/lambda/requests/{id}` (hủy request).
* **Kiểm thử & Checkpoint**: Unit test chạy Auto-Annotation trên task có nhiều ảnh (mock Nuclio), kiểm tra `processed_images`, các chỉ số trung bình/tổng RAM, VRAM, thời gian, kiểm tra hủy request giữa chừng và kiểm tra JSON đầu ra; tạo checkpoint `jj`.

### Unit M5: Nhóm Functions API (`/api/functions/...`) — Quản lý Native Functions

* **Mục tiêu**: Tạo Django app `backend/functions/` (tham chiếu CVAT Native Functions), gắn route `/api/functions/` vào `backend/config/urls.py`.
* **Công việc**:
  1. Tạo model `NativeFunction` (`id`, `name`, `provider`, `url`, `kind`, `description`, `labels`, `preview_image`, `created_at`, `updated_at`).
  2. Triển khai 5 endpoint với đúng `operation_id`: `GET /api/functions` (`functions_list`), `POST /api/functions` (`functions_create`), `GET /api/functions/{id}` (`functions_retrieve`), `DELETE /api/functions/{id}` (`functions_destroy`), và `GET /api/functions/{id}/preview` (`functions_retrieve_preview` trả bytes ảnh PNG/JPEG).
* **Kiểm thử & Checkpoint**: Unit test CRUD đầy đủ, validate input lỗi 400, lấy preview trả 200 `image/png`, xóa xong trả 404; tạo checkpoint `jj`.

### Unit M6: UI Demo Độc Lập (`demo-ui/`, không đụng `frontend/`)

* **Mục tiêu**: Xây dựng giao diện Demo thuần HTML/CSS/JS trong `demo-ui/` (mở thẳng không cần đăng nhập/JWT), đúng theo layout 2 tab đã chốt.
* **Tab 1 — Monitor (Auto-Annotation & Giám sát hiệu năng)**:
  * Chọn model Nuclio (`GET /api/lambda/functions`), chọn hoặc upload nhanh Dataset mới (gọi `/api/v1/tasks/` + `/images/` hoặc import ZIP).
  * Hiển thị danh sách ảnh trong Dataset, nút chạy thử 1 ảnh (`POST /api/lambda/functions/{func_id}`), nút chạy toàn tập (`POST /api/lambda/requests`) và nút Hủy (`DELETE /api/lambda/requests/{id}`).
  * Khung Monitor realtime: thanh tiến độ `X / N ảnh`, tổng thời gian, thời gian trung bình/ảnh, ước tính còn lại, VRAM trung bình/ảnh & tổng thể, RAM trung bình/ảnh & tổng thể.
  * Canvas hiển thị ảnh (`GET /api/v1/images/{id}/file/`) vẽ đè bounding box/polygon + transcription + confidence, song song với khung JSON chuẩn `Mẫu json` và nút tải JSON / Export ZIP.
* **Tab 2 — API Tester & Native Functions**:
  * Danh sách 12 API endpoint (7 Lambda + 5 Functions), bấm chọn để điền sẵn payload mẫu, gửi request và xem HTTP status, latency (ms), JSON response.
  * Form đăng ký Native Function (`POST /api/functions`), xóa function (`DELETE /api/functions/{id}`) và hiển thị ảnh preview (`GET /api/functions/{id}/preview`).
* **Kiểm thử & Checkpoint**: Kiểm tra `jj status` xác nhận 0 file thay đổi trong `frontend/`; kiểm tra kết nối CORS với backend; tạo checkpoint `jj`.

### Unit M7: Tài liệu hướng dẫn và Kiểm thử tổng thể

* **Mục tiêu**: Hoàn thiện tài liệu vận hành, mở rộng model và kiểm thử hồi quy toàn hệ thống.
* **Công việc**:
  1. Tạo `nuclio/README.md`: hướng dẫn chạy Nuclio serverless, triển khai `paddleocr-vietocr`, và các bước đăng ký thêm model AI mới.
  2. Tạo `docs/ai-api-demo-guide.md`: hướng dẫn demo từng API endpoint (`/api/lambda/...` và `/api/functions/...`) qua UI Demo và `curl` kèm payload/response mẫu.
  3. Chạy lại toàn bộ test suite tại `backend/` (`python -m pytest -q`) để xác nhận toàn bộ test cũ và test mới đều pass.
* **Checkpoint cuối**: `jj describe -m "docs: add Nuclio runbook, model registration guide, and AI API demo guide" && jj new`

---

## 5. Tiêu chí nghiệm thu cuối cùng

1. Thư mục `frontend/` hoàn toàn nguyên vẹn, không có thay đổi nào.
2. Toàn bộ các API `/api/v1/` và bộ test nền hiện có vẫn hoạt động bình thường.
3. Mọi cụm API mới (`lambda_ai`, `functions`, `nuclio`) đều có unit test riêng và pass `pytest`.
4. Dữ liệu dataset lưu tập trung trong `STORAGE_DIR` (`backend/storage/`), không phát sinh nơi lưu tạm dư thừa.
5. JSON đầu ra khớp 100% cấu trúc `Mẫu json` (`id`, `image_file_name`, `kind`, `shape`, `points`, `bbox`, `transcription`, `confidence`).
6. UI Demo chạy trực tiếp không cần Auth/JWT, hiển thị đầy đủ tiến trình gán nhãn, tốc độ trung bình/ảnh, và RAM/VRAM trung bình/ảnh lẫn tổng thể.
7. Toàn bộ quá trình triển khai có checkpoint commit `jj` rõ ràng sau mỗi Unit.
