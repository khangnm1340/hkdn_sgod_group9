# Backend annotation MVP

PostgreSQL lưu Task, Job, metadata ảnh, annotation, batch import và request. File ảnh và ZIP dùng `STORAGE_DIR`. Dùng cấu hình PostgreSQL của repo rồi chạy `python manage.py migrate` và `python manage.py runserver` từ thư mục `backend/`. Swagger ở `/api/docs/`.

## Tài khoản và phân công

Backend này nhận bearer token từ phần account của nhóm. Các endpoint đăng ký, đăng nhập và đặt lại mật khẩu không được đăng ký ở đây. Model tài khoản và xác minh JWT vẫn được dùng để giữ liên kết người tạo Task, người được giao Job và dữ liệu hiện có.

Người tạo quản lý toàn bộ Task. Người được giao Job đọc và gán nhãn ảnh thuộc Job của họ. Next và Previous giữ ordinal theo Task và bỏ qua ảnh ngoài phạm vi người dùng. Import/Export cấp Task dành cho người tạo. Người được giao có thể import annotation hoặc export trong phạm vi Job.

## Task và annotation

- Tạo Task bằng `POST /api/v1/tasks/` với `name` và `description` tùy chọn.
- Gửi annotation qua `POST /api/v1/images/{image_id}/annotations/`, lưu lại cả danh sách qua PUT hoặc sửa một box qua `PATCH /api/v1/annotations/{annotation_id}/`.
- Annotation trả `image_id` trùng với `id` của ảnh và tham số URL. Migration đổi tên khóa ngoại ảnh, giữ nguyên UUID.
- Dùng `kind: "face"` hoặc `"ocr"`, `shape_type: "rectangle"` hoặc `"polygon"`, và `points`. Rectangle có thể nhận `bbox`. OCR nhận `text_value` hoặc `transcription`. Face dùng giá trị text trống hoặc null.
- Migration mới gỡ `Dataset.labels` và `Annotation.label`, `version`, `updated_by`. Dữ liệu `kind`, hình học, OCR và quan hệ Job được giữ lại. Một số định dạng trao đổi như CVAT yêu cầu tên loại trong file. Tên đó lấy trực tiếp từ `kind` khi export.

## Import/Export kiểu CVAT

1. Import ảnh và annotation vào Task bằng `POST /api/v1/tasks/{task_id}/dataset/import/?format=CVAT%201.1` với multipart `file`. ZIP có `images/` và `annotations.xml`. Dùng `format=auto` để nhận diện từ cấu trúc ZIP. ZIP chỉ có ảnh và file JPG/PNG lẻ vẫn dùng được.
2. Export bằng `POST /api/v1/tasks/{task_id}/dataset/export/` hoặc `POST /api/v1/jobs/{job_id}/dataset/export/`. Chọn `format=CVAT 1.1`; dùng `save_images=true` để thêm ảnh vào ZIP.
3. Đọc `GET /api/v1/requests/{rq_id}/`. Khi `status=finished`, tải ZIP qua `result_url`. Nếu thất bại, xem `report.errors`.
4. Với ảnh đã có sẵn, gửi JSON, CVAT XML hoặc ZIP có `annotations.xml` tới `POST /api/v1/datasets/{dataset_id}/annotations/import/` hay `POST /api/v1/jobs/{job_id}/annotations/import/`. `mode=merge` bỏ bản trùng. `mode=replace` thay danh sách annotation trong phạm vi Task hoặc Job sau khi validate toàn bộ file.

CVAT 1.1 hỗ trợ rectangle, polygon và thuộc tính OCR `transcription`. Khi đọc CVAT, `text` được hiểu là `ocr`. Dùng CVAT 1.1 hoặc Label Space JSON nếu cần giữ nguyên polygon và nội dung OCR. Các định dạng chuyên biệt như YOLO, ICDAR và WiderFace có giới hạn biểu diễn riêng. Danh sách định dạng ở `GET /api/v1/server/annotation/formats/`.

Kiểm thử từ `backend/` bằng `python -m pytest -q` với tài khoản PostgreSQL có quyền tạo database test.
