# Annotations

## API Endpoints

- `GET /api/v1/images/{image_id}/annotations/` — lấy thông tin ảnh và danh sách annotations.
- `POST /api/v1/images/{image_id}/annotations/` — thêm một annotation.
- `PUT /api/v1/images/{image_id}/annotations/` — thay toàn bộ annotations của ảnh; dữ liệu được kiểm tra trước khi lưu.
- `GET /api/v1/annotations/{annotation_id}/` — xem một annotation.
- `PATCH /api/v1/annotations/{annotation_id}/` — cập nhật annotation.
- `DELETE /api/v1/annotations/{annotation_id}/` — xóa annotation.

Người tạo task và assignee của job chứa ảnh có thể thao tác annotation. Luồng MVP không có bước review.

## Models

- **Annotation** (`annotations`): `id`, `dataset`, `media`, `n`, `kind`, `label`, `shape_type`, `points`, `x1`, `y1`, `x2`, `y2`, `transcription`, `version`, `source`, `import_batch_id`, `created_by`, `updated_by`, `created_at`, `updated_at`.
- `kind` hiện gồm `ocr` và `face`; `shape_type` gồm `rectangle` và `polygon`. Tọa độ tính theo pixel, gốc ở góc trên bên trái. MVP không có bước review.
