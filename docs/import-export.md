# Import / Export dataset

Phần này chỉ làm luồng import và export. Đăng nhập, tạo task, job, annotation giữ nguyên như nhánh `merge_annotation_done`; không thêm bảng mới, không có migration mới.

## API

| Method | Endpoint | Tác dụng |
|---|---|---|
| GET | `/api/v1/imports/formats/` | Các định dạng import / export |
| POST | `/api/v1/imports/?format=auto` | Tạo Task mới từ file ZIP (multipart: `file`, `name`, `description`) |
| POST | `/api/v1/tasks/{task_id}/dataset/import/?format=auto` | Thêm ảnh + nhãn từ file ZIP vào Task có sẵn |
| GET | `/api/v1/tasks/{task_id}/dataset/export/?format=COCO 1.0&save_images=true` | Tải Task về thành file ZIP |

Định dạng: Label Space 1.0, COCO 1.0, CVAT 1.1, YOLO 1.1, Pascal VOC 1.1, ICDAR Localization 1.0, WiderFace 1.0; `auto` khi import.

Quyền: import = chủ task (`Task.owner`) hoặc người tạo dataset; export = thêm người được giao job trong task. Khác: 404.

## Code

| File | Vai trò |
|---|---|
| `imports/views.py`, `imports/urls.py` | 4 endpoint trên, mô tả cho Swagger |
| `imports/services.py` | Kiểm tra ZIP (Label Space, COCO) và đóng gói export |
| `imports/formats.py` | CVAT, YOLO, Pascal VOC, ICDAR, WiderFace; tự nhận diện định dạng |
| `imports/importer.py` | Ghi ảnh vào `MEDIA_ROOT` + tạo `Image`, `Annotation` trong một transaction |
| `imports/repo.py` | Đọc Image / Annotation cho export (polygon -> khung bao) |
| `imports/storage.py` | Đọc / ghi file qua `default_storage` |
| `imports/tests.py` | 14 test |
| `tests/fixtures/demo-label-space.zip` | ZIP mẫu để thử trên Swagger |

## Thử trên Swagger

```powershell
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Mở http://127.0.0.1:8000/api/docs/ → **Authorize** → `basicAuth`: email + mật khẩu superuser.
