# Kế Hoạch Triển Khai Chi Tiết Giai Đoạn 3: Phân Hệ Personal Access Tokens - PAT (2 Commits)

> **Tài liệu tham chiếu:** [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md) | [docs/implement-1.md](file:///c:/hkdn_sgod_group9/docs/implement-1.md) | [docs/implement-2.md](file:///c:/hkdn_sgod_group9/docs/implement-2.md)  
> **Phiên bản:** 1.0  
> **Trạng thái:** Sẵn sàng triển khai (Ready for Implementation)  
> **Mục tiêu:** Xây dựng app Django mới `access_tokens` để cấp phát và quản lý Personal Access Tokens (PAT) theo chuẩn CVAT, phục vụ xác thực CLI/SDK ngoài qua Header `Authorization: Bearer <token>`, hoàn thiện trọn bộ 6 API CRUD cho PAT.

---

## 1. Tổng Quan & Phạm Vi Giai Đoạn 3

### 1.1. Mục Tiêu Cốt Lõi
Sau khi đã hoàn thiện cơ chế Session Authentication cho trình duyệt Web ở Giai đoạn 1 & 2, hệ thống cần giải quyết bài toán xác thực cho các ứng dụng ngoại vi (Python SDK, script tự động, CLI tools) không duy trì cookie:
1. **Khởi tạo Django App `access_tokens`**:
   - Model `PersonalAccessToken`: Quản lý token theo user, lưu hash bảo mật (`token_hash` bằng SHA-256 thay vì plaintext), tên đại diện `name`, ngày hết hạn `expiry_date`, quyền hạn `read_only`, ngày tạo `created_date`, lần sử dụng cuối `last_used`.
2. **Cơ chế Xác thực Bearer Token (`TokenAuthentication`)**:
   - Xây dựng authentication backend kế thừa `rest_framework.authentication.BaseAuthentication`.
   - Bắt header `Authorization: Bearer <raw_token>`.
   - Tính hash của raw token và đối chiếu trong bảng `access_tokens_personalaccesstoken`.
   - Kiểm tra ngày hết hạn (`expiry_date`) và cấm ghi dữ liệu nếu token có cờ `read_only=True` khi thực hiện `POST`/`PUT`/`PATCH`/`DELETE`.
   - Bổ sung `access_tokens.authentication.TokenAuthentication` vào `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']`.
3. **Triển Khai Nhóm 6 API Quản Lý Token (`/api/auth/access_tokens`)**:
   - `GET /api/auth/access_tokens`: Xem danh sách tất cả token của tài khoản.
   - `POST /api/auth/access_tokens`: Tạo mới token, trả về giá trị chuỗi thô (raw token) duy nhất 1 lần.
   - `GET /api/auth/access_tokens/self`: Xem thông tin của chính token đang gửi request.
   - `GET /api/auth/access_tokens/{id}`: Xem chi tiết một token theo ID.
   - `PATCH /api/auth/access_tokens/{id}`: Chỉnh sửa token (`name`, `expiry_date`, `read_only`).
   - `DELETE /api/auth/access_tokens/{id}`: Thu hồi / xóa token.

### 1.2. Vị Trí Trong Lộ Trình Triển Khai (Atomic Commits Mapping)
Theo [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md), Giai đoạn 3 được chia làm 2 commit:
* **Commit 6**: `feat(pat): tạo model PersonalAccessToken và API xem danh sách / tạo mới token`
* **Commit 7**: `feat(pat): triển khai các API xem chi tiết, token hiện tại, cập nhật và thu hồi PAT`

```mermaid
flowchart TD
    subgraph Phase3["GIAI ĐOẠN 3: PERSONAL ACCESS TOKENS (PAT)"]
        direction TB
        C6["Commit 6: Model PAT & Tạo / Liệt kê<br/>- App access_tokens<br/>- Model PersonalAccessToken (SHA-256 hash)<br/>- TokenAuthentication Backend<br/>- GET & POST /api/auth/access_tokens"]
        C7["Commit 7: Chi tiết, Token Hiện Tại & Thu hồi<br/>- GET /api/auth/access_tokens/self<br/>- GET /api/auth/access_tokens/{id}<br/>- PATCH /api/auth/access_tokens/{id}<br/>- DELETE /api/auth/access_tokens/{id}"]
        C6 --> C7
    end
```

---

## 2. Chi Tiết Kiến Trúc Kỹ Thuật

### 2.1. Thiết Kế Cơ Sở Dữ Liệu (`PersonalAccessToken`)

```text
Table: access_tokens_personalaccesstoken
├── id (UUID, PK, default=uuid4)
├── user_id (FK -> accounts_user.id, on_delete=CASCADE)
├── name (CharField, max_length=128)
├── token_hash (CharField, max_length=64, unique=True, index=True)
├── prefix (CharField, max_length=8)  -- e.g. "sgod_pat" để hiển thị gợi ý
├── read_only (BooleanField, default=False)
├── expiry_date (DateTimeField, null=True, blank=True)
├── last_used (DateTimeField, null=True, blank=True)
├── created_date (DateTimeField, auto_now_add=True)
└── updated_date (DateTimeField, auto_now=True)
```

#### Nguyên Tắc Bảo Mật:
- Raw Token được tạo ngẫu nhiên bằng `secrets.token_urlsafe(32)`.
- Server **chỉ lưu trữ hash SHA-256** của token: `token_hash = hashlib.sha256(raw_token.encode()).hexdigest()`.
- Raw token **chỉ được gửi về client 1 lần duy nhất** trong response `POST /api/auth/access_tokens`. Sau đó, không ai (kể cả admin) có thể đọc lại token gốc.

### 2.2. Cơ Chế Xác Thực `TokenAuthentication`
* Luồng kiểm tra request:
  1. Đọc header `Authorization`. Nếu định dạng không phải `Bearer <token>` -> Bỏ qua cho authentication class tiếp theo (SessionAuth).
  2. Tính `hash = hashlib.sha256(token.encode()).hexdigest()`.
  3. Tìm kiếm record trong `PersonalAccessToken` theo `token_hash = hash`.
  4. Nếu không tìm thấy -> Ném lỗi `exceptions.AuthenticationFailed("Token không hợp lệ hoặc đã bị thu hồi.")`.
  5. Nếu `expiry_date` đã qua so với thời gian hiện tại (`timezone.now()`) -> Ném lỗi `exceptions.AuthenticationFailed("Token đã hết hạn.")`.
  6. Nếu token có cờ `read_only = True` và request method thuộc nhóm ghi (`POST`, `PUT`, `PATCH`, `DELETE`) -> Ném lỗi `exceptions.PermissionDenied("Token này chỉ có quyền đọc (read-only).")`.
  7. Cập nhật `last_used = timezone.now()`.
  8. Gắn đối tượng `token` vào `request.auth = token` và trả về `(token.user, token)`.

---

## 3. Kế Hoạch Triển Khai Chi Tiết Từng Bước

### PHẦN 1: THỰC HIỆN COMMIT 6
**Commit Message:** `feat(pat): tạo model PersonalAccessToken và API xem danh sách / tạo mới token`

#### Bước 6.1: Khởi Tạo Django App `access_tokens`
```bash
cd backend
.\.venv\Scripts\python.exe manage.py startapp access_tokens
```
* Đăng ký `"access_tokens"` vào `INSTALLED_APPS` trong `backend/config/settings.py`.
* Bổ sung `"access_tokens.authentication.TokenAuthentication"` vào `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']`.

#### Bước 6.2: Xây Dựng Model `PersonalAccessToken`
* Trong `backend/access_tokens/models.py`:
  - Khai báo model với các trường theo đặc tả kiến trúc.
  - Viết method `create_token(cls, user, name, expiry_date=None, read_only=False)`:
    - Sinh raw token: `raw_token = "sgod_" + secrets.token_urlsafe(32)`.
    - Tính SHA-256 hash.
    - Lưu vào database và trả về tuple `(token_instance, raw_token)`.

#### Bước 6.3: Xây Dựng `TokenAuthentication`
* Tạo file `backend/access_tokens/authentication.py`:
  - Kế thừa `rest_framework.authentication.BaseAuthentication`.
  - Kiểm tra Header `Authorization: Bearer ...`.
  - Cập nhật `last_used` và kiểm tra `read_only`.

#### Bước 6.4: Xây Dựng Serializers & Views Cho Danh Sách & Tạo Mới
* Trong `backend/access_tokens/serializers.py`:
  - `AccessTokenReadSerializer`: Hiển thị `id`, `name`, `prefix`, `read_only`, `expiry_date`, `created_date`, `last_used` (không bao giờ lộ `token_hash`).
  - `AccessTokenCreateSerializer`: Nhận `name`, `expiry_date`, `read_only`. Trả về thêm trường `token` (raw token value duy nhất 1 lần).
* Trong `backend/access_tokens/views.py`:
  - Triển khai `AccessTokenListCreateView(generics.ListCreateAPIView)`:
    - `GET /api/auth/access_tokens`: Trả về danh sách token của `request.user`.
    - `POST /api/auth/access_tokens`: Tạo token mới và trả về raw value.

#### Bước 6.5: Định Tuyến URLs & Tạo Migration
* Tạo `backend/access_tokens/urls.py` và include vào `backend/config/urls.py`:
  ```python
  # config/urls.py
  path("api/auth/access_tokens", AccessTokenListCreateView.as_view(), name="access_tokens_list_create"),
  ```
* Tạo migration:
  ```bash
  .\.venv\Scripts\python.exe manage.py makemigrations access_tokens
  ```

#### Bước 6.6: Viết Unit Tests & Commit 6
* Viết test `backend/access_tokens/tests/test_tokens_create_list.py`:
  - Tạo token thành công, nhận raw token value.
  - Danh sách token chỉ hiển thị token của chính user gọi request.
  - Sử dụng raw token qua header `Authorization: Bearer <raw_token>` gọi API thành công.
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(pat): tạo model PersonalAccessToken và API xem danh sách / tạo mới token"
  ```

---

### PHẦN 2: THỰC HIỆN COMMIT 7
**Commit Message:** `feat(pat): triển khai các API xem chi tiết, token hiện tại, cập nhật và thu hồi PAT`

#### Bước 7.1: Triển Khai API `GET /api/auth/access_tokens/self`
* Trong `backend/access_tokens/views.py`:
  - Class `AccessTokenSelfView(APIView)`:
    - Kiểm tra `request.auth` (được gắn bởi `TokenAuthentication`).
    - Nếu request xác thực bằng Session thay vì Bearer token -> Báo lỗi `400 Bad Request` ("Yêu cầu này phải được gửi bằng Personal Access Token").
    - Trả về thông tin chi tiết của chính token đang dùng.

#### Bước 7.2: Triển Khai API Xem Chi Tiết, Sửa & Thu Hồi Token
* Trong `backend/access_tokens/views.py`:
  - Class `AccessTokenDetailView(generics.RetrieveUpdateDestroyAPIView)`:
    - Xử lý các request tới `/api/auth/access_tokens/{id}`.
    - `GET`: Xem thông tin token theo ID (chỉ xem được token do mình sở hữu).
    - `PATCH`: Cho phép cập nhật `name`, `expiry_date`, `read_only`.
    - `DELETE`: Xóa token khỏi DB (thu hồi vĩnh viễn), trả về `204 No Content`.

#### Bước 7.3: Cập Nhật URL Patterns
* Bổ sung routes vào `backend/access_tokens/urls.py`:
  ```python
  path("self", AccessTokenSelfView.as_view(), name="access_tokens_self"),
  path("<uuid:pk>", AccessTokenDetailView.as_view(), name="access_tokens_detail"),
  ```

#### Bước 7.4: Viết Unit Tests & Commit 7
* Viết test `backend/access_tokens/tests/test_tokens_detail_revoke.py`:
  - Gọi `/api/auth/access_tokens/self` bằng Bearer token trả về đúng thông tin token đó.
  - Cập nhật token (`PATCH`) đổi tên hoặc đổi cờ `read_only`.
  - Token `read_only = True` bị chặn khi gửi request `POST`/`DELETE`.
  - Xóa token (`DELETE`) -> Token bị thu hồi ngay lập tức, không thể dùng tiếp.
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(pat): triển khai các API xem chi tiết, token hiện tại, cập nhật và thu hồi PAT"
  ```

---

## 4. Đặc Tả Chi Tiết Mã Nguồn Cần Triển Khai

### 4.1. `backend/access_tokens/models.py`

```python
from __future__ import annotations

import hashlib
import secrets
import uuid
from typing import Any
from django.conf import settings
from django.db import models
from django.utils import timezone


class PersonalAccessToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="access_tokens",
    )
    name = models.CharField(max_length=128)
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    prefix = models.CharField(max_length=16, default="sgod")
    read_only = models.BooleanField(default=False)
    expiry_date = models.DateTimeField(null=True, blank=True)
    last_used = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_date"]

    def __str__(self) -> str:
        return f"{self.name} ({self.user.email})"

    @property
    def is_expired(self) -> bool:
        if self.expiry_date and timezone.now() > self.expiry_date:
            return True
        return False

    @classmethod
    def hash_token(cls, raw_token: str) -> str:
        return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()

    @classmethod
    def create_token(
        cls,
        user: Any,
        name: str,
        expiry_date: Any = None,
        read_only: bool = False,
    ) -> tuple[PersonalAccessToken, str]:
        raw_token = f"sgod_{secrets.token_urlsafe(32)}"
        token_hash = cls.hash_token(raw_token)
        instance = cls.objects.create(
            user=user,
            name=name,
            token_hash=token_hash,
            prefix=raw_token[:8],
            expiry_date=expiry_date,
            read_only=read_only,
        )
        return instance, raw_token
```

---

### 4.2. `backend/access_tokens/authentication.py`

```python
from __future__ import annotations

from typing import Any
from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import PersonalAccessToken


class TokenAuthentication(authentication.BaseAuthentication):
    """
    Xác thực bằng Personal Access Token (Bearer Token).
    Header: Authorization: Bearer <personal_access_token>
    """
    keyword = "Bearer"

    def authenticate(self, request: Any) -> tuple[Any, PersonalAccessToken] | None:
        auth_header = authentication.get_authorization_header(request).split()

        if not auth_header or auth_header[0].lower() != self.keyword.lower().encode():
            return None

        if len(auth_header) == 1:
            raise exceptions.AuthenticationFailed("Thiếu giá trị token trong header Authorization.")
        if len(auth_header) > 2:
            raise exceptions.AuthenticationFailed("Header Authorization không hợp lệ.")

        try:
            raw_token = auth_header[1].decode("utf-8")
        except UnicodeError:
            raise exceptions.AuthenticationFailed("Token chứa ký tự không hợp lệ.")

        token_hash = PersonalAccessToken.hash_token(raw_token)
        try:
            token = PersonalAccessToken.objects.select_related("user").get(token_hash=token_hash)
        except PersonalAccessToken.DoesNotExist:
            raise exceptions.AuthenticationFailed("Token không hợp lệ hoặc đã bị thu hồi.")

        if not token.user.is_active:
            raise exceptions.AuthenticationFailed("Tài khoản người dùng đã bị vô hiệu hóa.")

        if token.is_expired:
            raise exceptions.AuthenticationFailed("Token đã hết hạn.")

        # Kiểm tra giới hạn Read-only đối với các thao tác ghi dữ liệu
        if token.read_only and request.method not in ("GET", "HEAD", "OPTIONS"):
            raise exceptions.PermissionDenied("Token này chỉ có quyền đọc (Read-only).")

        # Cập nhật thời điểm sử dụng cuối cùng
        PersonalAccessToken.objects.filter(id=token.id).update(last_used=timezone.now())

        return (token.user, token)
```

---

## 5. Ma Trận Kiểm Thử Tự Động (Test Matrix & Verification)

| ID | Test Case | Endpoint | Điều Kiện Thử Nghiệm | Kết Quả Kỳ Vọng |
| :--- | :--- | :--- | :--- | :--- |
| **TC-PAT-01** | Tạo token mới | `POST /api/auth/access_tokens` | Payload name, expiry_date | `201 Created`, nhận được raw token 1 lần duy nhất |
| **TC-PAT-02** | Xem danh sách token | `GET /api/auth/access_tokens` | Authenticated | `200 OK`, không chứa token_hash |
| **TC-PAT-03** | Gọi API bằng PAT | Bất kỳ protected API | `Authorization: Bearer <token>` | `200 OK`, `last_used` được cập nhật |
| **TC-PAT-04** | Token hết hạn | Bất kỳ protected API | Token có `expiry_date` trong quá khứ | `401 Unauthorized` ("Token đã hết hạn") |
| **TC-PAT-05** | Token read-only ghi dữ liệu | Protected API (POST/PATCH) | Token có `read_only = True` | `403 Forbidden` ("Token này chỉ có quyền đọc") |
| **TC-PAT-06** | Xem token hiện tại | `GET /api/auth/access_tokens/self` | Gọi bằng Bearer Token | `200 OK`, trả về đúng token object |
| **TC-PAT-07** | Cập nhật token | `PATCH /api/auth/access_tokens/{id}` | Đổi name, expiry_date | `200 OK`, thông tin cập nhật |
| **TC-PAT-08** | Thu hồi token | `DELETE /api/auth/access_tokens/{id}` | Xóa token của mình | `204 No Content`, gọi lại Bearer báo 401 |
| **TC-PAT-09** | Xóa token người khác | `DELETE /api/auth/access_tokens/{id}` | ID token của user khác | `404 Not Found` |

---

## 6. Tiêu Chuẩn Nghiệm Thu (Definition of Done)

- [ ] App `access_tokens` được cấu hình hoàn chỉnh trong Django.
- [ ] Model `PersonalAccessToken` lưu hash SHA-256 an toàn, không lộ raw token.
- [ ] Class `TokenAuthentication` hỗ trợ xác thực Bearer token, kiểm tra hạn dùng và quyền read-only.
- [ ] Hoàn thành trọn vẹn 6 API CRUD token.
- [ ] 2 commits atomic (Commit 6, Commit 7) tuân thủ đúng định dạng.
- [ ] 100% test cases trong ma trận kiểm thử pass thành công.
