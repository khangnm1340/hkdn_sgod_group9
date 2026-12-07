# Annotation

## Requirements

- Lưu annotation theo ảnh và task; hỗ trợ loại `ocr` và `face`.
- MVP hỗ trợ shape `rectangle` và `polygon`; tọa độ tính theo pixel, gốc ở góc trên trái.
- Tọa độ phải nằm trong ảnh. Rectangle cần đúng hai điểm góc trên-trái/dưới-phải; polygon cần ít nhất ba điểm và có diện tích khác 0.
- OCR phải có text (`text_value`/`transcription`); Face không được có text OCR.
- Nếu task đã khai báo labels, annotation chỉ được dùng label thuộc task.
- Người tạo task hoặc assignee của job chứa ảnh được sửa annotation.

## API Endpoints

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `GET` | `/api/v1/images/{image_id}/annotations/` | Trả image summary và toàn bộ annotation theo thứ tự | Người tạo/assignee |
| `POST` | `/api/v1/images/{image_id}/annotations/` | Tạo một annotation; nhận `kind`, label, shape và points/bbox; OCR nhận text | Người tạo/assignee |
| `PUT` | `/api/v1/images/{image_id}/annotations/` | Thay toàn bộ annotation trên ảnh bằng danh sách `annotations`; lỗi một item thì không lưu phần nào | Người tạo/assignee |
| `GET` | `/api/v1/annotations/{annotation_id}/` | Lấy một annotation | Người tạo/assignee |
| `PATCH` | `/api/v1/annotations/{annotation_id}/` | Sửa kind, label, geometry hoặc text | Người tạo/assignee |
| `DELETE` | `/api/v1/annotations/{annotation_id}/` | Xóa annotation | Người tạo/assignee |

### Dữ liệu annotation

Request có thể gửi `points` dạng mảng `[x, y]`; rectangle cũng nhận `bbox: [x, y, width, height]`. Response gồm `id`, `media_id`, `kind`, `label`, `shape_type`, `points`, `bbox`, `text_value`/`transcription`, người tạo và timestamps.

## Models

### `annotations.Annotation` — bảng `annotations`

| Trường | Ý nghĩa |
| --- | --- |
| `id` | UUID annotation |
| `dataset`, `media` | Task và ảnh liên quan |
| `n` | Thứ tự annotation trên ảnh |
| `kind`, `label` | Loại OCR/Face và nhãn |
| `shape_type`, `points` | Kiểu shape và điểm hình học JSON |
| `x1`, `y1`, `x2`, `y2` | Bounding box tọa độ pixel; lưu để truy vấn/export |
| `transcription` | Nội dung OCR; null với Face |
| `version`, `source`, `import_batch_id` | Phiên bản, nguồn manual/import, batch import |
| `created_by`, `updated_by`, timestamps | Audit cơ bản |

## Lưu trữ

Annotation được lưu trong PostgreSQL. Backend cũng ghi snapshot JSON vào local storage để phục vụ pipeline import/export; bản ghi database là dữ liệu nghiệp vụ chính.
