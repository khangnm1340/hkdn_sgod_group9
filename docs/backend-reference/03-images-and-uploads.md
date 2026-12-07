# Images and Uploads

## API Endpoints

- `GET /api/v1/tasks/{task_id}/images/` — liệt kê ảnh trong task theo thứ tự.
- `POST /api/v1/tasks/{task_id}/images/` — tải một hoặc nhiều ảnh JPG/PNG qua multipart `files`.
- `GET /api/v1/tasks/{task_id}/images/{ordinal}/` — lấy ảnh theo vị trí 0-based cùng annotations đã lưu.
- `GET /api/v1/images/{image_id}/file/` — tải nội dung ảnh gốc.
- `DELETE /api/v1/images/{image_id}/` — người tạo task xóa ảnh.
- `POST /api/v1/tasks/{task_id}/dataset/uploads/` — bắt đầu upload theo chunk kiểu TUS; gửi `Upload-Length`, `Upload-Metadata`.
- `HEAD`, `GET`, `PATCH`, `DELETE /api/v1/uploads/{upload_id}/` — kiểm tra offset, tiếp tục gửi chunk, hoặc hủy upload.

Người tạo task có thể upload và quản lý ảnh. Assignee chỉ truy cập ảnh thuộc job được giao; tài khoản khác không truy cập được ảnh.

## Models

- **Media** (`media`): metadata ảnh trong PostgreSQL; `id`, `dataset`, `order`, `original_filename`, `width`, `height`, `mime_type`, `size_bytes`, `sha256`, `file_path`, `job`, `uploaded_by`, `import_batch_id`, `created_at`.
- **Upload** (`uploads`): trạng thái upload tạm; `id`, `owner`, `task`, `filename`, `length`, `storage_key`, `created_at`, `updated_at`, `expires_at`. Các byte của ảnh/ZIP nằm trong local storage; database chỉ giữ metadata và đường dẫn.
