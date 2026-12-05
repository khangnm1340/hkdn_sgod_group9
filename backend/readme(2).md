# 01 — Danh sách API endpoint

**Phạm vi:** Backend MVP sau khi tích hợp Khoa (Annotation), Mạnh (OCR/Save/Delete) và Thu (Task/Job/Navigation). Import ảnh trực tiếp là tạm thời; Import ZIP chưa tích hợp.

**Base URL local:** `http://127.0.0.1:8000`  
**Swagger:** `/api/docs/` · **OpenAPI:** `/api/schema/`  
**Tiền tố nghiệp vụ:** `/api/v1/` · **Định dạng:** JSON, ngoại trừ upload multipart và tải file ảnh.

> Đối chiếu từ source các ZIP đã cung cấp, các sửa đổi đã thống nhất trong cuộc trao đổi và response Swagger thực tế. Không truy cập được Swagger localhost hoặc schema mới nhất trên máy nhóm; đây là danh sách theo bản tích hợp dự kiến, không phải bản trích xuất OpenAPI trực tiếp. Cần so sánh với `schema.yml` hiện hành trước khi chốt hợp đồng API.

## 1. Endpoint theo từng chức năng

| STT | Chức năng | Method | Endpoint | Request chính | Thành công |
|---:|---|---|---|---|---|
| 1 | Create Task | POST | `/api/v1/tasks/` | `dataset_id`, `name` | 201 |
| 2 | Create Job | POST | `/api/v1/tasks/{task_id}/jobs/` | `image_ids`, `assignee_id` (tùy chọn) | 201 |
| 3 | Next Image | GET | `/api/v1/jobs/{job_id}/images/{ordinal}/` | `ordinal = next_ordinal` | 200 |
| 4 | Previous Image | GET | `/api/v1/jobs/{job_id}/images/{ordinal}/` | `ordinal = previous_ordinal` | 200 |
| 5 | Jump Image | GET | `/api/v1/jobs/{job_id}/images/{ordinal}/` | `ordinal` được chọn | 200 |
| 6 | Draw Rectangle | POST | `/api/v1/images/{image_id}/annotations/` | `kind`, `shape: rectangle`, `points` (2 điểm), `transcription` (tùy chọn) | 201 |
| 7 | Draw Polygon | POST | `/api/v1/images/{image_id}/annotations/` | `kind`, `shape: polygon`, `points` (>=3 điểm), `transcription` (tùy chọn) | 201 |
| 8 | Resize Box | PATCH | `/api/v1/annotations/{annotation_id}/` | `points` | 200 |
| 9 | Change Label | PATCH | `/api/v1/annotations/{annotation_id}/` | `kind: ocr` hoặc `face` | 200 |
| 10 | Edit OCR Transcription | PATCH | `/api/v1/annotations/{annotation_id}/` | `transcription` | 200 |
| 11 | Save Annotation to Server | POST / PATCH | `/api/v1/images/{image_id}/annotations/` hoặc `/api/v1/annotations/{annotation_id}/` | Dữ liệu tạo mới hoặc các trường thay đổi | 201 / 200 |
| 12 | Delete Selected Box | DELETE | `/api/v1/annotations/{annotation_id}/` | Không cần body | 204 |
| + | Upload Multiple Images (tạm thời) | POST | `/api/v1/tasks/{task_id}/images/` | `multipart/form-data`, nhiều file cùng key `files` | 201 |

**Lưu ý:** 12 chức năng chính + 1 chức năng upload tạm thời không tương đương 13 endpoint độc lập. Next/Previous/Jump dùng chung API; Rectangle/Polygon dùng chung POST; Resize/Change Label/Edit OCR dùng chung PATCH. Save hiện là lưu qua POST/PATCH, không có API `/save/` riêng.

## 2. Danh sách toàn bộ API nghiệp vụ theo bản tích hợp

