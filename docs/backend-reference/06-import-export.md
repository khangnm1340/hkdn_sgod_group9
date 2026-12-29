# Import and Export

## API Endpoints

Import dataset và upload theo chunk chỉ dành cho người tạo task. Import/export annotation trong job cho phép người tạo task hoặc assignee của job.

- `GET /api/v1/server/annotation/formats/` — liệt kê format import/export đang hỗ trợ.
- `POST /api/v1/imports/validate/` — kiểm tra ZIP hoặc ảnh trước khi tạo task theo luồng validate/confirm.
- `GET /api/v1/imports/{import_id}/` — xem báo cáo validate.
- `POST /api/v1/imports/{import_id}/confirm/` — xác nhận gói hợp lệ và tạo task.
- `POST /api/v1/tasks/{task_id}/dataset/import/?format=...` — bắt đầu import ZIP hoặc một ảnh; nhận file multipart hoặc `upload_id` đã gửi theo chunk.
- `POST /api/v1/tasks/{task_id}/dataset/export/?format=...&save_images=...` — bắt đầu export nền.
- `GET /api/v1/tasks/{task_id}/dataset/download/?rq_id=...` — tải ZIP khi export đã hoàn tất.
- `GET /api/v1/requests/` và `GET /api/v1/requests/{rq_id}/` — xem trạng thái/progress của tác vụ nền.
- `POST /api/v1/requests/{rq_id}/cancel/` — hủy tác vụ nền còn chạy.
- `GET /api/v1/datasets/{dataset_id}/export/` — export đồng bộ theo route tương thích; `include_images=false` trả JSON annotations.

## Models

- **ImportBatch** (`import_batches`): gói đã validate trước khi được xác nhận; `id`, `user`, `dataset_name`, `original_filename`, `status`, `report`, `staged_key`, `dataset`, `created_at`, `expires_at`, `confirmed_at`.
- **BackgroundRequest** (`requests`): tiến trình import/export nền; `id`, `owner`, `status`, `progress`, `message`, `op_type`, `target`, `task`, `job_id`, `format`, `save_images`, `filename`, các mốc thời gian, `staged_key`, `result_key`, `result_id`, `report`.
- File ZIP, ảnh và file export được lưu ở local storage; các trường `*_key` trỏ tới file, không chứa nội dung file trong database.
