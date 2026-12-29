# Job và phân công

## Requirements

- Người tạo task chia các ảnh chưa được giao thành các job và gán cho user đang hoạt động.
- Mỗi job là một phần ảnh của task, có số thứ tự, status và quantity.
- Quantity phải từ 1 đến 100 và không vượt số ảnh còn chưa được giao.
- Không tạo role khi gán job; quyền assignee được suy ra từ `Job.assignee`.
- Người tạo task có thể tạo job và đổi assignee; người tạo hoặc assignee có thể cập nhật status job.
- Người tạo task và assignee có thể xem job và ảnh; tài khoản khác nhận 404.

## API Endpoints

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `GET` | `/api/v1/users/?search=` | Danh sách user đang active cho hộp chọn assignee; tối đa 200 | Có |
| `GET` | `/api/v1/jobs/?dataset={task_id}` | Danh sách job; có thể lọc theo task | Thành viên |
| `POST` | `/api/v1/jobs/` | Tạo job: `dataset`, `assignee`, `quantity` | Người tạo task |
| `GET` | `/api/v1/jobs/{job_id}/` | Chi tiết job, assignee, status, tiến độ và quyền hiện tại | Người tạo/assignee |
| `PATCH` | `/api/v1/jobs/{job_id}/` | Cập nhật `status`; người tạo task mới được cập nhật `assignee` | Người tạo/assignee |
| `GET` | `/api/v1/jobs/{job_id}/images/` | Ảnh trong job | Người tạo/assignee |
| `GET` | `/api/v1/jobs/{job_id}/export/?include_images=` | Export trực tiếp ảnh/annotation của job | Người tạo/assignee |
| `POST` | `/api/v1/jobs/{job_id}/annotations/import/` | Import JSON vào ảnh thuộc job | Người tạo/assignee |
| `POST` | `/api/v1/jobs/{job_id}/dataset/export/` | Bắt đầu export job dạng background request | Người tạo/assignee |

### Giá trị trạng thái

- `status`: `in_progress`, `completed`.
- Tạo job thất bại nếu không đủ ảnh chưa phân công; API trả lỗi validation.

## Models

### `datasets.Job` — bảng `jobs`

| Trường | Ý nghĩa |
| --- | --- |
| `id` | UUID job |
| `dataset` | Task chứa job |
| `seq` | Số thứ tự job trong task; unique cùng `dataset` |
| `assignee` | User được giao |
| `status` | Trạng thái xử lý job |
| `quantity` | Số ảnh được giao |
| `created_by`, `created_at`, `updated_at` | Người tạo và thời gian |

## Quan hệ dữ liệu

- `Media.job` trỏ đến job hiện tại của ảnh; ảnh chưa phân công có `job = null`.
- Job thuộc một task và được giao cho một user.
- Một task có thể có nhiều job; sequence tăng theo `Dataset.job_seq`.
