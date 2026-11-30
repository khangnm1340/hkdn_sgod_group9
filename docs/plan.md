# Kế Hoạch Triển Khai Rebuild Phân Hệ Authentication & Authorization Theo Chuẩn CVAT (v2)

## 1. Mở Đầu & Mục Tiêu Kế Hoạch

Tài liệu này tổng hợp toàn bộ các quyết định kiến trúc, quy cách API và kế hoạch triển khai chi tiết cho phân hệ Xác thực (Authentication) và Phân quyền (Authorization) của nền tảng SGOD OCR & Face Annotation. Mục tiêu tối thượng của kế hoạch là rebuild lại toàn bộ cơ chế xác thực từ mô hình JWT hiện tại sang chuẩn kiến trúc nguyên bản của CVAT (Computer Vision Annotation Tool), loại bỏ hoàn toàn djangorestframework-simplejwt, áp dụng **Session Cookie + CSRF Protection** cho giao diện Web React, tích hợp engine phân quyền **OPA (Open Policy Agent)** bằng ngôn ngữ **Rego**, và hoàn thiện tập hợp 14 API endpoints sẵn sàng bàn giao cho đội ngũ Frontend.

---

## 2. Phân Tích Hiện Trạng & Lý Do Chuyển Đổi Kiến Trúc

### 2.1. Trạng Thái Codebase Phân Hệ Auth Hiện Tại
Nền tảng SGOD hiện đang vận hành theo mô hình Modular Monolith (Django REST Framework + React SPA) với các thông số hiện tại:
* **Backend Database**: PostgreSQL 17 kết nối qua `DATABASE_URL`.
* **Model Người dùng**: Class `User` kế thừa `AbstractUser` với khóa chính `id` dạng `UUIDField`, trường `email` là duy nhất (`unique=True`) và đã loại bỏ hoàn toàn trường `username` (`username = None`).
* **Cơ chế Auth cũ**: Sử dụng `djangorestframework-simplejwt` cấp phát Access Token (15 phút) và Refresh Token (7 ngày). Hệ thống đang cung cấp 7 endpoints API dưới đường dẫn `/api/v1/auth/`.
* **Test Suite**: Đã có 12 test cases tự động chạy qua `pytest-django` đạt tỉ lệ pass 100%.
* **Frontend**: Đang chạy dữ liệu Auth giả định trong bộ nhớ (Mock Auth tại `src/lib/auth-context.tsx`).

### 2.2. Khoảng Cách So Với Chuẩn CVAT & Lý Do Rebuild
Giao diện Web CVAT nguyên bản không sử dụng chuỗi JWT Bearer Token để duy trì đăng nhập trên trình duyệt. Việc duy trì mô hình JWT tạo ra sự bất đồng bộ nghiêm trọng về mặt kiến trúc nếu muốn phát triển các tính năng nâng cao giống CVAT.

| Tiêu chí | Trạng thái SGOD hiện tại | Chuẩn CVAT Target | Quyết định Rebuild |
| :--- | :--- | :--- | :--- |
| **Cơ chế Auth Trình duyệt** | JWT Bearer Token | Session Cookie (`sessionid`) + CSRF (`csrftoken` / `X-CSRFTOKEN`) | **Bỏ JWT**, chuyển 100% sang Django Session Authentication |
| **Định danh Đăng nhập** | Chỉ hỗ trợ Email | Đăng nhập bằng **Email + Password** | Giữ định danh bằng Email, không xử lý `username` khi đăng nhập |
| **Xác thực Script/SDK ngoài** | Dùng chung Refresh Token JWT | Personal Access Tokens (PAT / API Tokens) | Xây dựng app `access_tokens` cấp Bearer token riêng cho PAT |
| **Cơ chế Phân quyền** | Django Permissions / IsAuthenticated đơn giản | RBAC/ABAC nâng cao tích hợp Engine OPA (Rego) | Triển khai OPA Evaluator kiểm tra luật Rego theo mảng Role |
| **Prefix API Endpoint** | `/api/v1/auth/` | `/api/auth/` và `/api/users/self` | Chuẩn hóa toàn bộ đường dẫn URL theo CVAT Contract |

