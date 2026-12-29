# Chunk upload kiểu TUS

## Requirements

- Cho phép upload ZIP lớn theo từng chunk và tiếp tục từ offset server đã nhận sau khi mất kết nối.
- Client tạo upload với tổng chiều dài và metadata tên file, sau đó gửi từng chunk theo byte offset.
- Chỉ chủ upload được xem, tiếp tục hoặc hủy upload.
- Chỉ nhận ZIP hoặc ảnh JPG/PNG; mặc định giới hạn tổng file 25 GB và mỗi chunk 100 MB.
- Import chỉ được bắt đầu khi số byte nhận đúng `Upload-Length` và upload thuộc đúng task.
- Upload đang dở hết hạn sẽ bị dọn; khi import nhận file xong, upload record bị gỡ và file chuyển sang request import.

## API Endpoints

Các endpoint tạo upload dùng tiền tố `/api/v1/tasks/{task_id}/dataset/uploads/`; quản lý upload dùng `/api/v1/uploads/{upload_id}/`.

| HTTP | Endpoint | Header/body chính | Kết quả |
| --- | --- | --- | --- |
| `POST` | `/api/v1/tasks/{task_id}/dataset/uploads/` | `Tus-Resumable: 1.0.0`, `Upload-Length`, `Upload-Metadata: filename <base64>` | `201`, `Location`, JSON gồm `id`, `offset=0`, `length` |
| `HEAD` | `/api/v1/uploads/{upload_id}/` | Không có body | `Upload-Offset`, `Upload-Length`, `Tus-Resumable` |
| `GET` | `/api/v1/uploads/{upload_id}/` | Không có body | JSON `id`, `filename`, `offset`, `length`, `expires_at` |
| `PATCH` | `/api/v1/uploads/{upload_id}/` | `Content-Type: application/offset+octet-stream`, `Upload-Offset`, body là bytes chunk | `204`, header offset mới; `409` nếu offset client lệch |
| `DELETE` | `/api/v1/uploads/{upload_id}/` | Không có body | Hủy upload và xóa file tạm; `204` |
| `POST` | `/api/v1/tasks/{task_id}/dataset/import/?upload_id={id}` | Khởi chạy import của file đã upload đủ | `202` và `rq_id`; `409` nếu file chưa đủ byte |

### Cách resume

1. Gọi `HEAD` hoặc `GET` để đọc `Upload-Offset` hiện tại.
2. Gửi `PATCH` bắt đầu đúng offset đó.
3. Nếu server trả `409`, dùng offset trong response rồi gửi tiếp.
4. Khi `offset == length`, gọi endpoint import task với `upload_id`.

## Models

### `imports.Upload` — bảng `uploads`

| Trường | Ý nghĩa |
| --- | --- |
| `id` | UUID upload |
| `owner`, `task` | Chủ upload và task đích |
| `filename` | Tên file nhận từ metadata |
| `length` | Tổng dung lượng dự kiến, byte |
| `storage_key` | Vị trí file tạm trong local `STORAGE_DIR` |
| `created_at`, `updated_at`, `expires_at` | Theo dõi tiến độ và hết hạn |

## Liên kết request nền

Khi import bắt đầu từ `upload_id`, `Upload.storage_key` được chuyển cho `BackgroundRequest.staged_key`. `Upload` record bị xóa, file được giữ trong lúc xử lý rồi được dọn khi import kết thúc.
