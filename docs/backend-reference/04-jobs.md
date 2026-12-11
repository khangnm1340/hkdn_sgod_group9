# Jobs

## API Endpoints

- `GET /api/v1/jobs/` — liệt kê job người dùng được phép xem; có thể lọc bằng `dataset`.
- `POST /api/v1/jobs/` — tạo job theo task, người được giao và số ảnh.
- `GET /api/v1/jobs/{job_id}/` — xem thông tin job.
- `PATCH /api/v1/jobs/{job_id}/` — cập nhật status; người tạo task có thể đổi assignee.
- `GET /api/v1/jobs/{job_id}/images/` — xem danh sách ảnh của job.
- `GET /api/v1/jobs/{job_id}/export/` — tải export đồng bộ cho ảnh của job.
- `POST /api/v1/jobs/{job_id}/dataset/export/` — bắt đầu export nền cho job.
- `POST /api/v1/jobs/{job_id}/annotations/import/` — import annotations vào phạm vi job.

Người tạo task nhìn thấy toàn bộ job trong task. Assignee chỉ nhìn thấy và cập nhật job được giao. Không có trường stage hoặc role reviewer; status gồm `in_progress` và `completed`.

## Models

- **Job** (`jobs`): `id`, `dataset`, `seq`, `assignee`, `status`, `quantity`, `created_by`, `created_at`, `updated_at`. Ràng buộc số thứ tự job là duy nhất trong một task; mỗi job chia một phần ảnh của task cho một assignee.
