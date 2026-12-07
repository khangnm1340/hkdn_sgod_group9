# Import, export và request nền

## Requirements

- Import dataset vào task đã tạo từ một ZIP hoặc một ảnh JPG/PNG; ảnh lẻ được bọc thành ZIP Label Space.
- Validate archive/path/image/annotation trước khi ghi; file nguy hiểm, sai format, label không khớp hoặc geometry sai phải trả report/lỗi.
- Import/export dataset và job dùng request nền có trạng thái/progress; client poll request tới khi hoàn tất/thất bại.
- Export có thể gồm ảnh và annotation hoặc annotation-only tùy format/endpoint; export ZIP được tải qua request result URL.
- Có hỗ trợ format: `Label Space 1.0`, `COCO 1.0`, `CVAT 1.1`, `YOLO 1.1`, `Pascal VOC 1.1`, `ICDAR Localization 1.0`, `WiderFace 1.0`.
- Batch validate/confirm cũ vẫn tồn tại: người dùng upload archive, xem report rồi xác nhận tạo task.

## API Endpoints

### Luồng chính: import/export cho task

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `POST` | `/api/v1/tasks/{task_id}/dataset/import/?format=&filename=&upload_id=` | Bắt đầu import multipart `file` hoặc file đã chunk-upload; trả `rq_id` (`202`) | Người tạo task |
| `POST` | `/api/v1/tasks/{task_id}/dataset/export/?format=&save_images=&filename=` | Bắt đầu export; trả `rq_id` và `reused` | Thành viên |
| `GET` | `/api/v1/tasks/{task_id}/dataset/download/?rq_id=` | Tải ZIP khi export hoàn tất | Chủ request + thành viên task |
| `GET` | `/api/v1/server/annotation/formats/` | Liệt kê importer/exporter khả dụng và format `auto` | Có |
| `GET` | `/api/v1/server/about/` | Thông tin backend, database và storage đang chạy | Có |

### Poll và hủy request

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `GET` | `/api/v1/requests/` | Danh sách request của user hiện tại | Có |
| `GET` | `/api/v1/requests/{rq_id}/` | Trạng thái, progress, operation, result URL/report | Chủ request |
| `POST` | `/api/v1/requests/{rq_id}/cancel/` | Hủy request đang queued/started | Chủ request |
| `POST` | `/api/v1/jobs/{job_id}/dataset/export/?format=&save_images=&filename=` | Bắt đầu export chỉ với ảnh trong job | Thành viên |

Trạng thái request: `queued`, `started`, `finished`, `failed`. Request bị giới hạn thời gian; kết quả/file staging hết hạn sẽ được dọn. Export không đổi task có thể được tái sử dụng nếu file còn hợp lệ.

### Batch validate/confirm còn trong backend

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `POST` | `/api/v1/imports/validate/` | Multipart `dataset_name` cùng `file` (ZIP) hoặc `files` (nhiều ảnh và tùy chọn một JSON annotation); validate và trả report | Có |
| `GET` | `/api/v1/imports/{import_id}/` | Xem kết quả batch của chính user | Chủ batch |
| `POST` | `/api/v1/imports/{import_id}/confirm/` | Xác nhận batch hợp lệ, tùy chọn description/labels; tạo task và dữ liệu | Chủ batch |

## Models

### `imports.ImportBatch` — bảng `import_batches`

| Trường | Ý nghĩa |
| --- | --- |
| `id`, `user` | UUID batch và chủ sở hữu |
| `dataset_name`, `original_filename` | Tên task dự kiến và file gốc |
| `status`, `report` | `validated`, `failed`, `imported` và kết quả kiểm tra JSON |
| `staged_key` | Key file tạm trong local storage |
| `dataset` | Task được tạo sau confirm, nullable |
| `created_at`, `expires_at`, `confirmed_at` | Vòng đời batch |

### `imports.BackgroundRequest` — bảng `requests`

Lưu chủ request, status/progress/message, loại operation, task/job đích, format, tùy chọn save images, filename, thời gian, staging/result key và report. Công việc chạy trong thread pool của Django process; không dùng MongoDB/Redis làm nơi lưu request trong MVP này.

## Kết quả export

Request trả `rq_id`; client poll `/requests/{rq_id}/`. Khi `finished`, dùng `result_url` hoặc endpoint download tương ứng để lấy ZIP. Endpoint GET export trực tiếp `/datasets/{id}/export/` và `/jobs/{id}/export/` cũng đang được duy trì.