| Method | Endpoint | Công dụng / Response dự kiến |
|---|---|---|
| POST | `/api/v1/tasks/` | Tạo Task; `TaskCreate` (201) |
| GET | `/api/v1/tasks/{pk}/` | Chi tiết Task; `TaskRead` |
| GET | `/api/v1/tasks/{task_id}/images/` | Danh sách ảnh Task theo ordinal; `ImageRead[]` |
| POST | `/api/v1/tasks/{task_id}/images/` | Upload ảnh; `{images, task_status}` (201) |
| GET | `/api/v1/tasks/{task_id}/images/{ordinal}/` | Frame trong toàn Task; `TaskImageFrameResponse` |
| GET | `/api/v1/tasks/{task_id}/jobs/` | Danh sách Job; `JobRead[]` |
| POST | `/api/v1/tasks/{task_id}/jobs/` | Tạo Job; `JobRead` (201) |
| GET | `/api/v1/jobs/{job_id}/` | Chi tiết Job và ảnh đầu; `JobRead` |
| GET | `/api/v1/jobs/{job_id}/images/` | Danh sách ảnh của Job; `ImageRead[]` |
| GET | `/api/v1/jobs/{job_id}/images/{ordinal}/` | Frame trong phạm vi Job; `JobImageFrameResponse` |
| GET | `/api/v1/jobs/{job_id}/annotations/` | `{job_id, annotations}` của Job |
| GET | `/api/v1/images/{image_id}/file/` | Nội dung ảnh thực tế (binary), không phải JSON metadata |
| GET | `/api/v1/images/{image_id}/annotations/` | Danh sách annotation trên một ảnh; `Annotation[]` |
| POST | `/api/v1/images/{image_id}/annotations/` | Tạo annotation; `Annotation` (201) |
| GET | `/api/v1/annotations/{annotation_id}/` | Chi tiết annotation; `Annotation` |
| PATCH | `/api/v1/annotations/{annotation_id}/` | Cập nhật một hoặc nhiều trường; `Annotation` |
| DELETE | `/api/v1/annotations/{annotation_id}/` | Xóa annotation (204, không body) |

Tổng dự kiến: **17 operations (method + path) trên 12 URL pattern nghiệp vụ**. Các endpoint GET mặc định thành công 200. `/admin/`, `/api/docs/`, `/api/schema/` là đường dẫn quản trị/tài liệu, không tính vào 17 operations.

## 3. Quyền truy cập và mã lỗi

- Yêu cầu xác thực. Swagger hiện đã sử dụng Basic Authentication; Session Authentication có thể dùng nếu được bật. Không đưa mật khẩu, Authorization header hay CSRF token vào tài liệu.
- Chủ Dataset/Task tạo Task và Job, upload và xem dữ liệu thuộc phạm vi quản lý. Assignee xem ảnh, annotation và làm việc trong Job được giao. Quy tắc viết annotation đã thống nhất: chủ Dataset chỉ được sửa ảnh chưa giao người khác; assignee được sửa ảnh của Job mình.
- `400`: validation (tọa độ sai, kind sai, file không hợp lệ, ảnh đã thuộc Job khác…).
- `401` hoặc `403`: chưa xác thực hoặc không có quyền, tùy authentication/CSRF.
- `404`: tài nguyên không tồn tại hoặc nằm ngoài phạm vi được phép truy cập.
- `415`: content type không được hỗ trợ, nếu phát sinh.

## 4. Phạm vi xác nhận

| Hạng mục | Trạng thái tại thời điểm soạn |
|---|---|
| Create Task | Người dùng báo thành công |
| Upload nhiều ảnh | Response 201 và Admin xác nhận 5 ảnh, ordinal 0–4, Task ready |
| Create Job | Người dùng báo đã tạo 2 Job; request tạo trùng trả 400 với thông báo ảnh đã được phân công |
| Navigation / Annotation trên bản merge mới | Có hướng dẫn kiểm thử; chưa nhận đủ response xác nhận tất cả trường hợp |
| Label CRUD, Project CRUD, Import ZIP, Export, API auth riêng | Không đưa vào danh sách đã triển khai: chưa có căn cứ từ bản merge hiện tại; Label đã loại bỏ |

**Nguồn đối chiếu:** `backend_thu.zip` (`tasks/urls.py`, `views.py`, `serializers.py`); `backend_khoa.zip` (`annotations/urls.py`, `config/urls.py`); bản sửa bỏ Label và tích hợp Job trong cuộc trao đổi; response Swagger và ảnh Admin do nhóm cung cấp. Source ZIP là phiên bản trước merge, không thay thế schema hiện hành.
