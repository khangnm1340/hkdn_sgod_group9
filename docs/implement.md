# Đặc tả Kỹ thuật & Hướng dẫn Triển khai (`implement.md`)

Tài liệu này là bản đặc tả kỹ thuật chi tiết hóa từ `plan.md` và đối chiếu trực tiếp với cấu trúc codebase hiện tại của **Label Space** (`backend/`), nhằm giúp AI Agent triển khai chính xác từng Implementation Unit (**M0 → M7**) mà không làm thay đổi các API `/api/v1/` sẵn có hay thư mục `frontend/`.

---

## 1. Quy ước tích hợp với Codebase hiện tại

Trước khi viết mã cho từng Unit, AI Agent cần bám sát các thành phần nền đã tồn tại trong `backend/` để tái sử dụng đồng bộ:

| Thành phần cần dùng lại | Đường dẫn trong codebase | Cách sử dụng trong module AI mới |
| :--- | :--- | :--- |
| Lưu trữ file local / memory | `backend/store/objects.py` | Dùng `get_store()`, `key("annotations", ...)`, `key_of(image["storage"])` để đọc bytes ảnh gốc và ghi snapshot JSON; không tự tạo thư mục ngoài `STORAGE_DIR` (`backend/storage/`). |
| ID & thời gian chuẩn | `backend/store/db.py` | Dùng `new_id()`, `now()`, `as_uuid()` cho khóa chính UUID và timestamp. |
| Truy vấn Task, Image, Annotation | `backend/datasets/repo.py` | Dùng `get_task()`, `image_list()`, `get_image()`, `new_annotation_doc()`, `insert_annotations()`, `delete_annotations()`, `touch()`. |
| Hằng số loại nhãn | `backend/datasets/constants.py` | Dùng `Kind.OCR` (`"ocr"`), `Kind.FACE` (`"face"`), `Kind.values`. |
| Kiểm tra hình học | `backend/annotations/geometry.py` | Dùng `validate_shape(shape, points, width, height)`, `GeometryError`, `RECTANGLE`, `POLYGON`. |
| Mẫu chạy nền ThreadPool | `backend/imports/rq.py` | Áp dụng đúng pattern `_pool = ThreadPoolExecutor(...)`, `connections.close_all()`, và `transaction.on_commit(...)` khi chạy Auto-Annotation. |
| Snapshot JSON annotation | `backend/imports/services.py` | Gọi `write_annotation_snapshots()` sau khi lưu annotation vào PostgreSQL. |
| Định tuyến gốc | `backend/config/urls.py` | Chỉ bổ sung `path("api/lambda/", include("lambda_ai.urls"))` và `path("api/functions/", include("functions.urls"))`. |

### Quy tắc Auth & Demo Mode

* Không xây dựng màn hình đăng nhập hay JWT cho UI Demo.
* Các ViewSet / APIView trong `lambda_ai` và `functions` đặt `permission_classes = [AllowAny]`.
* Khi UI Demo cần tạo Task hoặc upload Dataset qua các endpoint `/api/v1/` (nếu view yêu cầu `request.user`), chỉ định một user mặc định qua biến cấu hình `DEMO_DEFAULT_USER_EMAIL` ở lớp adapter của tính năng Demo/AI, tuyệt đối không sửa logic phân quyền gốc của `/api/v1/`.

---

## 2. Đặc tả Triển khai theo từng Unit (M0 → M7)

### Unit M0: Môi trường, nhánh `jj` và cấu hình nền

1. **Tạo nhánh làm việc**:
   * Kiểm tra `jj status` và tạo bookmark mới `feature/nuclio-ai-labeling`.
   * Chạy `python -m pytest -q` tại `backend/` để xác nhận toàn bộ 113 test nền hiện có đều pass trước khi sửa đổi.
2. **Cấu hình `backend/config/settings.py`**:
   * Bổ sung các biến sau vào `settings.py`:
     * `NUCLIO_HOST`: URL cổng Nuclio gateway ở môi trường local (cổng mặc định `8070`).
     * `NUCLIO_FUNCTION_TIMEOUT`: kiểu `int`, mặc định `60`.
     * `NUCLIO_LOCAL_FUNCTIONS`: dictionary fallback danh sách function cục bộ (bao gồm `paddleocr-vietocr`) khi Nuclio Dashboard chưa khởi động ở môi trường dev/test.
     * Cấu hình CORS cho phép origin của `demo-ui/`.
     * `DEMO_MODE`: mặc định `True` ở môi trường dev.
