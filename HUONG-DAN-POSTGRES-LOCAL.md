# Lưu dữ liệu bằng PostgreSQL + thư mục local (bỏ MongoDB và Silo/MinIO)

| Trước | Bây giờ |
|---|---|
| MongoDB: project, ảnh, nhãn, job, request | **PostgreSQL**: tất cả các bảng (kể cả user) |
| Silo/MinIO: file ảnh, ZIP | **Thư mục `backend/storage/`** trên ổ đĩa |

API và giao diện **không đổi**.

## Chạy

1. Có PostgreSQL đang chạy, đã có database + user như trong `.env`:
   ```powershell
   docker compose up -d db
   ```
   Nếu cài PostgreSQL trực tiếp trên Windows (không dùng Docker), tạo database bằng pgAdmin hoặc psql:
   ```sql
   CREATE USER annotation_app WITH PASSWORD '1234';
   CREATE DATABASE annotation_platform OWNER annotation_app;
   ```
2. File `.env` ở thư mục gốc (copy từ `.env.example`), dòng quan trọng:
   ```env
   DATABASE_URL=postgres://annotation_app:1234@127.0.0.1:5432/annotation_platform
   ```
   Không có `.env` thì backend tự dùng đúng địa chỉ trên. Các biến `MONGODB_*`, `MINIO_*` cũ có thể xóa, không còn được đọc.
3. Backend:
   ```powershell
   cd backend
   uv sync                                   # gỡ pymongo, minio
   uv run python manage.py migrate           # tạo các bảng mới trong PostgreSQL
   uv run python manage.py createsuperuser
   uv run python manage.py runserver
   ```
4. Frontend: `cd frontend; npm run dev` như cũ.

Không cần chạy MongoDB và Silo nữa.

## Dữ liệu nằm ở đâu

**PostgreSQL** (xem bằng pgAdmin / DBeaver / `psql`):

| Bảng | Lưu gì |
|---|---|
| `accounts_user` | tài khoản |
| `datasets` | project: tên, mô tả, labels |
| `dataset_members` | ai thuộc project nào, vai trò owner / annotator / reviewer |
| `media` | thông tin từng ảnh + `file_path` (đường dẫn file trong `backend/storage/`) |
| `annotations` | từng khung nhãn: kind, label, x1, y1, x2, y2, chữ OCR, trạng thái duyệt |
| `jobs` | các job giao ảnh cho người gán nhãn |
| `requests` | các lần Import / Export chạy nền: trạng thái, tiến độ, báo cáo lỗi |
| `import_batches` | import kiểu cũ (Create Project → Confirm) |

**Thư mục `backend/storage/`**:

```
storage/
  raw-images/<project_id>/<image_id>.jpg     ảnh gốc
  raw-images/staging/<rq_id>.zip             file import tạm (tự xóa khi import xong)
  annotations/<project_id>/<image_id>.json   bản JSON nhãn của từng ảnh
  exports/<rq_id>.zip                        file export (giữ 24 giờ)
```

Đổi chỗ lưu file: thêm `STORAGE_DIR=D:/label-space-storage` vào `.env`.

## Dữ liệu cũ trong MongoDB / Silo

Không được chuyển tự động. Cách đơn giản: trước khi đổi, ở bản cũ bấm **Export dataset** (format *Label Space 1.0*, tick *Save images*) cho từng project. Sau khi chạy bản mới, tạo lại project và **Import dataset** file ZIP đó.

## Kiểm tra

- http://127.0.0.1:8000/api/v1/server/about/ trả về `database: PostgreSQL (127.0.0.1:5432/annotation_platform)` và `storage: local: …\backend\storage`.
- Trang Projects hiện dòng `Database: PostgreSQL … · Files: local: …` ở cuối.
- Test: `uv run pytest` (tạo database test tạm trong PostgreSQL, file giữ trong bộ nhớ).

## File đã đổi

- Mới: `datasets/models.py`, `annotations/models.py`, `imports/models.py` (các bảng) và migration `datasets/0004_postgres_tables`, `annotations/0003_postgres_table`, `imports/0003_postgres_tables`. Thêm `store/db.py`.
- Viết lại bằng Django ORM: `datasets/repo.py`, `datasets/job_services.py`, `imports/rq.py`.
- Sửa chỗ đọc/ghi dữ liệu trong `datasets/views.py`, `datasets/job_views.py`, `imports/services.py`, `imports/views.py`, `imports/project_views.py`, `config/exceptions.py`, `diagnose_import`.
- `store/objects.py`: chỉ còn lưu file local (và bộ nhớ cho test).
- Xóa: `store/mongo.py`, `store/memory_db.py`, `scripts/start-minio.ps1`, `infra/minio`.
- Cấu hình: `config/settings.py` (`DATABASE_URL` mặc định PostgreSQL, `STORAGE_DIR`), `.env.example`, `compose.yaml` (chỉ còn PostgreSQL), `pyproject.toml` + `requirements.txt` (bỏ `pymongo`, `minio`).
- Test: `conftest.py`, `datasets/tests.py`, `imports/tests.py`.
- Frontend: chỉ đổi chữ trên dòng thông tin backend và hộp xác nhận xóa project.

## Người tạo project / job và worker

| Bảng.cột | Ý nghĩa |
|---|---|
| `datasets.created_by_id` | người tạo project (→ `accounts_user.id`) |
| `jobs.created_by_id` | người tạo job |
| `jobs.assignee_id` | người được giao làm job (**worker**) |

Các cột có chú thích (comment) hiện trong pgAdmin, do migration `datasets/0005_creator_worker_comments` thêm vào.
API trả thêm `created_by_user` (project) và `worker`, `created_by` (job), mỗi cái dạng `{id, email, name}`.
Giao diện: thẻ project hiện *Created by …*; thẻ job và trang Job hiện *Worker: … · Created by: …*.

Xem bằng SQL:

```sql
SELECT d.name AS project, u.email AS nguoi_tao
FROM datasets d JOIN accounts_user u ON u.id = d.created_by_id;

SELECT d.name AS project, j.seq AS job, w.email AS worker, c.email AS nguoi_tao, j.stage, j.status
FROM jobs j
JOIN datasets d ON d.id = j.dataset_id
JOIN accounts_user w ON w.id = j.assignee_id
JOIN accounts_user c ON c.id = j.created_by_id
ORDER BY d.name, j.seq;
```
