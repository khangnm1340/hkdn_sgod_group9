# Authentication

## API Endpoints

- `POST /api/v1/auth/token/` — đăng nhập bằng email và password, trả access/refresh JWT.
- `POST /api/v1/auth/token/refresh/` — đổi refresh token lấy access token mới.
- `POST /api/v1/auth/register/` — tạo tài khoản bằng email, password, first_name, last_name.
- `GET /api/v1/auth/me/` — xem tài khoản hiện tại.
- `PATCH /api/v1/auth/me/` — cập nhật first_name, last_name hoặc password.
- `POST /api/v1/auth/password-reset/` — yêu cầu gửi liên kết đặt lại mật khẩu.
- `POST /api/v1/auth/password-reset/confirm/` — xác nhận uid/token và đặt password mới.

## Models

- **User** (`accounts_user`): kế thừa Django `AbstractUser`; bỏ `username`, dùng `email` duy nhất làm thông tin đăng nhập. Có password đã hash, first/last name, trạng thái active/staff/superuser và các trường xác thực Django.

## Task access

MVP không định nghĩa role owner/annotator/reviewer. Quyền trong luồng gán việc được suy ra từ dữ liệu: người tạo task quản lý task; người được gán job làm việc trên job đó.