3. **Checkpoint**: Chạy lại `pytest -q` và commit `jj describe -m "chore(m0): setup nuclio config and demo env" && jj new`.

---

### Unit M1: Hạ tầng Nuclio Serverless & Model `paddleocr-vietocr`

1. **Cấu trúc thư mục tạo mới**:
   * `nuclio/docker-compose.nuclio.yml`
   * `nuclio/functions/paddleocr-vietocr/function.yaml`
   * `nuclio/functions/paddleocr-vietocr/main.py`
   * `nuclio/functions/paddleocr-vietocr/model_handler.py`
   * `nuclio/functions/paddleocr-vietocr/requirements.txt`
2. **Đặc tả `model_handler.py` (Ưu tiên độ phủ & độ chính xác tiếng Việt)**:
   * **Khởi tạo (`init_context`)**: Nạp một lần duy nhất vào `context.user_data.model` để tái sử dụng giữa các request:
     * **PaddleOCR Detector**: dùng `PP-OCRv4` (`det=True, rec=False, cls=False`) với cấu hình tăng độ phủ cho chữ nhỏ/nghiêng: `det_db_thresh=0.25`, `det_db_box_thresh=0.45`, `det_db_unclip_ratio=1.8`, `det_limit_side_len=1280`.
     * **VietOCR Recognizer**: dùng `vgg_transformer` (ưu tiên độ chính xác dấu thanh và dấu mũ tiếng Việt).
   * **Suy luận (`infer(image_bytes)`)**:
     * Giải mã ảnh RGB, chạy detection lấy các box (4 điểm `[x, y]`).
     * Sắp xếp box theo thứ tự đọc tự nhiên (trên xuống dưới, trái sang phải).
     * Crop từng vùng text kèm padding `2–4px` (clamp trong kích thước ảnh) để tránh cắt mất dấu tiếng Việt; với box nghiêng, thực hiện `warpPerspective` trước khi đưa vào `detector.predict(pil_crop, return_prob=True)`.
     * Đo thời gian bằng `time.perf_counter()`, RAM bằng `psutil.Process().memory_info().rss / (1024 * 1024)`, và VRAM bằng `torch.cuda.memory_allocated() / (1024 * 1024)` (trả `0.0` nếu không có GPU).
   * **Format JSON trả về từ Nuclio handler**:

```json
{
  "annotations": [
    {
      "kind": "ocr",
      "shape": "rectangle",
      "points": [[77.76, 59.86], [168.15, 190.85]],
      "transcription": "HÓA ĐƠN BÁN LẺ",
      "confidence": 0.962
    }
  ],
  "metrics": {
    "inference_ms": 145.32,
    "ram_mb": 420.5,
    "vram_mb": 1824.0
  }
}
```

1. **Unit test (`nuclio/functions/paddleocr-vietocr/test_model_handler.py`)**:
   * Mock model PaddleOCR/VietOCR để test độc lập logic crop padding, clamp biên ảnh, sắp xếp thứ tự box, tính `bbox`/`points`, và đo `metrics` không bị crash khi không có GPU.
2. **Checkpoint**: `jj describe -m "feat(nuclio): add nuclio setup and paddleocr-vietocr function" && jj new`.

---

### Unit M2: Chuẩn hóa JSON (`Mẫu json`) & Annotation Adapter

1. **Tạo app `backend/lambda_ai/`** (khai báo trong `INSTALLED_APPS`):
   * File `backend/lambda_ai/adapters.py`.
2. **Hàm bắt buộc phải có trong `adapters.py`**:
   * `compute_bbox(points: list[list[float]]) -> list[float]`: Trả `[r3(min_x), r3(min_y), r3(max_x - min_x), r3(max_y - min_y)]` (dùng `datasets.repo.r3` để làm tròn 3 chữ số).
   * `clamp_points(points: list[list[float]], width: int, height: int) -> list[list[float]]`: Giới hạn `0 <= x <= width` và `0 <= y <= height` trước khi gọi `annotations.geometry.validate_shape(shape, points, width, height)`.
   * `normalize_to_sample_json(raw_items: list[dict], image_file_name: str, width: int, height: int) -> list[dict]`: Chuyển kết quả từ Nuclio/Native Function sang danh sách object đúng chuẩn `Mẫu json`:

