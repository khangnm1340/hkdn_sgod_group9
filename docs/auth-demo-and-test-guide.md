# Hướng dẫn demo và kiểm thử Authentication API

Tài liệu này là checklist chạy tay cho backend authentication của SGOD. Nó dùng giao diện **Auth API Lab** để gọi API thật, không dùng dữ liệu giả.

## 1. Chuẩn bị

Từ thư mục gốc dự án, khởi động PostgreSQL và Django:

```powershell
docker compose up -d db
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver 127.0.0.1:8000
```

Mở trang demo tại:

```text
http://127.0.0.1:8000/demo/auth/
```

Các URL demo cũ `/demo/login/`, `/demo/tokens/` và `/demo/permission-check/` cũng mở cùng trang này.

> Hệ thống dùng **Django Session Cookie + CSRF** cho trình duyệt. Personal access token chỉ dùng khi chọn chế độ `Bearer token` trong demo. Không dùng JWT.

## 2. Cách dùng Auth API Lab

1. Chọn endpoint ở menu trái.
2. Sửa JSON body mẫu nếu cần.
3. Với endpoint có `{id}`, điền UUID vào ô `Path parameter`.
4. Nhấn **Gửi request** và đọc HTTP status/JSON trong `Response console`.
5. Các request ghi khi dùng session tự gửi `X-CSRFToken` từ cookie `csrftoken`.

Trang demo có 13 URL path và 21 HTTP operation. Các operation `PUT`/`PATCH` được liệt kê riêng vì cùng URL nhưng là hành vi khác nhau.

## 3. Dữ liệu thử đề xuất

Mỗi lần chạy nên dùng email mới để tránh lỗi trùng:

```json
{
  "email": "demo-2026@example.com",
  "password": "StrongPassword123!",
  "first_name": "Demo",
  "last_name": "Tester",
  "confirmations": []
}
```

Sau khi đổi hoặc reset mật khẩu, cập nhật mật khẩu đang dùng trong các JSON mẫu trước khi chạy tiếp.

## 4. Kịch bản chính: đăng ký → đăng nhập → profile → đăng xuất

| Bước | Chọn trong demo | Kết quả mong đợi |
| --- | --- | --- |
| 1 | `POST /api/auth/register` | `201`, trả `id`, email và message thành công. |
| 2 | `POST /api/auth/login` | `200`; badge Session chuyển thành `đang đăng nhập`; trình duyệt nhận `sessionid` và `csrftoken`. |
| 3 | `GET /api/auth/me` | `200`, trả hồ sơ user hiện tại. |
| 4 | `PATCH /api/auth/me` | `200`, tên được cập nhật. |
| 5 | `PUT /api/auth/me` | `200`, tên được thay thế theo JSON. |
| 6 | `GET /api/users/self` | `200`, trả cùng user hiện tại. |
| 7 | `PATCH /api/users/self` | `200`, cập nhật tên qua bootstrap endpoint. |
| 8 | `PUT /api/users/self` | `200`, cập nhật tên qua bootstrap endpoint. |
| 9 | `GET /api/auth/rules` | `200`, trả roles và capabilities của user. |
| 10 | `POST /api/auth/logout` | `200`, session bị hủy. |
| 11 | `GET /api/auth/me` sau logout | `401` hoặc `403`. |

## 5. Kịch bản lỗi cho đăng ký và đăng nhập

| Mã | Request | Dữ liệu / thao tác | Kết quả mong đợi |
| --- | --- | --- | --- |
| AUTH-01 | Register | Đăng ký email chưa có | `201`. |
| AUTH-02 | Register | Gửi lại cùng email | `400`, báo email đã dùng. |
| AUTH-03 | Register | Password yếu, ví dụ `12345678` | `400`, lỗi password validator. |
| AUTH-04 | Login | Email/password đúng | `200` và có session cookie. |
| AUTH-05 | Login | Password sai | `400`, không tạo session. |
| AUTH-06 | Logout | Chưa đăng nhập | `401` hoặc `403`. |
| AUTH-07 | Profile/rules | Chưa đăng nhập | `401` hoặc `403`. |

## 6. Kịch bản đổi mật khẩu khi đã đăng nhập

Đăng nhập trước, sau đó dùng một trong hai endpoint tương đương:

```text
POST /api/auth/password/change
POST /api/auth/change-password
```

Body:

```json
{
  "old_password": "StrongPassword123!",
  "new_password": "NewStrongPassword123!"
}
```

| Mã | Thao tác | Kết quả mong đợi |
| --- | --- | --- |
| PWD-01 | old/new password hợp lệ và khác nhau | `200`; session vẫn giữ hiệu lực. |
| PWD-02 | old password sai | `400`. |
| PWD-03 | new password giống old password | `400`. |
| PWD-04 | new password yếu | `400`. |
| PWD-05 | Logout, login bằng password mới | `200`. |

> Hai URL đổi mật khẩu là alias tương thích, không phải hai nghiệp vụ khác nhau. Chỉ cần một trong hai cho frontend thật; demo giữ cả hai để kiểm thử API hiện có.

## 7. Quên mật khẩu và xác nhận reset

