# Kế Hoạch Triển Khai Chi Tiết Giai Đoạn 2: Nhóm Session Auth & Hồ Sơ Người Dùng (3 Commits)

> **Tài liệu tham chiếu:** [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md) | [docs/implement-1.md](file:///c:/hkdn_sgod_group9/docs/implement-1.md)  
> **Phiên bản:** 1.0  
> **Trạng thái:** Sẵn sàng triển khai (Ready for Implementation)  
> **Mục tiêu:** Xây dựng nhóm 4 API quản lý phiên làm việc (`POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/register`, `GET /api/users/self`) theo chuẩn API Contract CVAT v2, phục vụ cơ chế Session Cookie + CSRF Protection.

---

## 1. Tổng Quan & Phạm Vi Giai Đoạn 2

### 1.1. Mục Tiêu Cốt Lõi
Giai đoạn 2 hiện thực hóa 4 API endpoints quan trọng nhất của phân hệ xác thực:
1. **Quản lý Phiên (Session Management)**:
   - `POST /api/auth/login`: Xác thực Email + Mật khẩu, tạo Django Session trong DB, phát sinh Cookie `sessionid` (`HttpOnly=True`) và `csrftoken` (`HttpOnly=False`).
   - `POST /api/auth/logout`: Hủy bỏ session trên server và xóa bỏ cookie phiên làm việc.
2. **Đăng Ký Tài Khoản (Registration)**:
   - `POST /api/auth/register`: Đăng ký tài khoản người dùng mới hỗ trợ định danh qua Email, kiểm tra độ an toàn mật khẩu, họ tên và danh sách điều khoản xác nhận `confirmations`.
3. **Hồ Sơ Người Dùng (Bootstrap Profile API)**:
   - `GET /api/users/self`: Trả về thông tin đầy đủ của người dùng hiện tại (`id`, `email`, `first_name`, `last_name`, `groups`, `is_staff`, `is_superuser`, `email_verified`). Đây là API được Frontend gọi ở bước khởi chạy (Bootstrap) để xác định trạng thái đăng nhập.
   - `PATCH /api/users/self`: Cho phép người dùng cập nhật thông tin cá nhân cơ bản (`first_name`, `last_name`).

### 1.2. Vị Trí Trong Lộ Trình Triển Khai (Atomic Commits Mapping)
Theo lộ trình quy định tại [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md), Giai đoạn 2 được chia nhỏ thành 3 commit độc lập:
* **Commit 3**: `feat(api): triển khai API POST /api/auth/login & POST /api/auth/logout`
* **Commit 4**: `feat(api): triển khai API POST /api/auth/register`
* **Commit 5**: `feat(api): triển khai API GET /api/users/self`

```mermaid
flowchart TD
    subgraph Phase2["GIAI ĐOẠN 2: SESSION APIS & USER PROFILE"]
        direction TB
        C3["Commit 3: Login & Logout APIs<br/>- POST /api/auth/login (sessionid & csrftoken)<br/>- POST /api/auth/logout (hủy session)"]
        C4["Commit 4: Register API<br/>- POST /api/auth/register<br/>- Xử lý confirmations & validate"]
        C5["Commit 5: User Self API<br/>- GET /api/users/self (Bootstrap check)<br/>- PATCH /api/users/self (cập nhật hồ sơ)"]
        C3 --> C4 --> C5
    end
```

---

## 2. Chi Tiết Kiến Trúc Kỹ Thuật & API Contracts

### 2.1. Chuẩn Hóa Routing & Prefix
* Prefix nhóm xác thực: `/api/auth/` (thay thế prefix cũ `/api/v1/auth/`).
* Đường dẫn hồ sơ người dùng: `/api/users/self` (độc lập với namespace auth theo đúng chuẩn CVAT REST API).

### 2.2. Đặc Tả 4 API Endpoints

#### 1. `POST /api/auth/login`
* **Quyền truy cập (Permission):** `AllowAny`
* **CSRF Exemption:** Để trình duyệt chưa có session/token có thể đăng nhập lần đầu, endpoint Login cần áp dụng `@method_decorator(ensure_csrf_cookie)` để đảm bảo gửi kèm cookie `csrftoken` về cho client ngay trong response đăng nhập thành công.
* **Request Payload (JSON):**
  ```json
  {
    "email": "user@example.com",
    "password": "SecurePassword123!"
  }
  ```
* **Xử lý Backend:**
  - Tra cứu user theo `email` (không phân biệt hoa thường).
  - Xác thực mật khẩu qua `user.check_password(password)`.
  - Gọi `django.contrib.auth.login(request, user)` -> Ghi session vào table `django_session`.
  - Sinh token CSRF qua `django.middleware.csrf.get_token(request)`.
* **Response Header:**
  - `Set-Cookie: sessionid=...; HttpOnly; Path=/; SameSite=Lax`
  - `Set-Cookie: csrftoken=...; Path=/; SameSite=Lax`
* **Response Body (200 OK):**
  ```json
  {
    "id": "c3e1e23c-f4b7-4a41-b856-11f4864fa91a",
    "email": "user@example.com",
    "first_name": "Nguyen",
    "last_name": "Van A",
    "message": "Đăng nhập thành công"
  }
  ```
* **Lỗi (400 / 401 Unauthorized):**
  ```json
  {
    "detail": "Email hoặc mật khẩu không chính xác."
  }
  ```

#### 2. `POST /api/auth/logout`
* **Quyền truy cập (Permission):** `IsAuthenticated`
* **Xử lý Backend:**
  - Gọi `django.contrib.auth.logout(request)`.
  - Xóa bỏ bản ghi session tương ứng trong cơ sở dữ liệu.
* **Response Body (200 OK):**
  ```json
  {
    "detail": "Đăng xuất thành công."
  }
  ```

#### 3. `POST /api/auth/register`
* **Quyền truy cập (Permission):** `AllowAny`
* **Request Payload (JSON):**
  ```json
  {
    "email": "newuser@example.com",
    "password": "StrongPassword123!",
    "first_name": "Tran",
    "last_name": "Van B",
    "confirmations": ["terms_of_service", "privacy_policy"]
  }
  ```
* **Validation Rules:**
  - `email`: Bắt buộc, định dạng email hợp lệ, duy nhất trong hệ thống (`unique=True`).
  - `password`: Kiểm tra qua Django Password Validators (`MinimumLengthValidator`, `CommonPasswordValidator`, `NumericPasswordValidator`).
  - `confirmations`: Danh sách chuỗi điều khoản (tùy chọn hoặc kiểm tra bắt buộc tùy cấu hình).
* **Response Body (201 Created):**
  ```json
  {
    "id": "7b58c73b-74fa-4b68-b80c-7b43a9d98e82",
    "email": "newuser@example.com",
    "first_name": "Tran",
    "last_name": "Van B",
    "message": "Đăng ký tài khoản thành công"
  }
  ```

#### 4. `GET /api/users/self` & `PATCH /api/users/self`
* **Quyền truy cập (Permission):** `IsAuthenticated`
* **GET Response Body (200 OK):**
  ```json
  {
    "id": "c3e1e23c-f4b7-4a41-b856-11f4864fa91a",
    "email": "user@example.com",
    "first_name": "Nguyen",
    "last_name": "Van A",
    "groups": ["user", "worker"],
    "is_staff": false,
    "is_superuser": false,
    "is_active": true,
    "email_verified": true,
    "date_joined": "2026-11-26T22:35:00Z"
  }
  ```
* **PATCH Request Body (JSON):**
  ```json
  {
    "first_name": "Nguyen",
    "last_name": "Van C"
  }
  ```

---

## 3. Kế Hoạch Triển Khai Chi Tiết Từng Bước

### PHẦN 1: THỰC HIỆN COMMIT 3
**Commit Message:** `feat(api): triển khai API POST /api/auth/login & POST /api/auth/logout`

#### Bước 3.1: Xây Dựng Serializer Cho Login
* Tạo `LoginSerializer` trong `backend/accounts/serializers.py`:
  - Trường `email` (`EmailField(required=True)`) và `password` (`CharField(write_only=True)`).
  - Phương thức `validate()` kiểm tra tính hợp lệ của tài khoản qua `user.check_password()`.
  - Kiểm tra cờ `user.is_active`.

#### Bước 3.2: Xây Dựng `LoginView` & `LogoutView`
* Trong `backend/accounts/views.py`:
  - Triển khai `LoginView(APIView)`:
    - Bọc decorator `@method_decorator(ensure_csrf_cookie, name="dispatch")`.
    - Sau khi validate thành công, gọi `auth_login(request, user)`.
    - Gọi `get_token(request)` để kích hoạt sinh cookie CSRF.
  - Triển khai `LogoutView(APIView)`:
    - `permission_classes = [permissions.IsAuthenticated]`.
    - Gọi `auth_logout(request)`.

#### Bước 3.3: Định Tuyến URLs
* Cập nhật `backend/accounts/urls.py` và `backend/config/urls.py`:
  - Đăng ký `path("login", LoginView.as_view(), name="auth_login")` và `path("logout", LogoutView.as_view(), name="auth_logout")`.
  - Cập nhật `config/urls.py` chuyển prefix thành `api/auth/`.

#### Bước 3.4: Viết Unit Tests & Commit 3
* Viết test trong `backend/accounts/tests/test_login_logout.py`:
  - Đăng nhập thành công với email và password -> Nhận sessionid và csrftoken.
  - Đăng nhập sai mật khẩu -> 400/401.
  - Đăng xuất thành công -> Session bị hủy.
* Chạy Ruff linter và Pytest.
* Commit bằng Git / Jujutsu:
  ```bash
  git commit -m "feat(api): triển khai API POST /api/auth/login & POST /api/auth/logout"
  ```

---

### PHẦN 2: THỰC HIỆN COMMIT 4
**Commit Message:** `feat(api): triển khai API POST /api/auth/register`

#### Bước 4.1: Cập Nhật `RegisterSerializer`
* Cập nhật `RegisterSerializer` trong `backend/accounts/serializers.py`:
  - Thêm trường `confirmations = serializers.ListField(child=serializers.CharField(), required=False, default=list)`.
  - Validate mật khẩu qua `django.contrib.auth.password_validation.validate_password`.
  - Hàm `create()` lưu user mới với `email = email.lower()`.

#### Bước 4.2: Cập Nhật `RegisterView`
* Triển khai `RegisterView(generics.CreateAPIView)` tại `backend/accounts/views.py`.
* Định tuyến tại `backend/accounts/urls.py`: `path("register", RegisterView.as_view(), name="auth_register")`.

#### Bước 4.3: Viết Unit Tests & Commit 4
* Bổ sung test cases trong `backend/accounts/tests/test_register.py`:
  - Đăng ký tài khoản mới thành công -> 201 Created.
  - Đăng ký trùng email -> 400 Bad Request.
  - Đăng ký với mật khẩu yếu -> 400 Bad Request.
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(api): triển khai API POST /api/auth/register"
  ```

---

### PHẦN 3: THỰC HIỆN COMMIT 5
**Commit Message:** `feat(api): triển khai API GET /api/users/self`

#### Bước 5.1: Xây Dựng `UserSelfSerializer`
* Tạo `UserSelfSerializer` trong `backend/accounts/serializers.py`:
  - Trích xuất: `id`, `email`, `first_name`, `last_name`, `is_staff`, `is_superuser`, `is_active`, `date_joined`.
  - Trường `groups`: `serializers.SerializerMethodField()` trả về danh sách tên nhóm/role (`["admin"]`, `["worker"]`, `["user"]`).
  - Trường `email_verified`: `serializers.SerializerMethodField()` (mặc định `True`).

#### Bước 5.2: Xây Dựng `UserSelfView`
* Tạo class `UserSelfView(generics.RetrieveUpdateAPIView)` tại `backend/accounts/views.py`:
  - `permission_classes = [permissions.IsAuthenticated]`.
  - `get_object(self)` trả về `self.request.user`.
  - Hỗ trợ `GET` (xem hồ sơ) và `PATCH` (sửa họ tên).

#### Bước 5.3: Đăng Ký URL `/api/users/self`
* Đăng ký trực tiếp trong `backend/config/urls.py`:
  ```python
  path("api/users/self", UserSelfView.as_view(), name="user_self"),
  ```

#### Bước 5.4: Viết Unit Tests & Commit 5
* Viết test trong `backend/accounts/tests/test_users_self.py`:
  - Gọi `GET /api/users/self` khi đã đăng nhập session -> 200 OK với đầy đủ trường dữ liệu.
  - Gọi `GET /api/users/self` khi chưa đăng nhập -> 401/403.
  - Gọi `PATCH /api/users/self` cập nhật `first_name` và `last_name` -> 200 OK.
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(api): triển khai API GET /api/users/self"
  ```

---

## 4. Đặc Tả Chi Tiết Mã Nguồn Cần Triển Khai

### 4.1. `backend/accounts/serializers.py`

```python
from __future__ import annotations

from typing import Any
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

User = get_user_model()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs.get("email", "").lower().strip()
        password = attrs.get("password", "")

        user = authenticate(
            request=self.context.get("request"),
            email=email,
            password=password,
        )

        if not user:
            # Fallback nếu backend authenticate mặc định không nhận email parameter
            try:
                candidate = User.objects.get(email__iexact=email)
                if candidate.check_password(password):
                    user = candidate
            except User.DoesNotExist:
                user = None

        if not user:
            raise serializers.ValidationError(
                "Email hoặc mật khẩu không chính xác."
            )

        if not user.is_active:
            raise serializers.ValidationError("Tài khoản đã bị vô hiệu hóa.")

        attrs["user"] = user
        return attrs


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={"input_type": "password"},
    )
    first_name = serializers.CharField(required=False, allow_blank=True, default="")
    last_name = serializers.CharField(required=False, allow_blank=True, default="")
    confirmations = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )

    class Meta:
        model = User
        fields = ("id", "email", "password", "first_name", "last_name", "confirmations")
        read_only_fields = ("id",)
        extra_kwargs = {
            "email": {
                "error_messages": {
                    "unique": "Email này đã được sử dụng trên hệ thống.",
                }
            }
        }

    def create(self, validated_data: dict[str, Any]) -> Any:
        validated_data.pop("confirmations", None)
        validated_data["email"] = validated_data["email"].lower().strip()
        return User.objects.create_user(**validated_data)


class UserSelfSerializer(serializers.ModelSerializer):
    groups = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "groups",
            "is_staff",
            "is_superuser",
            "is_active",
            "email_verified",
            "date_joined",
        )
        read_only_fields = (
            "id",
            "email",
            "groups",
            "is_staff",
            "is_superuser",
            "is_active",
            "email_verified",
            "date_joined",
        )

    def get_groups(self, obj: Any) -> list[str]:
        return list(obj.groups.values_list("name", flat=True))

    def get_email_verified(self, obj: Any) -> bool:
        return True
```

---

### 4.2. `backend/accounts/views.py`

```python
from __future__ import annotations

from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    LoginSerializer,
    RegisterSerializer,
    UserSelfSerializer,
    UserUpdateSerializer,
)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class LoginView(APIView):
    """
    Đăng nhập bằng Email và Password.
    Ghi nhận Django Session và gửi về Cookie sessionid + csrftoken.
    """
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Authentication"],
        summary="Đăng nhập hệ thống (Session Auth)",
        request=LoginSerializer,
        responses={
            200: OpenApiResponse(description="Đăng nhập thành công, đã thiết lập session cookie"),
            400: OpenApiResponse(description="Email hoặc mật khẩu không chính xác"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        auth_login(request, user)
        # Đảm bảo token CSRF được khởi tạo và ghi vào cookie
        get_token(request)

        return Response(
            {
                "id": str(user.id),
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "message": "Đăng nhập thành công",
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """
    Đăng xuất và hủy bỏ phiên làm việc Session trên server.
    """
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Authentication"],
        summary="Đăng xuất khỏi hệ thống",
        responses={200: OpenApiResponse(description="Đăng xuất thành công")},
    )
    def post(self, request, *args, **kwargs):
        auth_logout(request)
        return Response({"detail": "Đăng xuất thành công."}, status=status.HTTP_200_OK)


class RegisterView(generics.CreateAPIView):
    """
    Đăng ký tài khoản người dùng mới.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer

    @extend_schema(
        tags=["Authentication"],
        summary="Đăng ký tài khoản mới",
        responses={
            201: OpenApiResponse(response=UserSelfSerializer, description="Đăng ký thành công"),
            400: OpenApiResponse(description="Dữ liệu không hợp lệ hoặc email đã tồn tại"),
        },
    )
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "id": str(user.id),
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "message": "Đăng ký tài khoản thành công",
            },
            status=status.HTTP_201_CREATED,
        )


class UserSelfView(generics.RetrieveUpdateAPIView):
    """
    Xem và cập nhật thông tin hồ sơ của chính người dùng hiện tại (Bootstrap Check).
    """
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return UserUpdateSerializer
        return UserSelfSerializer

    def get_object(self):
        return self.request.user
```

---

### 4.3. Cấu Hình Routing URLs

#### `backend/accounts/urls.py`
```python
from django.urls import path
from .views import LoginView, LogoutView, RegisterView

urlpatterns = [
    path("login", LoginView.as_view(), name="auth_login"),
    path("logout", LogoutView.as_view(), name="auth_logout"),
    path("register", RegisterView.as_view(), name="auth_register"),
]
```

#### `backend/config/urls.py`
```python
from django.contrib import admin
from django.urls import include, path
from accounts.views import UserSelfView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/users/self", UserSelfView.as_view(), name="user_self"),
]
```

---

## 5. Ma Trận Kiểm Thử Tự Động (Test Matrix & Verification)

| ID | Test Case | Method & Endpoint | Payload / Điều Kiện | Kỳ Vọng |
| :--- | :--- | :--- | :--- | :--- |
| **TC-SESS-01** | Đăng nhập thành công | `POST /api/auth/login` | Email + Pass đúng | `200 OK`, có `sessionid` & `csrftoken` trong cookie |
| **TC-SESS-02** | Đăng nhập sai pass | `POST /api/auth/login` | Email đúng, Pass sai | `400 Bad Request` |
| **TC-SESS-03** | Đăng xuất thành công | `POST /api/auth/logout` | Client có session | `200 OK`, session bị xóa trong DB |
| **TC-SESS-04** | Đăng xuất chưa đăng nhập | `POST /api/auth/logout` | Không có session | `401 Unauthorized` / `403 Forbidden` |
| **TC-REG-01** | Đăng ký thành công | `POST /api/auth/register` | Email mới, Pass mạnh, confirmations | `201 Created`, user được lưu trong DB |
| **TC-REG-02** | Đăng ký trùng email | `POST /api/auth/register` | Email đã tồn tại | `400 Bad Request` ("Email này đã được sử dụng") |
| **TC-SELF-01** | Bootstrap hồ sơ | `GET /api/users/self` | Đã đăng nhập session | `200 OK`, chứa `id`, `email`, `groups`, `is_staff` |
| **TC-SELF-02** | Bootstrap unauthenticated | `GET /api/users/self` | Không có session | `401 Unauthorized` / `403 Forbidden` |
| **TC-SELF-03** | Cập nhật họ tên | `PATCH /api/users/self` | `{ "first_name": "New" }` | `200 OK`, tên được cập nhật |

---

## 6. Tiêu Chuẩn Nghiệm Thu (Definition of Done)

- [ ] 4 endpoints (`login`, `logout`, `register`, `users/self`) hoạt động đúng spec CVAT.
- [ ] Cookie `sessionid` được gửi về dưới dạng `HttpOnly=True`.
- [ ] Cookie `csrftoken` được gửi về dưới dạng `HttpOnly=False`.
- [ ] 3 commit atomic (Commit 3, Commit 4, Commit 5) được thực hiện với commit message chuẩn.
- [ ] 100% test cases trong ma trận kiểm thử pass thành công.
- [ ] Toàn bộ code đạt chuẩn `ruff check` và `ruff format`.
