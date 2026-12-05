# Authentication (giao diện FE-Authentication) đã tích hợp

Các trang Sign In / Create Account / Forgot Password / Profile Setting lấy từ nhánh FE-Authentication
(giữ nguyên thiết kế) và **nối với backend thật (JWT)** thay cho phần giả lập.

| Trang | URL frontend | API backend |
|---|---|---|
| Sign In | `/login` | `POST /api/v1/auth/token/` → access + refresh |
| Create Account | `/register` | `POST /api/v1/auth/register/` → tạo user + trả token (đăng nhập luôn) |
| Forgot Password | `/forgot-password` | `POST /api/v1/auth/password-reset/` → gửi link đặt lại mật khẩu |
| Reset Password (mới) | `/reset-password?uid=…&token=…` | `POST /api/v1/auth/password-reset/confirm/` |
| Profile Setting | `/profile` | `GET/PATCH /api/v1/auth/me/` (tên + đổi mật khẩu) |
| Overview, Projects, Jobs | `/overview`, `/projects`, `/jobs` | như cũ (dữ liệu lưu PostgreSQL + thư mục `backend/storage`) |

`/` chuyển tới `/overview`; chưa đăng nhập thì về `/login`; đã đăng nhập mà mở `/login` thì về `/overview`.

## Chạy

```powershell
cd backend
uv run python manage.py runserver      # không có migration mới
cd ../frontend
npm run dev                            # http://localhost:5173
```

## Demo Forgot Password

Mặc định backend dùng `EMAIL_BACKEND=console`: bấm **Send reset link** xong, email (kèm link
`http://localhost:5173/reset-password?uid=…&token=…`) được **in ra terminal đang chạy backend**.
Copy link đó mở trên trình duyệt → nhập mật khẩu mới → Sign In. Link dùng 1 lần, hết hạn sau 3 giờ.
Muốn gửi mail thật: sửa `MAILERS["default"]` trong `config/settings.py` sang `django.core.mail.backends.smtp.EmailBackend` (thông số SMTP đặt trong `"OPTIONS"`). Django 6.1 **không cho** dùng song song các setting cũ `EMAIL_BACKEND`, `EMAIL_HOST`…

## File thay đổi

Backend: `accounts/views.py`, `accounts/urls.py`, `accounts/tests.py` (5 test), `config/settings.py`
(`FRONTEND_URL`, `MAILERS` đọc `MAILER_BACKEND`, `DEFAULT_FROM_EMAIL`, `PASSWORD_RESET_TIMEOUT`), `.env.example`.

Frontend (mới, từ FE-Authentication): `layouts/AuthLayout.tsx/.css`, `pages/auth/LoginPage.tsx`,
`CreateAccountPage.tsx`, `ForgotPasswordPage.tsx`, `ProfileSettingsPage.tsx/.css`, `lib/auth-validation.ts`;
mới viết: `pages/auth/ResetPasswordPage.tsx`, `components/EyeIcons.tsx` (thay `lucide-react`, không cần cài thêm gói).
Sửa: `App.tsx` (routes), `api/client.ts` (`register`, `requestPasswordReset`, `confirmPasswordReset`, `updateMe` nhận `password`),
`index.css` (biến màu auth, ô input của trang auth không bị style chung đè), `index.html` (font Inter + Montserrat).
Xóa: `pages/LoginPage.tsx`, `pages/ProfilePage.tsx` (bản cũ, đã thay bằng trang mới).

Test backend: `cd backend; uv run python manage.py test accounts`

## Xóa project

Trang **Projects** → nút đỏ **Delete** (chỉ hiện với owner) → gõ đúng tên project → **Delete Project**.
API: `DELETE /api/v1/projects/{id}/` (owner, 403 với người khác; 409 nếu project đang có import/export chạy nền).
Xóa hẳn các dòng trong PostgreSQL (bảng `datasets`, `media`, `annotations`, `jobs`, `import_batches`, `requests` của project) và
file trong `backend/storage/` (`raw-images/<id>/…`, `annotations/<id>/…`, `exports/<rq_id>.zip`). Không hoàn tác được.
