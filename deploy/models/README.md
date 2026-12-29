# Model gateway trên máy GPU

Thư mục này chỉ phục vụ máy chạy Nuclio. Website, backend, Caddy và S3 vẫn dùng các file deploy Azure trên nhánh `main`:

- `compose.prod.yaml`
- `backend/Dockerfile`
- `deploy/Caddyfile`
- `deploy/Caddy.Dockerfile`
- `deploy/env.prod.example`
- `.github/workflows/deploy.yml`

## Cổng

| Dịch vụ | Địa chỉ |
| --- | --- |
| Nuclio dashboard | `http://127.0.0.1:8070` |
| AI gateway | `http://127.0.0.1:8090` |
| Public model API | `https://models.ai-label.asia` |

Dashboard `8070` chỉ mở localhost. Azure backend gọi gateway `8090` qua tên miền model, kèm Bearer token.

## Chạy gateway

```bash
# Tạo token local, không commit file này
python3 - <<'PY'
from pathlib import Path
import secrets
Path("deploy/models/ai-gateway.token").write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
PY

python3 deploy/models/ai_gateway.py
```

Backend trên Azure đặt:

```bash
NUCLIO_HOST=https://models.ai-label.asia
NUCLIO_AUTH_TOKEN=<token>
AI_LABEL_PROVIDER=datasets.nuclio_provider.predict
NUCLIO_FUNCTION_TIMEOUT=110
```

Timeout để dưới 120 giây vì Cloudflare tự ngắt request quá lâu (lỗi 524).

Kiểm tra kết nối từ Azure:

```bash
docker compose -f compose.prod.yaml up -d backend
docker compose -f compose.prod.yaml exec backend python manage.py check_ai_gateway --invoke
```

`cloudflared.example.yml` chỉ mở hostname model. Không đưa đường dẫn credentials của từng máy vào repo.