```json
{
  "id": "annotation-001",
  "image_file_name": "001_bill.jpg",
  "kind": "ocr",
  "shape": "rectangle",
  "points": [[77.76, 59.86], [168.15, 190.85]],
  "bbox": [77.76, 59.86, 90.39, 130.99],
  "transcription": "Nội dung tiếng Việt",
  "confidence": 0.939
}
```

* `save_auto_annotations(task_id: str, image: dict, normalized_items: list[dict], user_id: int, mode: str = "replace") -> int`:
  * Chạy trong `transaction.atomic()`.
  * Nếu `mode == "replace"`, gọi `datasets.repo.delete_annotations([image["_id"]])`.
  * Với mỗi item hợp lệ, gọi `datasets.repo.new_annotation_doc(..., source="auto")` (lưu `confidence` vào `attributes={"confidence": item["confidence"]}`).
  * Gọi `datasets.repo.insert_annotations(docs)`, `datasets.repo.touch(task_id)`, và `imports.services.write_annotation_snapshots(...)`.

1. **Unit test (`backend/lambda_ai/tests/test_adapters.py`)**:
   * Kiểm tra chuẩn hóa `ocr` (có `transcription`) và `face` (`transcription` phải là `None`/`null`).
   * Kiểm tra `rectangle` và `polygon`, kiểm tra clamp tọa độ vượt biên 1–2px, kiểm tra `confidence` nằm trong `[0.0, 1.0]`, kiểm tra lưu DB qua `save_auto_annotations` không lỗi.
2. **Checkpoint**: `jj describe -m "feat(lambda): add sample json normalizer and annotation adapter" && jj new`.

---

### Unit M3: Nhóm Lambda API — Functions & Inference trực tiếp

1. **Tạo `backend/lambda_ai/client.py`**:
   * Lớp `NuclioClient` gọi tới `settings.NUCLIO_HOST`.
   * Hỗ trợ `list_functions()`, `get_function(func_id)`, `invoke_function(func_id, image_bytes, payload=None)`.
   * Nếu Nuclio gateway không phản hồi ở local dev khi liệt kê function, fallback đọc danh sách từ `settings.NUCLIO_LOCAL_FUNCTIONS`. Khi `invoke_function` lỗi kết nối hoặc timeout, ném ngoại lệ rõ ràng để view trả HTTP `502` hoặc `504`.
2. **Tạo `backend/lambda_ai/views.py` và `backend/lambda_ai/urls.py`**:
   * `GET /api/lambda/functions` (`LambdaFunctionsListView`): Trả danh sách model/function (`id`, `name`, `kind`, `framework`, `description`, `labels`, `status`).
   * `GET /api/lambda/functions/{func_id}` (`LambdaFunctionDetailView`): Trả chi tiết 1 model; trả `404` nếu không tồn tại.
   * `POST /api/lambda/functions/{func_id}` (`LambdaFunctionInvokeView`):
     * Input hỗ trợ 2 cách: `{"image_id": "<uuid>", "save_to_db": false}` (đọc ảnh từ `STORAGE_DIR` qua `datasets.repo.get_image` + `get_store().get(...)`) **hoặc** multipart file upload `image` / chuỗi base64 `image_base64`.
     * Trả `200 OK`:

```json
{
  "function_id": "paddleocr-vietocr",
  "image_file_name": "001_bill.jpg",
  "annotations": [ ... ],
  "metrics": {
    "inference_ms": 145.32,
    "ram_mb": 420.5,
    "vram_mb": 1824.0
  }
}
```

1. **Unit test (`backend/lambda_ai/tests/test_lambda_functions_api.py`)**:
   * Mock `NuclioClient` bằng `unittest.mock.patch`.
   * Test `GET /api/lambda/functions` → 200.
   * Test `GET /api/lambda/functions/paddleocr-vietocr` → 200; ID lạ → 404.
   * Test `POST /api/lambda/functions/paddleocr-vietocr` với `image_id` hợp lệ, `image_id` không tồn tại (404), và Nuclio timeout (504/502).
