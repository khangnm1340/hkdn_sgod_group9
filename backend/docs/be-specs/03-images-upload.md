# Ảnh và upload trực tiếp

## Requirements

- Ảnh thuộc về một Task và có thứ tự ổn định trong task.
- Chỉ người tạo task có thể upload trực tiếp; assignee làm annotation trên ảnh trong job được giao.
- Upload trực tiếp nhận một hoặc nhiều ảnh JPG/PNG qua multipart `files`.
- Backend kiểm tra tất cả ảnh trước khi ghi dữ liệu; nếu một file không hợp lệ thì không tạo một phần danh sách ảnh.
- Lưu metadata trong PostgreSQL, bytes trong local `STORAGE_DIR`; ghi checksum SHA-256, kích thước và kích thước pixel.
- Có endpoint lấy ảnh theo ordinal kèm annotation đã lưu và endpoint phát bytes ảnh cho editor.

## API Endpoints

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `GET` | `/api/v1/tasks/{task_id}/images/` | Liệt kê ảnh theo thứ tự trong task | Thành viên |
| `POST` | `/api/v1/tasks/{task_id}/images/` | Multipart `files`: một hoặc nhiều JPG/PNG; trả ảnh vừa tạo và `task_status` | Người tạo task |
| `GET` | `/api/v1/tasks/{task_id}/images/{ordinal}/` | Lấy ảnh theo vị trí zero-based cùng các annotation và thông tin điều hướng trước/sau | Thành viên |
| `GET` | `/api/v1/images/{image_id}/file/` | Trả bytes ảnh gốc với MIME type phù hợp | Thành viên |
| `DELETE` | `/api/v1/images/{image_id}/` | Xóa ảnh, annotation và file; owner only | Owner |

### Kiểm tra upload trực tiếp

- Chỉ chấp nhận ảnh JPEG/PNG hợp lệ sau khi decode, không chỉ dựa vào phần mở rộng file.
- Mặc định tối đa 100 MB mỗi ảnh; cạnh ảnh tối đa mặc định 20.000 pixel.
- Tên file được lấy basename để bỏ đường dẫn do client gửi.
- Khi lưu file thành công nhưng insert metadata lỗi, file vừa ghi sẽ bị xóa để tránh file mồ côi.

### ZIP hoặc một ảnh lẻ

Endpoint `/api/v1/tasks/{task_id}/dataset/import/` nhận **một ZIP hoặc một ảnh JPG/PNG**. Ảnh lẻ được đóng gói thành ZIP định dạng Label Space rồi đi qua cùng pipeline import. Đây là luồng import dataset; khác với endpoint upload trực tiếp nhiều ảnh ở trên.

## Models

### `datasets.Media` — bảng `media`

| Trường | Ý nghĩa |
| --- | --- |
| `id`, `dataset` | UUID ảnh và task chứa ảnh |
| `order` | Vị trí thứ tự của ảnh trong task |
| `original_filename` | Tên file gốc |
| `width`, `height` | Kích thước ảnh theo pixel |
| `mime_type`, `size_bytes`, `sha256` | Định dạng, dung lượng và checksum |
| `file_path` | Key/đường dẫn tương đối trong local storage, không chứa bytes ảnh |
| `job` | Job được giao; null khi chưa được chia job |
| `uploaded_by`, `import_batch_id`, `created_at` | Nguồn upload và thời gian |

## Trạng thái task

Task trả `uploading` khi chưa có ảnh; chuyển `ready` sau khi có ảnh đầu tiên.