### Điều cần biết

Backend hiện **không gửi OTP sáu số**. `POST /api/auth/password/reset` gửi một reset link chứa `uid` và `token`. Với cấu hình local, email được in vào terminal đang chạy `runserver`.

### Luồng thành công

1. Bảo đảm đã có user với email cần reset.
2. Chọn `POST /api/auth/password/reset` và gửi:

   ```json
   { "email": "demo-2026@example.com" }
   ```

3. Kỳ vọng `200`.
4. Xem terminal Django, tìm đoạn URL dạng:

   ```text
   /auth/password/reset/confirm?uid=<UID>&token=<TOKEN>
   ```

5. Chọn `POST /api/auth/password/reset/confirm`, điền `uid`, `token` và mật khẩu mới:

   ```json
   {
     "uid": "<UID>",
     "token": "<TOKEN>",
     "new_password": "ResetStrongPassword123!"
   }
   ```

6. Kỳ vọng `200`; đăng nhập lại bằng mật khẩu mới phải trả `200`.

### Kịch bản bảo mật và lỗi

| Mã | Thao tác | Kết quả mong đợi |
| --- | --- | --- |
| RST-01 | Reset với email tồn tại | `200`, terminal có reset link. |
| RST-02 | Reset với email không tồn tại | Vẫn `200`; không được tiết lộ email có tồn tại hay không. |
| RST-03 | Confirm với uid/token hợp lệ | `200`. |
| RST-04 | Confirm với uid không hợp lệ | `400`. |
| RST-05 | Confirm với token giả, token hết hạn, hoặc token đã dùng sau đổi password | `400`. |

## 8. Kịch bản Personal Access Token

Đăng nhập session trước khi quản lý token.

| Mã | Request | Thao tác | Kết quả mong đợi |
| --- | --- | --- | --- |
| PAT-01 | `GET /api/auth/access_tokens/` | Liệt kê token | `200`, chỉ thấy token của chính user. |
| PAT-02 | `POST /api/auth/access_tokens/` | Tạo token với `name`, `read_only`, `expiry_date` | `201`; raw token `sgod_...` chỉ xuất hiện một lần. |
| PAT-03 | `GET /api/auth/access_tokens/self` | Chọn `Bearer token`, dán raw token vừa tạo | `200`, trả metadata token đang gọi. |
| PAT-04 | `GET /api/users/self` | Dùng Bearer token | `200`, xác thực được user. |
| PAT-05 | `GET /api/auth/access_tokens/{id}` | Điền UUID token của mình | `200`. |
| PAT-06 | `PATCH` hoặc `PUT /api/auth/access_tokens/{id}` | Đổi name/read_only/expiry_date | `200`. |
| PAT-07 | `DELETE /api/auth/access_tokens/{id}` | Thu hồi token | `204`, response rỗng. |
| PAT-08 | Gọi `/api/users/self` bằng raw token vừa thu hồi | `401` hoặc `403`. |
| PAT-09 | Dùng token `read_only: true` gọi một request ghi | `403`. |
| PAT-10 | Truy cập UUID token của user khác | `404`, không lộ tài nguyên. |

Body tạo token mẫu:

```json
{
  "name": "Demo API token",
  "read_only": false,
  "expiry_date": null
}
```

## 9. Danh mục endpoint đầy đủ

| Method | URL | Authentication |
| --- | --- | --- |
| POST | `/api/auth/register` | Không cần |
| POST | `/api/auth/login` | Không cần |
| POST | `/api/auth/logout` | Session hoặc Bearer |
| GET, PUT, PATCH | `/api/auth/me` | Session hoặc Bearer |
| POST | `/api/auth/password/change` | Session hoặc Bearer |
| POST | `/api/auth/change-password` | Session hoặc Bearer |
| POST | `/api/auth/password/reset` | Không cần |
| POST | `/api/auth/password/reset/confirm` | Không cần |
| GET | `/api/auth/rules` | Session hoặc Bearer |
| GET, PUT, PATCH | `/api/users/self` | Session hoặc Bearer |
| GET, POST | `/api/auth/access_tokens/` | Session hoặc Bearer |
| GET | `/api/auth/access_tokens/self` | **Bearer personal access token** |
| GET, PUT, PATCH, DELETE | `/api/auth/access_tokens/{id}` | Session hoặc Bearer |

## 10. Chạy regression test tự động

Từ thư mục `backend/`:

```powershell
uv run python -m pytest accounts/tests access_tokens/tests authentication/tests -q
```

Kết quả hiện tại mong đợi: `45 passed`. Nếu thay đổi API contract, cập nhật cả dashboard demo, test và tài liệu này trong cùng pull request.

## 11. Ghi nhận lỗi khi demo

Khi một kịch bản thất bại, ghi lại tối thiểu:

- Mã kịch bản, URL, HTTP method và thời điểm test.
- JSON request (che password/raw token trước khi chia sẻ).
- HTTP status và JSON response.
- Với reset password: chỉ ghi có/không có email console; không đưa `uid`/`token` thật vào issue công khai.
- Với Bearer token: thu hồi token sau khi hoàn tất demo.