2. **Checkpoint**: `jj describe -m "feat(lambda): implement lambda functions list, detail and invoke APIs" && jj new`.

---

### Unit M4: Nhóm Lambda API — Auto-Annotation toàn tập & Giám sát hiệu năng

1. **Tạo model `LambdaRequest` trong `backend/lambda_ai/models.py`** (và chạy `makemigrations lambda_ai`):
   * `id`: `UUIDField(primary_key=True, default=new_id)`
   * `function_id`: `CharField(max_length=128)`
   * `task`: `ForeignKey("datasets.Task", on_delete=models.CASCADE, related_name="lambda_requests")`
   * `status`: `CharField(max_length=24)` (`queued`, `started`, `finished`, `failed`, `cancelled`)
   * `total_images`: `IntegerField(default=0)`
   * `processed_images`: `IntegerField(default=0)`
   * `progress`: `FloatField(default=0.0)`
   * `message`: `TextField(blank=True, default="")`
   * `save_to_db`: `BooleanField(default=True)`
   * `cleanup`: `BooleanField(default=False)`
   * `metrics`: `JSONField(default=dict)` — lưu:
     `total_time_sec`, `avg_time_per_image_sec`, `eta_sec`, `avg_vram_mb`, `peak_vram_mb`, `total_vram_mb`, `avg_ram_mb`, `peak_ram_mb`, `total_ram_mb`.
   * `result_key`: `CharField(max_length=512, blank=True, default="")` — key file JSON tổng hợp trong `STORAGE_DIR` (ví dụ `annotations/lambda_{rq_id}.json`).
   * `created_at`, `started_at`, `finished_at`: `DateTimeField`.
2. **Worker nền (`backend/lambda_ai/runner.py`)**:
   * Tham chiếu `imports/rq.py`: dùng `ThreadPoolExecutor(max_workers=2)` và `transaction.on_commit(...)` (hỗ trợ `settings.REQUESTS_SYNC=True` trong test).
   * Trước mỗi ảnh, truy vấn lại `status` của `LambdaRequest`: nếu đã chuyển sang `"cancelled"`, dừng vòng lặp ngay và giữ nguyên các kết quả đã xử lý.
   * Sau mỗi ảnh, cập nhật `processed_images`, `progress = processed_images / total_images`, và cập nhật lại toàn bộ các chỉ số trung bình & tổng thể trong `metrics`.
   * Khi hoàn tất, ghi toàn bộ danh sách JSON chuẩn `Mẫu json` vào `STORAGE_DIR` tại `result_key`.
3. **Endpoints trong `backend/lambda_ai/views.py` & `urls.py`**:
   * `GET /api/lambda/requests`: Danh sách request sắp xếp theo `-created_at`.
   * `GET /api/lambda/requests/{id}`: Trả chi tiết trạng thái, tiến độ, `metrics`, và `results` (đọc từ `result_key` khi đã có kết quả để UI Demo hiển thị & tải về).
   * `POST /api/lambda/requests`: Payload `{"function": "paddleocr-vietocr", "task": "<task_uuid>", "cleanup": false, "save_to_db": true}` → tạo `LambdaRequest`, kích hoạt worker, trả `202 Accepted`.
   * `DELETE /api/lambda/requests/{id}`: Nếu `status` là `queued` hoặc `started`, đặt `status = "cancelled"` và trả `200`/`204`; nếu đã `finished`/`failed`/`cancelled`, trả `409 Conflict`.
4. **Unit test (`backend/lambda_ai/tests/test_lambda_requests_api.py`)**:
   * Tạo Task có 3 ảnh giả (dùng `datasets.repo.png_bytes`), gọi `POST /api/lambda/requests` (với `REQUESTS_SYNC=True` và mock `NuclioClient`).
   * Kiểm tra `GET /api/lambda/requests/{id}` có `status == "finished"`, `processed_images == 3`, đầy đủ các trường `metrics` (`avg_time_per_image_sec`, `avg_vram_mb`, `avg_ram_mb`, `total_vram_mb`, `total_ram_mb`) và `results` đúng `Mẫu json`.
   * Kiểm tra `DELETE /api/lambda/requests/{id}` khi đang `queued` chuyển sang `cancelled`, và gọi lại khi đã `finished` trả `409`.