---

## 3. Các Quyết Định Kiến Trúc Cốt Lõi

### 3.1. Xác Thực Web UI Qua Session Cookie & CSRF Protection
Hệ thống loại bỏ hoàn toàn gói `djangorestframework-simplejwt`. Mọi tương tác từ Web Client (React SPA) tới Backend Django được thực hiện thông qua cơ chế Session mặc định của Django:
* Khi đăng nhập thành công (`POST /api/auth/login`), Django Backend tạo một session record trong database và gửi về cho trình duyệt 2 cookie:
  * `sessionid`: Khóa phiên đăng nhập được mã hóa (HTTPOnly = True).
  * `csrftoken`: Token chống tấn công giả mạo yêu cầu (HTTPOnly = False để Axios có thể đọc).
* Mọi request thay đổi dữ liệu (`POST`, `PATCH`, `DELETE`) từ Frontend phải đính kèm Cookie `sessionid`, Cookie `csrftoken` và Header `X-CSRFTOKEN`.

### 3.2. Mô Hình Phân Quyền Hợp Nhất OPA & CVAT Roles
Phân hệ Authorization áp dụng mô hình phân quyền đa tầng của CVAT bao gồm Global Roles và Resource-level Roles, được đánh giá tự động bởi Open Policy Agent (OPA) qua file quy tắc `.rego`:

#### Cấu Trúc Vai Trò (Role Hierarchy):
* **Global Roles (Phân quyền hệ thống)**:
  * `admin` (Superuser / Staff): Có toàn quyền quản trị hệ thống, người dùng và dữ liệu.
  * `user`: Tài khoản người dùng tiêu chuẩn, có quyền tạo Project, Task, Job riêng.
  * `worker`: Tài khoản gán nhãn viên, chỉ có quyền truy cập vào các Task/Job được phân công (`assignee`).
* **Resource Roles (Phân quyền trên tài nguyên Project / Task / Job)**:
  * `owner`: Người tạo ra Project, Task hoặc Job. Có full quyền CRUD trên tài nguyên đó.
  * `assignee`: Người được giao nhiệm vụ thực hiện gán nhãn hoặc review trên Task/Job.

#### Quy Tắc Đánh Giá Phân Quyền OPA Rego (`backend/authentication/policies/authz.rego`):
```rego
package cvat.authz

default allow = false

# Quyền tối cao dành cho Superuser/Admin
allow {
    input.user.is_superuser == true
}

allow {
    input.user.is_staff == true
}

# Chủ sở hữu tài nguyên (Project / Task / Job) có quyền thao tác
allow {
    input.user.id == input.resource.owner_id
}

# Người được phân công (Assignee) có quyền xem và cập nhật dữ liệu gán nhãn
allow {
    input.action == "view"
    input.user.id == input.resource.assignee_id
}

allow {
    input.action == "update"
    input.resource.type == "job"
    input.user.id == input.resource.assignee_id
}
```

### 3.3. Personal Access Tokens (PAT) Cho SDK & Script Ngoại Vi
Để phục vụ cho các script Python, SDK hoặc công cụ CLI ngoài kết nối tới nền tảng mà không cần duy trì trình duyệt, hệ thống xây dựng mô hình Personal Access Token:
* PAT được tạo và quản lý bởi người dùng qua nhóm API `/api/auth/access_tokens`.
* Khi gọi API bằng PAT, client đính kèm Header: `Authorization: Bearer <personal_access_token>`.
* Backend sử dụng Custom Authentication Class (`TokenAuthentication`) để tra cứu hash của token trong bảng `access_tokens_personalaccesstoken`.

---

## 4. Danh Sách Chi Tiết 14 API Endpoints Đầu Ra Bàn Giao Frontend

Toàn bộ 14 API dưới đây được chuẩn hóa theo đúng API Contract của CVAT để bàn giao cho đội ngũ Frontend:

