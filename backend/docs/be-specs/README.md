# Đặc tả Backend MVP

Tập tài liệu này ghi lại đặc tả trước đợt chỉnh sửa MVP của nhánh `wip/thu-task-anno`, theo cấu trúc mẫu Authentication: **Requirements**, **API Endpoints** và **Models**.

**Hợp đồng API hiện tại** nằm ở [Backend annotation MVP](../../readme-backend.md) và Swagger. Mục tài khoản và các trường label trong tài liệu bên dưới thuộc bản trước.

## Phạm vi và kiến trúc

- Luồng MVP bắt đầu từ **Task**; không có bước tạo **Project** và hiện không có model Project.
- PostgreSQL lưu tài khoản, task, ảnh metadata, job, annotation, batch import, request nền và upload đang dở.
- File ảnh, ZIP import và ZIP export nằm trong thư mục local `STORAGE_DIR`; database lưu đường dẫn/key tham chiếu.
- API có tiền tố `/api/v1/`. Các endpoint cần đăng nhập dùng JWT: `Authorization: Bearer <access_token>`.
- Swagger UI: `/api/docs/`; OpenAPI schema: `/api/schema/`.

## Tài liệu theo phần

1. [Authentication và tài khoản](01-authentication.md)
2. [Task và Dataset](02-task-dataset.md)
3. [Ảnh và upload trực tiếp](03-images-upload.md)
4. [Job và phân công](04-jobs.md)
5. [Annotation](05-annotations-review.md)
6. [Import, export và request nền](06-import-export.md)
7. [Chunk upload kiểu TUS](07-chunk-upload.md)

Mỗi tài liệu có bản PDF cùng tên để đọc và chia sẻ. Markdown là bản nguồn có thể chỉnh sửa.

## Quyền truy cập

- Không có role owner/annotator/reviewer trong MVP.
- Người tạo task quản lý task, upload ảnh, chia/gán job, import/export và xóa dữ liệu task.
- Người được giao job truy cập task để làm annotation và cập nhật trạng thái job của mình.
- Tài khoản không tạo task và không được giao job nhận 404 với task đó.

## Lưu ý khi đọc

- `Task` trong giao diện dùng model `datasets.Dataset` và bảng PostgreSQL `datasets`.
- `Image` là model `datasets.Media`, bảng `media`; bytes của ảnh nằm ở local storage.
- Tài liệu mô tả endpoint/model trong code hiện tại, không thêm tính năng CVAT ngoài phạm vi MVP.
- Một số API tương thích `/datasets/` và luồng `/imports/validate/` vẫn tồn tại song song với luồng task chính.