5. **Checkpoint**: `jj describe -m "feat(lambda): implement lambda auto-annotation requests and metrics" && jj new`.

---

### Unit M5: Nhóm Functions API (`/api/functions/...`) — Quản lý Native Functions

1. **Tạo app `backend/functions/`** (khai báo trong `INSTALLED_APPS`, gắn route `path("api/functions/", include("functions.urls"))` trong `backend/config/urls.py`).
2. **Model `NativeFunction` (`backend/functions/models.py`)**:
   * `id`: `UUIDField(primary_key=True, default=new_id)`
   * `name`: `CharField(max_length=128, unique=True)`
   * `provider`: `CharField(max_length=64, default="native")`
   * `url`: `URLField(max_length=512)`
   * `kind`: `CharField(max_length=32, default=Kind.OCR)`
   * `description`: `TextField(blank=True, default="")`
   * `labels`: `JSONField(default=list)`
   * `preview_key`: `CharField(max_length=512, blank=True, default="")` (lưu ảnh preview tại `STORAGE_DIR/functions/{id}_preview.png` nếu upload).
   * `created_at`, `updated_at`: `DateTimeField`.
3. **Endpoints (`backend/functions/views.py` & `urls.py`) gắn `@extend_schema(operation_id=...)`**:
   * `GET /api/functions` → `operation_id="functions_list"`
   * `POST /api/functions` → `operation_id="functions_create"` (hỗ trợ cả JSON và multipart upload kèm `preview` image)
   * `GET /api/functions/{id}` → `operation_id="functions_retrieve"`
   * `DELETE /api/functions/{id}` → `operation_id="functions_destroy"`
   * `GET /api/functions/{id}/preview` → `operation_id="functions_retrieve_preview"` (trả `HttpResponse(img_bytes, content_type="image/png")`; nếu chưa có `preview_key`, trả ảnh PNG placeholder mặc định hợp lệ).
4. **Unit test (`backend/functions/tests/test_functions_api.py`)**:
   * Test đầy đủ 5 endpoint: tạo mới (201), tạo trùng tên hoặc thiếu `url` (400), lấy danh sách (200), lấy chi tiết (200), lấy preview (200, `Content-Type: image/png`), xóa (204) và GET lại (404).
5. **Checkpoint**: `jj describe -m "feat(functions): implement native functions CRUD and preview APIs" && jj new`.

---

### Unit M6: UI Demo Độc Lập (`demo-ui/`, không đụng `frontend/`)

1. **Cấu trúc thư mục `demo-ui/` ở root repo**:
   * `demo-ui/index.html`
   * `demo-ui/styles.css`
   * `demo-ui/app.js`
2. **Yêu cầu giao diện (vào thẳng không Login/Auth)**:
   * Thanh header hiển thị trạng thái kết nối Nuclio & Backend local (cổng `8000`) và 2 tab chuyển đổi: **Monitor** và **API Tester & Native Functions**.
   * **Tab Monitor**:
     * Cột trái: Chọn model (`GET /api/lambda/functions`), chọn Task/Dataset có sẵn hoặc Upload Dataset mới (`POST /api/v1/tasks/` + `POST /api/v1/tasks/{id}/images/`), danh sách ảnh (`GET /api/v1/tasks/{id}/images/`), nút `[Chạy thử 1 ảnh]` (`POST /api/lambda/functions/{id}`).
     * Cột phải trên: Nút `[▶ Auto-Annotate]` (`POST /api/lambda/requests`), `[■ Hủy]` (`DELETE /api/lambda/requests/{id}`), thanh tiến độ `X / N ảnh` (polling `GET /api/lambda/requests/{id}` mỗi `1000ms`), 2 khối thẻ hiển thị **Tốc độ xử lý** (Tổng TG, TB/ảnh, Còn lại) và **Tài nguyên tiêu thụ** (VRAM TB/ảnh, VRAM Tổng, RAM TB/ảnh, RAM Tổng).
     * Cột phải dưới: HTML5 `<canvas>` vẽ ảnh gốc (`GET /api/v1/images/{id}/file/`) kèm bounding box/polygon + nhãn `transcription` + `confidence`, khung JSON chuẩn `Mẫu json`, và nút `[Tải JSON chuẩn]` / `[Export Dataset ZIP]`.
   * **Tab API Tester & Native Functions**:
     * Danh sách 12 endpoint cần test (7 Lambda + 5 Functions), click vào tự điền method, URL và body mẫu vào khung Inspector để gửi request và xem HTTP Status, thời gian phản hồi (ms) và JSON Response.
     * Form đăng ký Native Function (`POST /api/functions`), bảng danh sách kèm nút xóa (`DELETE /api/functions/{id}`), và khung hiển thị ảnh từ `GET /api/functions/{id}/preview`.
