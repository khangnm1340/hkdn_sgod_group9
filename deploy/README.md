# Triển khai Label Space lên một máy chủ (Azure VM / Oracle VM / VPS)

Các file trong thư mục này và `compose.prod.yaml`, `backend/Dockerfile` dùng để chạy cả hệ thống
(PostgreSQL + Django + frontend React + HTTPS) trên một máy Ubuntu có Docker.

| File | Vai trò |
|---|---|
| `compose.prod.yaml` | Chạy 3 container: `db` (PostgreSQL 17), `backend` (Django + gunicorn), `caddy` (web + HTTPS) |
| `backend/Dockerfile` | Image Python 3.12 có sẵn thư viện của backend và gunicorn |
| `deploy/Caddy.Dockerfile` | Build frontend (`npm run build`) rồi đóng gói vào Caddy |
| `deploy/Caddyfile` | HTTPS tự động; `/api`, `/admin` → backend; `/static` → file tĩnh Django; còn lại → React |
| `deploy/env.prod.example` | Mẫu file `.env` cho server (không commit `.env`) |
| `deploy/backup.sh` | Sao lưu DB và thư mục ảnh, giữ 7 ngày |

Chạy trên server (thư mục gốc của repo, đã có `.env`):

```bash
docker compose -f compose.prod.yaml up -d --build
docker compose -f compose.prod.yaml logs -f backend caddy
docker compose -f compose.prod.yaml exec backend python manage.py createsuperuser
```

Chạy local (`runserver`, `npm run dev`) không đổi: các biến mới trong `settings.py` đều có giá trị mặc định cho local.

## Lưu file trên S3 thay cho volume

Mặc định ảnh, bản JSON nhãn và ZIP export nằm trong volume `storage` của server. Khi đặt
`STORAGE_BACKEND=s3` và các biến `S3_*` trong `.env` (xem `deploy/env.prod.example`), các file này
được ghi vào bucket S3 (AWS S3, Cloudflare R2, MinIO hoặc dịch vụ tương thích S3). Code xử lý nằm ở
`backend/store/s3.py`. ZIP import tạm và file tải lên từng phần vẫn ghi vào volume `storage`, vì
chúng được nối thêm dữ liệu trong lúc tải và bị xoá khi import xong.

Chuyển một server đang chạy sang S3:

```bash
# 1. thêm STORAGE_BACKEND=s3 và các biến S3_* vào .env, rồi tạo lại backend
docker compose -f compose.prod.yaml up -d backend
# 2. chép file cũ từ volume lên bucket (chạy lại được nếu bị ngắt giữa chừng)
docker compose -f compose.prod.yaml exec -T backend python manage.py copy_storage_to_s3 --dry-run
docker compose -f compose.prod.yaml exec -T backend python manage.py copy_storage_to_s3
```

Database chỉ lưu đường dẫn (`raw-images/<task_id>/<image_id>.jpg` ...), nên không phải sửa dữ liệu.
`deploy/backup.sh` vẫn sao lưu database. Ảnh trên S3 không nằm trong bản sao lưu đó, nên bật
versioning cho bucket nếu cần khôi phục file bị xoá nhầm.
