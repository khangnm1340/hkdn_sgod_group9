# Nhánh `merge_annotation_done` — Backend Annotation

## Mục tiêu và phạm vi

Nhánh này chứa backend cho các thao tác annotation trên ảnh và hai chức năng điều hướng ảnh:

- **Step to Next / Previous Image**: response trả `previous_ordinal` và `next_ordinal` để client chuyển ảnh.
- **Jump to Specific Image Number**: client gọi cùng endpoint với ordinal muốn mở.
- Tạo annotation hình chữ nhật (Face Box) hoặc polygon (OCR Text Region).
- Cập nhật các điểm hình học, đổi loại annotation, sửa transcription OCR.
- Xóa annotation và đọc lại dữ liệu đã lưu.
- Lấy file ảnh hiện có để client hiển thị trong công cụ annotation.

Đây là các API backend; nhánh không có giao diện annotation frontend.

## Ngoài phạm vi

Nhánh này không cung cấp API tạo Task/Job, upload ảnh local, mở Job trong annotation workspace, Import ZIP, Export hoặc giao diện người dùng. Task và ảnh phải được tạo/cấp sẵn bởi phần tích hợp khác. Model Task/Job và liên kết dữ liệu vẫn có mặt để hỗ trợ ordinal, lưu ảnh và quy tắc quyền truy cập annotation.

## API

Tất cả API nghiệp vụ dùng prefix `/api/v1/` và yêu cầu xác thực.

| Method | Endpoint | Tác dụng |
|---|---|---|
| GET | `/api/v1/tasks/{task_id}/images/{ordinal}/` | Lấy ảnh theo ordinal, danh sách annotation của ảnh, tổng số ảnh, ordinal trước/sau. Dùng cho Next, Previous và Jump. |
| GET | `/api/v1/images/{image_id}/file/` | Stream file ảnh đã lưu. |
| GET | `/api/v1/images/{image_id}/annotations/` | Liệt kê annotation trên ảnh. |
| POST | `/api/v1/images/{image_id}/annotations/` | Tạo rectangle hoặc polygon. |
| GET | `/api/v1/annotations/{annotation_id}/` | Lấy một annotation. |
| PATCH | `/api/v1/annotations/{annotation_id}/` | Cập nhật `points`, `kind` (`ocr`/`face`) hoặc `transcription`. |
| DELETE | `/api/v1/annotations/{annotation_id}/` | Xóa annotation đã chọn. |

Next/Previous/Jump dùng chung endpoint theo ordinal. Tạo annotation bằng POST và thay đổi annotation hiện có bằng PATCH sẽ lưu dữ liệu trên server; API lưu riêng không cần thiết.

## File backend chính

| File | Vai trò |
|---|---|
| `backend/annotations/models.py` | Model annotation, loại, hình dạng, tọa độ và transcription. |
| `backend/annotations/geometry.py` | Kiểm tra rectangle/polygon và giới hạn tọa độ theo kích thước ảnh. |
| `backend/annotations/serializers.py` | Validate và serialize dữ liệu tạo, đọc, cập nhật annotation. |
| `backend/annotations/views.py` | API đọc/tạo/sửa/xóa annotation và kiểm tra quyền trên ảnh. |
| `backend/annotations/urls.py` | Đăng ký các route annotation. |
| `backend/annotations/tests.py`, `backend/annotations/test_ocr.py` | Kiểm tra API annotation, hình học và transcription OCR. |
| `backend/tasks/models.py` | Model Task/Job được dùng làm dữ liệu nền cho ảnh và quyền truy cập. Không đăng ký API tạo/quản lý Task hoặc Job trong nhánh này. |
| `backend/tasks/views.py` | Điều hướng ảnh theo ordinal và stream file ảnh hiện có. |
| `backend/tasks/serializers.py` | Response ảnh và frame điều hướng, gồm ordinal trước/sau và annotation. |
| `backend/tasks/urls.py` | Đăng ký route điều hướng và tải file ảnh. |
| `backend/tasks/tests.py` | Kiểm tra Next/Previous, Jump, ordinal ngoài phạm vi và xác nhận route tạo Task/upload không được expose. |
| `backend/datasets/models.py` | Model Dataset/Image và các liên kết Task/Job/Annotation. |
| `backend/config/urls.py` | Kết nối route ứng dụng và endpoint tài liệu API. |
| `backend/schema.yml` | OpenAPI schema sinh từ các endpoint hiện có. |

## Tài liệu API

- Swagger UI: `http://127.0.0.1:8000/api/docs/`
- OpenAPI schema: `http://127.0.0.1:8000/api/schema/`
- Danh sách endpoint trong repo: `backend/readme-backend.md`

## Quyền và dữ liệu

- Người dùng phải đăng nhập.
- Chủ Dataset có thể đọc ảnh và annotation thuộc Dataset của mình.
- Ảnh chưa được giao Job có thể được chủ Dataset sửa annotation.
- Assignee có thể đọc và sửa annotation trên ảnh thuộc Job được giao.
- Ordinal ảnh bắt đầu từ `0`; endpoint trả `null` cho `previous_ordinal` ở ảnh đầu và `next_ordinal` ở ảnh cuối.
