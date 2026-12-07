# Tasks

## API Endpoints

- `GET /api/v1/tasks/` — liệt kê task người dùng có quyền truy cập; hỗ trợ `search` và phân trang.
- `POST /api/v1/tasks/` — tạo task với `name`, `description`, `labels`.
- `GET /api/v1/tasks/{task_id}/` — xem task và thống kê.
- `DELETE /api/v1/tasks/{task_id}/` — người tạo task xóa task cùng dữ liệu liên quan.
- `GET /api/v1/datasets/` và `GET /api/v1/datasets/{dataset_id}/` — các route tương thích, cùng trỏ tới dữ liệu task.

## Models

- **Dataset** (`datasets`): bảng task chính; `id`, `name`, `description`, `labels` (JSON), `created_by`, `created_at`, `updated_at`, `job_seq`, `media_seq`. Một task có media, jobs và annotations liên quan. Người tạo task truy cập toàn bộ; assignee truy cập task qua job được giao.
- Quyền truy cập task suy ra từ `Dataset.created_by` và assignee của job; không có bảng thành viên hoặc role cấp task.