### 4.1. Nhóm Quản Lý Phiên Làm Việc - Session Auth (4 APIs)
1. **`POST /api/auth/login`**: Đăng nhập bằng Email và Password. Trả về Response Header chứa `Set-Cookie` cho `sessionid` và `csrftoken` để duy trì phiên làm việc trên trình duyệt. (Permission: `AllowAny`).
2. **`POST /api/auth/logout`**: Đăng xuất và hủy bỏ phiên làm việc `sessionid` hiện tại trên server. (Permission: `IsAuthenticated`).
3. **`POST /api/auth/register`**: Đăng ký tài khoản mới với các thông tin Email, Password, Họ tên và danh sách điều khoản xác nhận `confirmations`. (Permission: `AllowAny`).
4. **`GET /api/users/self`**: Lấy thông tin hồ sơ chi tiết của người dùng hiện tại (`id`, `email`, `first_name`, `last_name`, `groups`, `is_staff`, `is_superuser`, `email_verified`). Được Frontend gọi ngay khi mở trang (Bootstrap) để xác minh phiên đăng nhập. (Permission: `IsAuthenticated`).

### 4.2. Nhóm Personal Access Tokens - PAT (6 APIs)
5. **`GET /api/auth/access_tokens`**: Xem danh sách tất cả các API Tokens hiện có của tài khoản. (Permission: `IsAuthenticated`).
6. **`POST /api/auth/access_tokens`**: Tạo mới API Token với tên `name`, ngày hết hạn `expiry_date` và quyền `read_only`. Trả về giá trị chuỗi thô của token 1 lần duy nhất. (Permission: `IsAuthenticated`).
7. **`GET /api/auth/access_tokens/self`**: Xem thông tin chi tiết của chính token đang được sử dụng để gửi request via Bearer header. (Permission: `IsAuthenticated`).
8. **`GET /api/auth/access_tokens/{id}`**: Xem chi tiết một token theo ID. (Permission: `IsAuthenticated`).
9. **`PATCH /api/auth/access_tokens/{id}`**: Cập nhật thông tin token (`name`, `expiry_date`, `read_only`). (Permission: `IsAuthenticated`).
10. **`DELETE /api/auth/access_tokens/{id}`**: Thu hồi / xóa vĩnh viễn token. (Permission: `IsAuthenticated`).

### 4.3. Nhóm Quản Lý Mật Khẩu (3 APIs)
11. **`POST /api/auth/password/change`**: Đổi mật khẩu cho tài khoản đang đăng nhập. (Permission: `IsAuthenticated`).
12. **`POST /api/auth/password/reset`**: Yêu cầu khôi phục mật khẩu qua email. (Permission: `AllowAny`).
13. **`POST /api/auth/password/reset/confirm`**: Xác nhận đặt lại mật khẩu mới với uid và token khôi phục. (Permission: `AllowAny`).

### 4.4. Nhóm Phân Quyền Hệ Thống - OPA Rules (1 API)
14. **`GET /api/auth/rules`**: Lấy tập luật phân quyền OPA áp dụng cho người dùng hiện tại để Frontend hiển thị hoặc ẩn các nút tính năng tương ứng. (Permission: `IsAuthenticated`).

---

## 5. Khoanh Vùng Sửa Đổi Chi Tiết (Scope File-by-File)

### 5.1. Phạm Vi Thay Đổi Backend (`backend/`)

1. **`backend/config/settings.py`**:
   * Gỡ bỏ `rest_framework_simplejwt` và `token_blacklist` khỏi `INSTALLED_APPS`.
   * Thêm app `access_tokens` vào `INSTALLED_APPS`.
   * Cập nhật `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']`: Thay JWT bằng `SessionAuthentication` và `TokenAuthentication`.
   * Cấu hình Cookie: `SESSION_COOKIE_HTTPONLY = True`, `CSRF_COOKIE_HTTPONLY = False` (cho phép JS đọc cookie CSRF).

