## Annotation API

Backend lưu và quản lý annotation trên ảnh, gồm 3 chức năng:

- **Save Annotations to Server:** lưu annotation mới vào database.
- **Edit Object Attribute / OCR Text:** sửa nội dung OCR của annotation.
- **Delete Selected Object:** xóa annotation được chọn.

### Phạm vi MVP

- Chỉ hỗ trợ hình chữ nhật (Rectangle) cho hai loại: `ocr` và `face`.
- Edit Object Attribute / OCR Text chỉ sửa nội dung OCR (`transcription`), không sửa geometry.
- Delete Selected Object chỉ xóa đối tượng được chọn.
- Save Annotations to Server lưu annotation vào database.
- Chỉ **owner của dataset** (`dataset.created_by`) mới truy cập được annotation của ảnh trong dataset đó. Người khác nhận `404`.
- Có kiểm soát `version` (optimistic locking) để tránh ghi đè dữ liệu mới hơn.
- Chưa hỗ trợ Polygon, di chuyển/resize shape, hay cộng tác thời gian thực.

### Danh sách API

| Chức năng | Method | Endpoint |
|---|---|---|
| Save Annotations to Server | POST | `/api/v1/images/{image_id}/annotations/` |
| Danh sách annotation | GET | `/api/v1/images/{image_id}/annotations/` (lọc `?kind=ocr` hoặc `?kind=face`) |
| Chi tiết annotation | GET | `/api/v1/annotations/{annotation_id}/` |
| Edit Object Attribute / OCR Text | PATCH | `/api/v1/annotations/{annotation_id}/` |
| Delete Selected Object | DELETE | `/api/v1/annotations/{annotation_id}/` |

Tài liệu Swagger: `http://127.0.0.1:8000/api/docs/`
File OpenAPI: `http://127.0.0.1:8000/api/schema/`

### Xác thực

Hiện dùng HTTP Basic Auth: tên đăng nhập là **email**, kèm mật khẩu của user.
Header: `Authorization: Basic base64(email:password)`.

### Chạy backend

Tại thư mục `backend`:

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

Nếu không có file `.env` ở thư mục gốc, backend dùng SQLite. Nếu dùng PostgreSQL, bật database trước (`docker compose up -d`).

### Tạo dữ liệu để test

```bash
uv run python manage.py shell
```

```python
from accounts.models import User
from datasets.models import Dataset, Image

owner = User.objects.create_user("owner@test.com", "Pass12345!")
other = User.objects.create_user("other@test.com", "Pass12345!")
ds = Dataset.objects.create(name="Test DS", created_by=owner)
img = Image.objects.create(
    dataset=ds, original_filename="test.jpg",
    width=1000, height=800, mime_type="image/jpeg",
    size_bytes=1000, uploaded_by=owner,
)
print(img.id)  # dùng làm image_id
```

Tài khoản `owner@test.com` / `Pass12345!` chỉ dùng cho môi trường dev.

### Test bằng Swagger

1. Mở `http://127.0.0.1:8000/api/docs/` trong **cửa sổ ẩn danh** (hoặc đăng xuất Django Admin trước), vì session của admin được ưu tiên hơn Basic Auth.
2. Bấm **Authorize**, ở ô **basicAuth** nhập `owner@test.com` / `Pass12345!`, bấm **Authorize** rồi **Close**.
3. Test lần lượt:

**Save Annotations to Server**: `POST /api/v1/images/{image_id}/annotations/`

Dán UUID ảnh vào `image_id`, bấm **Try it out**, nhập body rồi **Execute**:

```json
{
  "kind": "ocr",
  "geometry": {"x1": 100, "y1": 50, "x2": 300, "y2": 120},
  "transcription": "Hello"
}
```

Kết quả đúng: `201`, `version: 1`. Copy trường `id` (đây là `annotation_id`). Tạo thêm một annotation Face (không có `transcription`):

```json
{"kind": "face", "geometry": {"x1": 10, "y1": 10, "x2": 80, "y2": 90}}
```

**Danh sách và chi tiết**

- `GET /api/v1/images/{image_id}/annotations/` trả về `200` với `count`, `results`.
- `GET /api/v1/annotations/{annotation_id}/` trả về `200`.

**Edit Object Attribute / OCR Text**: `PATCH /api/v1/annotations/{annotation_id}/`

Dùng `annotation_id` của annotation OCR, phải gửi `version` hiện tại:

```json
{"version": 1, "transcription": "Hello World"}
```

Kết quả đúng: `200`, `version` tăng lên `2`. Gửi lại đúng body trên (vẫn `version: 1`) sẽ nhận `409`.

**Delete Selected Object**: `DELETE /api/v1/annotations/{annotation_id}/`

Kết quả đúng: `204`. Gọi `GET` lại cùng ID sẽ nhận `404`.

> Lưu ý: `id` mẫu (`3fa85f64-...`, giá trị `"string"`, `0`) trong mục *Responses* của Swagger chỉ là ví dụ minh họa, không phải dữ liệu thật. Kết quả thật nằm ở mục *Server response*.

### Các trường hợp lỗi cần test

Dùng lại request `POST` ở trên và chỉ đổi:

| Thay đổi | Kết quả |
|---|---|
| `x1: 300, x2: 100` | 400 |
| `x2: 5000` (ngoài ảnh 1000×800) | 400 |
| `x1: -5` | 400 |
| OCR bỏ field `transcription` | 400 |
| Face kèm `transcription` | 400 |
| `PATCH` vào annotation Face | 400 |
| Authorize bằng `other@test.com` (không phải owner) | 404 |
| Chưa bấm Authorize | 401 hoặc 403 |

### Mã lỗi

| Mã | Khi nào |
|---|---|
| 400 | Dữ liệu không hợp lệ (tọa độ sai, thiếu field, sai loại annotation) |
| 401/403 | Chưa đăng nhập |
| 404 | Không tìm thấy ảnh/annotation, hoặc user không phải owner của dataset |
| 409 | `version` gửi lên đã cũ (`stale_version`): cần tải lại annotation rồi gửi lại |

### Chạy test tự động

```bash
uv run python manage.py test annotations
```