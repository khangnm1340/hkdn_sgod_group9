# Authentication và tài khoản

## Requirements

- Tài khoản đăng nhập bằng email duy nhất; không dùng username.
- Cấp JWT access/refresh khi đăng nhập hoặc đăng ký. Access token được gửi dưới dạng Bearer cho API cần xác thực.
- Người dùng đã đăng nhập xem và cập nhật tên; có thể đổi mật khẩu từ endpoint tài khoản.
- Có luồng yêu cầu đặt lại mật khẩu và xác nhận token. API yêu cầu reset không tiết lộ email có tồn tại hay không.
- Endpoint đăng ký/reset được mở công khai và áp dụng giới hạn request cho truy cập ẩn danh.

## API Endpoints

Tiền tố: `/api/v1/auth/`.

| HTTP | Endpoint | Mục đích / dữ liệu chính | Xác thực |
| --- | --- | --- | --- |
| `POST` | `/token/` | Đăng nhập bằng email và password; trả `access`, `refresh` | Không |
| `POST` | `/token/refresh/` | Đổi refresh token lấy access token mới | Không |
| `POST` | `/register/` | Tạo tài khoản với `email`, `password`, `first_name`, `last_name`; trả user và JWT | Không |
| `GET` | `/me/` | Lấy user hiện tại | Có |
| `PATCH` | `/me/` | Cập nhật `first_name`, `last_name`, tùy chọn `password` | Có |
| `POST` | `/password-reset/` | Nhận `{ "email": "..." }`; gửi link reset nếu tài khoản tồn tại; luôn trả thông báo chung | Không |
| `POST` | `/password-reset/confirm/` | Nhận `uid`, `token`, `password` để đặt mật khẩu mới | Không |

## Models

### `accounts.User` — bảng `accounts_user`

Model kế thừa Django `AbstractUser`, bỏ trường `username`, dùng `email` duy nhất làm `USERNAME_FIELD`.

| Trường | Ý nghĩa |
| --- | --- |
| `id` | Khóa chính số nguyên của Django user |
| `email` | Email đăng nhập, unique |
| `password` | Mật khẩu đã hash; không trả qua API |
| `first_name`, `last_name` | Tên hiển thị |
| `is_active`, `is_staff`, `is_superuser` | Trạng thái tài khoản và quyền Django admin |
| `last_login`, `date_joined` | Thời gian hoạt động và tạo tài khoản |
| `groups`, `user_permissions` | Quan hệ quyền Django kế thừa từ `AbstractUser` |

## Quy tắc bảo mật

- Mật khẩu được kiểm tra theo Django password validators và lưu dưới dạng hash.
- Đăng ký từ chối email đã dùng.
- Reset password trả thông báo như nhau bất kể email có trong hệ thống.
- API không cấp quyền chỉ vì người gọi biết UUID của task/image; quyền task dựa trên người tạo task hoặc assignee của job.