2. **`backend/accounts/models.py`**:
   * Giữ nguyên `id = UUIDField(primary_key=True, default=uuid.uuid4)`.
   * Đảm bảo `email` là duy nhất và đóng vai trò `USERNAME_FIELD`.

3. **`backend/accounts/views.py` & `serializers.py`**:
   * Viết `LoginView` tiếp nhận `email` và mật khẩu, thực hiện `django.contrib.auth.login` để ghi Session Cookie.
   * Tạo `UserSelfView` xử lý request `GET /api/users/self`.
   * Xóa bỏ tất cả các Serializers/Views liên quan tới SimpleJWT token.

4. **`backend/accounts/urls.py` & `config/urls.py`**:
   * Chuyển prefix từ `/api/v1/auth/` sang `/api/auth/`.
   * Đăng ký đường dẫn `/api/users/self`.

5. **App mới `backend/access_tokens/`**:
   * `models.py`: Tạo model `PersonalAccessToken` (lưu user, name, token_hash, expiry_date, read_only).
   * `authentication.py`: Class `TokenAuthentication` kiểm tra Bearer token.
   * `views.py` & `urls.py`: Triển khai 6 API CRUD cho PAT tại `/api/auth/access_tokens`.

6. **Engine OPA `backend/authentication/policies/`**:
   * `authz.rego`: Định nghĩa các luật Rego kiểm tra phân quyền tài nguyên.
   * `opa_evaluator.py`: Class Helper nạp file Rego và thực hiện đánh giá `evaluate(user, action, resource)`.

7. **Giao diện HTML Form Mock (`backend/templates/demo/`)**:
   * Tạo các template HTML đơn giản phục vụ demo và test luồng trực tiếp trên trình duyệt Django mà không cần chờ FE.

8. **Bộ Unit Tests (`backend/accounts/tests/`)**:
   * Xóa bỏ các file test JWT cũ.
   * Viết test suite mới kiểm thử: Đăng nhập Session Cookie, kiểm tra CSRF header, kiểm tra OPA Rego evaluation và CRUD Personal Access Tokens.

---

### 5.2. Phạm Vi Thay Đổi Frontend (`frontend/src/`)

1. **`src/api/axios.ts`**:
   * Tạo instance Axios cấu hình `withCredentials: true`.
   * Thiết lập `xsrfCookieName = 'csrftoken'` và `xsrfHeaderName = 'X-CSRFTOKEN'`.

2. **`src/lib/auth-context.tsx`**:
   * Xóa bỏ hoàn toàn code Mock Auth trong bộ nhớ.
   * Viết hàm `checkAuth()` tự động gọi `GET /api/users/self` khi ứng dụng khởi chạy (Bootstrap).
   * Cập nhật hàm `login()` bắn request tới `POST /api/auth/login` và `logout()` tới `POST /api/auth/logout`.

3. **`src/app/router.tsx` & `guards.tsx`**:
   * Bảo vệ các đường dẫn riêng tư dựa trên trạng thái `user` trả về từ `GET /api/users/self`.

4. **`src/pages/LoginPage.tsx` & `RegisterPage.tsx`**:
   * Cập nhật form UI gửi payload JSON chuẩn (email, password, confirmations).

---

## 6. Lộ Trình Triển Khai 5 Bước Tuần Tự

* **Bước 1: Cleanup JWT & Setup Session Auth / CSRF**
  * Gỡ bỏ SimpleJWT khỏi Django settings.
  * Cấu hình SessionAuthentication và CSRF settings.
* **Bước 2: Phát Triển Engine OPA & Rego Policies**
  * Tạo file `authz.rego` định nghĩa hệ luật phân quyền CVAT.
  * Tích hợp `OPAEvaluator` class vào Django.
* **Bước 3: Xây Dựng 14 API Endpoints Backend & App Access Tokens**
  * Tạo app `access_tokens` triển khai 6 API CRUD cho Personal Access Tokens.
  * Cập nhật app `accounts` với 8 API Auth/User/Password/Rules.
