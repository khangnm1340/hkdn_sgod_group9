# Task và Dataset

## Requirements

- Bắt đầu MVP bằng tạo **Task**; không tạo Project trước. `Task` là tên nghiệp vụ của `Dataset`.
- Người tạo task có thể tạo, xem, tìm kiếm và xóa task; người được giao job có thể truy cập task đó.
- Task chứa tên, mô tả, labels và các bộ đếm ảnh/annotation/job.
- Tạo task cho phép bắt đầu với labels rỗng; import đầu tiên có thể bổ sung labels lấy từ dữ liệu.
- Xóa task chỉ dành cho người tạo task và bị từ chối khi task đang có import/export nền đang chạy.
- Tài nguyên không thuộc người tạo task hoặc assignee trả 404 để không tiết lộ sự tồn tại.

## API Endpoints

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `GET` | `/api/v1/tasks/` | Danh sách task của user; hỗ trợ `?search=` và pagination | Có |
| `POST` | `/api/v1/tasks/` | Tạo task: `name` bắt buộc (tối đa 150 ký tự), `description` tùy chọn, `labels` tùy chọn | Có |
| `GET` | `/api/v1/tasks/{task_id}/` | Chi tiết task và thống kê | Thành viên |
| `DELETE` | `/api/v1/tasks/{task_id}/` | Xóa task và dữ liệu/file liên quan; chỉ người tạo; `409` nếu có request nền đang chạy | Người tạo task |
| `GET` | `/api/v1/datasets/` | Alias dataset: danh sách task do user tạo hoặc có job được giao | Có |
| `GET` | `/api/v1/datasets/{dataset_id}/` | Alias chi tiết task | Người tạo/assignee |
| `GET` | `/api/v1/datasets/{dataset_id}/export/` | Export trực tiếp dataset; dùng query `include_images=true/false` | Người tạo/assignee |
| `POST` | `/api/v1/datasets/{dataset_id}/annotations/import/` | Import file annotation JSON; `mode=merge` hoặc `replace` | Người tạo task |

### Cấu trúc label

Mỗi label có `name`, `shape` (`any` hoặc `rectangle`) và `color` dạng `#rrggbb`. Label name không rỗng, tối đa 60 ký tự và không trùng nhau (không phân biệt hoa thường); tối đa 50 labels.

## Models

### `datasets.Dataset` — bảng `datasets`

| Trường | Ý nghĩa |
| --- | --- |
| `id` | UUID task |
| `name` | Tên task, tối đa 150 ký tự |
| `description` | Mô tả |
| `labels` | Danh sách label dạng JSON |
| `created_by` | User tạo task |
| `created_at`, `updated_at` | Thời gian tạo/cập nhật |
| `job_seq` | Số thứ tự job cuối đã cấp |
| `media_seq` | Số thứ tự ảnh cuối đã cấp |

## Quan hệ và phạm vi

- Một task có ảnh (`Media`), job và annotation. Quyền truy cập suy ra từ `Dataset.created_by` và `Job.assignee`.
- Task metadata nằm trong PostgreSQL; file ảnh và export nằm trong local storage.
- Không có model `Project` trong luồng MVP hiện tại.