3. **Kiểm tra & Checkpoint**:
   * Chạy `jj status` xác nhận **không có bất kỳ file nào trong `frontend/` bị sửa đổi**.
   * Commit `jj describe -m "feat(demo-ui): add standalone AI auto-annotation demo UI" && jj new`.

---

### Unit M7: Tài liệu vận hành & Kiểm thử tổng thể

1. **Tạo `nuclio/README.md`**:
   * Hướng dẫn dựng Nuclio serverless bằng Docker Compose.
   * Hướng dẫn build & deploy function `paddleocr-vietocr`.
   * Hướng dẫn từng bước **đăng ký thêm một model AI mới**: cấu trúc `function.yaml`, hợp đồng input/output JSON (`annotations` + `metrics`), cách deploy lên Nuclio hoặc đăng ký qua `POST /api/functions`.
2. **Tạo `docs/ai-api-demo-guide.md`**:
   * Hướng dẫn chạy Backend + Nuclio + `demo-ui/`.
   * Tài liệu demo từng API trong 12 endpoint (`/api/lambda/...` và `/api/functions/...`) kèm câu lệnh `curl` mẫu và JSON response mẫu.
3. **Kiểm thử hồi quy toàn hệ thống**:
   * Chạy `cd backend && python -m pytest -q`, xác nhận toàn bộ test nền cũ và toàn bộ test mới của `lambda_ai`, `functions`, `nuclio` đều PASS.
4. **Checkpoint cuối**: `jj describe -m "docs: add Nuclio runbook, model registration guide, and AI API demo guide" && jj new`.

---

## 3. Bảng theo dõi tiến độ dành cho AI Agent

AI Agent cập nhật trạng thái vào bảng dưới đây sau khi hoàn tất mỗi Unit và tạo checkpoint commit `jj`:

| Unit | Nội dung chính | Trạng thái | Kết quả `pytest` | `jj` Revision / Commit |
| :--- | :--- | :--- | :--- | :--- |
| M0 | Setup nhánh `jj`, baseline test, cấu hình Nuclio & Demo | Done | 147 passed, 36 subtests passed | `chore(m0): cấu hình môi trường Nuclio và Demo Mode` |
| M1 | Hạ tầng Nuclio & Model `paddleocr-vietocr` | Done | 3 passed (nuclio) | `feat(m1): thêm hạ tầng Nuclio và model paddleocr-vietocr` |
| M2 | Chuẩn hóa `Mẫu json` & Annotation Adapter | Done | 3 passed (`test_adapters.py`) | `feat(m2): thêm bộ chuẩn hóa Mẫu json và adapter lưu annotation` |
| M3 | Lambda API: Functions & Inference trực tiếp | Done | 6 passed (`test_lambda_functions.py`) | `feat(m3): thêm Lambda API functions và inference trực tiếp` |
| M4 | Lambda API: Auto-Annotation toàn tập & Metrics RAM/VRAM | Done | 2 passed (`test_lambda_requests.py`) | `feat(m4): thêm Auto-Annotation nền và giám sát RAM/VRAM` |
| M5 | Functions API: Native Functions CRUD & Preview | Done | 2 passed (`test_functions_api.py`) | `feat(m5): thêm Functions API quản lý Native Functions` |
| M6 | UI Demo độc lập (`demo-ui/`, không sửa `frontend/`) | Pending | - | - |
| M6 | UI Demo độc lập (`demo-ui/`, không sửa `frontend/`) | Done | `frontend/` nguyên vẹn | `feat(m6): thêm giao diện Demo UI độc lập (Monitor & API Tester)` |
| M7 | Tài liệu `README`, `ai-api-demo-guide.md` & Test tổng thể | Done | 160 passed, 36 subtests passed | `docs: add Nuclio runbook, model registration guide, and AI API demo guide` |