* **Bước 4: Tạo Django Demo HTML Form & Pytest Suite**
  * Xây dựng giao diện Web thô trong `/demo/` để test trực quan luồng Login/Cookie/OPA.
  * Phủ 100% test cases tự động bằng Pytest.
* **Bước 5: Bàn Giao API Contract & Tích Hợp Frontend React**
  * Xuất OpenAPI JSON Schema chuẩn CVAT.
  * Hướng dẫn đội ngũ FE cấu hình Axios `withCredentials` và nối API.

---

## 7. Chiến Lược Git Commit Theo Từng API (Atomic Commits Strategy)

Để phục vụ công tác kiểm duyệt code (code review), bảo trì và truy vết lịch sử phát triển một cách minh bạch, quá trình triển khai sẽ được chia nhỏ thành 11 commit độc lập (Atomic Commits):

### Giai đoạn 1: Nền tảng & Phân quyền (Core & OPA)
* **Commit 1**: `feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF`
  * Gỡ bỏ gói `djangorestframework-simplejwt`.
  * Cấu hình `SessionAuthentication` & thiết lập Cookie (`SESSION_COOKIE_HTTPONLY = True`, `CSRF_COOKIE_HTTPONLY = False`).
* **Commit 2**: `feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz`
  * Tích hợp module evaluator OPA và khởi tạo file quy tắc `authz.rego` (Global Roles: Admin, User, Worker & Resource Roles: Project/Task/Job Owner/Assignee).

### Giai đoạn 2: Nhóm Session Auth & Hồ Sơ Người Dùng (3 Commits)
* **Commit 3**: `feat(api): triển khai API POST /api/auth/login & POST /api/auth/logout`
  * Đăng nhập bằng Email + Password (ghi cookie `sessionid` & `csrftoken`); Đăng xuất hủy phiên làm việc.
* **Commit 4**: `feat(api): triển khai API POST /api/auth/register`
  * Đăng ký tài khoản mới kèm xử lý danh sách điều khoản xác nhận `confirmations`.
* **Commit 5**: `feat(api): triển khai API GET /api/users/self`
  * Lấy thông tin user hiện tại kèm mảng Roles/Groups phục vụ Frontend Bootstrap kiểm tra phiên.

### Giai đoạn 3: Nhóm Personal Access Tokens - PAT (2 Commits)
* **Commit 6**: `feat(pat): tạo model PersonalAccessToken và API xem danh sách / tạo mới token`
  * Xây dựng model `PersonalAccessToken`, triển khai `GET /api/auth/access_tokens` và `POST /api/auth/access_tokens` (trả token value thô 1 lần duy nhất).
* **Commit 7**: `feat(pat): triển khai các API xem chi tiết, token hiện tại, cập nhật và thu hồi PAT`
  * Triển khai `GET /access_tokens/self`, `GET/PATCH/DELETE /access_tokens/{id}`.

### Giai đoạn 4: Quản Lý Mật Khẩu & Phân Quyền Rules (2 Commits)
* **Commit 8**: `feat(api): triển khai các API đổi mật khẩu và khôi phục mật khẩu`
  * Triển khai `POST /password/change`, `POST /password/reset`, `POST /password/reset/confirm`.
* **Commit 9**: `feat(api): triển khai API GET /api/auth/rules`
  * API trả về tập luật phân quyền OPA cho user hiện tại để FE ẩn/hiện nút tính năng tương ứng.

### Giai đoạn 5: Giao Diện Demo Thô & Kiểm Thử Tự Động (2 Commits)
* **Commit 10**: `feat(demo): bổ sung các trang HTML form thô để test thủ công trên Django`
  * Tạo các template HTML đơn giản tại `/demo/login/`, `/demo/tokens/`, `/demo/permission-check/`.
* **Commit 11**: `test(auth): viết bộ unit test tự động bằng pytest cho session, PAT và OPA rules`
  * Phủ 100% test cases tự động cho Session Auth, CSRF protection, PAT Bearer headers và OPA Rego policy decisions.
