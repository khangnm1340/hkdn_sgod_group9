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
