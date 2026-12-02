# Kế Hoạch Triển Khai Chi Tiết Giai Đoạn 1: Nền Tảng Xác Thực & Phân Quyền (Core & OPA)

> **Tài liệu tham chiếu:** [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md)  
> **Phiên bản:** 1.0  
> **Trạng thái:** Sẵn sàng triển khai (Ready for Implementation)  
> **Mục tiêu:** Chuyển đổi toàn bộ nền tảng từ cơ chế SimpleJWT sang chuẩn CVAT v2: Session Cookie + CSRF Protection và tích hợp Engine phân quyền OPA (Open Policy Agent) với file quy tắc Rego.

---

## 1. Tổng Quan & Phạm Vi Giai Đoạn 1

### 1.1. Mục Tiêu Cốt Lõi
Giai đoạn 1 đóng vai trò là "móng cọc" kiến trúc cho toàn bộ đợt rebuild phân hệ Authentication & Authorization. Giai đoạn này tập trung giải quyết 2 bài toán nền tảng:
1. **Loại bỏ hoàn toàn SimpleJWT & Thiết lập Session Authentication + CSRF**:
   - Gỡ bỏ thư viện `djangorestframework-simplejwt` và ứng dụng blacklist token khỏi Django.
   - Chuyển `DEFAULT_AUTHENTICATION_CLASSES` của Django REST Framework (DRF) sang `SessionAuthentication`.
   - Cấu hình an toàn cho Cookies (`sessionid` HttpOnly, `csrftoken` readable) và thiết lập CORS credentials để tương thích 100% với React SPA (Vite tại `http://localhost:5173`).
   - Dọn dẹp các module liên kết JWT trong `accounts` để đảm bảo hệ thống không bị lỗi crash khi khởi động và chuẩn bị sẵn sàng cho nhóm API mới ở Giai đoạn 2.
2. **Xây Dựng Engine Phân Quyền OPA (Open Policy Agent) & Quy Tắc Rego**:
   - Thiết lập cấu trúc module `backend/authentication/policies/`.
   - Soạn thảo bộ luật phân quyền chuẩn CVAT `authz.rego` theo gói `cvat.authz`.
   - Xây dựng class `OPAEvaluator` hỗ trợ cơ chế kép (Dual-Engine): vừa có thể giao tiếp với OPA Service daemon qua HTTP REST API (khi chạy production/docker), vừa tích hợp sẵn **Local Policy Engine fallback** (chạy in-memory bằng Python) giúp test suite và môi trường dev hoạt động độc lập, không phụ thuộc service ngoài.
   - Xây dựng DRF Permission Bridge `HasOPAPermission` kế thừa `rest_framework.permissions.BasePermission` để sẵn sàng nhúng vào bất kỳ DRF View/ViewSet nào.

### 1.2. Vị Trí Trong Lộ Trình Triển Khai (Plan Mapping)
Theo lộ trình tổng thể tại `docs/plan.md`, Giai đoạn 1 bao gồm 2 commit atomic đầu tiên:
* **Commit 1**: `feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF`
* **Commit 2**: `feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz`

```mermaid
flowchart TD
    subgraph Phase1["GIAI ĐOẠN 1: NỀN TẢNG & PHÂN QUYỀN (implement-1.md)"]
        direction TB
        C1["Commit 1: Session Auth & CSRF Setup<br/>- Gỡ SimpleJWT<br/>- Cấu hình Session & CSRF Cookies<br/>- Thiết lập CORS credentials"]
        C2["Commit 2: OPA Rego Engine & Evaluator<br/>- authz.rego policy<br/>- OPAEvaluator (Dual-Engine)<br/>- HasOPAPermission DRF Bridge"]
        C1 --> C2
    end

    subgraph Phase2["GIAI ĐOẠN 2: SESSION APIS & USER PROFILE"]
        direction TB
        C3["Commit 3: Login & Logout APIs"]
        C4["Commit 4: Register API"]
        C5["Commit 5: User Self API (/api/users/self)"]
        C3 --> C4 --> C5
    end

    Phase1 --> Phase2
```

---

## 2. Chi Tiết Kiến Trúc Kỹ Thuật

### 2.1. Cơ Chế Session Authentication & CSRF Protection

#### Cơ Chế Cookie Song Hành
Khi client giao tiếp với Backend Django, 2 loại cookie độc lập sẽ được gửi qua trình duyệt:

| Tên Cookie | Giá Trị & Bản Chất | Cờ `HttpOnly` | Mục Đích Bảo Mật |
| :--- | :--- | :--- | :--- |
| **`sessionid`** | Chuỗi hash phiên đăng nhập của Django Session trong DB | **`True`** | Ngăn chặn hoàn toàn JavaScript (XSS) đọc trộm token phiên. Trình duyệt tự động đính kèm cookie này trong mọi HTTP request. |
| **`csrftoken`** | Chuỗi token bảo vệ chống tấn công CSRF | **`False`** | Cho phép thư viện HTTP Client (Axios/Fetch) đọc từ `document.cookie` và gửi ngược lại lên header `X-CSRFTOKEN` trong các request ghi (`POST`, `PATCH`, `DELETE`). |

#### Cấu Hình CORS & Cookies Chuẩn (Django 6.x + React Vite)
* `CORS_ALLOW_CREDENTIALS = True`: Bắt buộc để trình duyệt chấp nhận trao đổi Cookie xuyên nguồn (Cross-Origin) giữa port `5173` và `8000`.
* `CORS_ALLOWED_ORIGINS = ["http://localhost:5173"]`: Whitelist domain của frontend.
* `CSRF_TRUSTED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]`: Bắt buộc từ Django 4.x trở lên khi xử lý CSRF request từ origin khác.
* `SESSION_COOKIE_SAMESITE = "Lax"`: Cân bằng giữa bảo mật CSRF và trải nghiệm điều hướng.
* `CSRF_COOKIE_SAMESITE = "Lax"`: Đồng bộ cùng session cookie.

---

### 2.2. Kiến Trúc Phân Quyền Đa Tầng OPA (Open Policy Agent) & Rego

#### 1. Mô Hình Vai Trò CVAT Hợp Nhất (RBAC & ABAC)
Hệ thống kết hợp kiểm soát truy cập dựa trên vai trò hệ thống (**Global Roles**) và vai trò trên từng tài nguyên (**Resource Roles**):
* **Global Roles**:
  * `superuser` / `staff` (Admin): Có quyền lực tối cao, bypass toàn bộ rào chắn phân quyền.
  * `user`: Người dùng bình thường, có thể tạo mới các tài nguyên (Project, Task, Job) do mình làm chủ.
  * `worker`: Người dùng chuyên thực hiện gán nhãn, chỉ được thao tác trên các Task/Job được phân công (`assignee`).
* **Resource Roles**:
  * `owner`: Chủ sở hữu tài nguyên (Project/Task/Job), có toàn quyền CRUD trên tài nguyên đó.
  * `assignee`: Người được phân công thực hiện hoặc review công việc.

#### 2. Đặc Tả File Luật Rego (`backend/authentication/policies/authz.rego`)
Gói quy tắc: `package cvat.authz`

```rego
package cvat.authz

default allow = false

# 1. Quyền tối cao dành cho Superuser
allow {
    input.user.is_superuser == true
}

# 2. Quyền tối cao dành cho Staff
allow {
    input.user.is_staff == true
}

# 3. Chủ sở hữu tài nguyên (Owner) có toàn quyền thao tác (view, update, delete)
allow {
    input.user.id == input.resource.owner_id
}

# 4. Người được phân công (Assignee) có quyền xem (view) tài nguyên
allow {
    input.action == "view"
    input.user.id == input.resource.assignee_id
}

# 5. Người được phân công (Assignee) có quyền cập nhật dữ liệu gán nhãn trên Job
allow {
    input.action == "update"
    input.resource.type == "job"
    input.user.id == input.resource.assignee_id
}
```

#### 3. Chuẩn Hóa Input OPA (Input Schema)
Đối tượng `input` nạp vào evaluator có cấu trúc JSON như sau:

```json
{
  "user": {
    "id": "c3e1e23c-f4b7-4a41-b856-11f4864fa91a",
    "email": "user@example.com",
    "is_superuser": false,
    "is_staff": false,
    "groups": ["worker"]
  },
  "action": "view",
  "resource": {
    "type": "job",
    "owner_id": "c3e1e23c-f4b7-4a41-b856-11f4864fa91a",
    "assignee_id": "c3e1e23c-f4b7-4a41-b856-11f4864fa91a"
  }
}
```

#### 4. Thiết Kế Class `OPAEvaluator` (Dual-Engine Architecture)
Để đảm bảo tính độc lập và khả năng chạy kiểm thử tự động mọi lúc mọi nơi mà không bắt buộc khởi chạy OPA binary hay Docker container, `OPAEvaluator` được thiết kế theo mô hình 2 chế độ:
1. **Remote OPA Mode (HTTP REST API)**:
   - Nếu thiết lập `settings.OPA_URL` (ví dụ: `http://localhost:8181/v1/data/cvat/authz/allow`), evaluator sẽ gửi HTTP POST request tới server OPA thật.
   - Phù hợp môi trường Staging/Production với hạ tầng CVAT chuẩn.
2. **Local Fallback Engine (In-Memory Simulator)**:
   - Khi không cấu hình `OPA_URL` hoặc server OPA không phản hồi (hoặc trong môi trường test), evaluator sẽ tự động thực thi logic đối soát tương đương 100% với file `authz.rego`.
   - Giúp test suite chạy nhanh, nhẹ, 100% deterministic và không phụ thuộc network.

```mermaid
flowchart LR
    Request["Request từ DRF View"] --> HasOPAPermission["HasOPAPermission (DRF Bridge)"]
    HasOPAPermission --> OPAEvaluator["OPAEvaluator.evaluate()"]
    OPAEvaluator --> CheckConfig{"Có OPA_URL &<br/>OPA Online?"}
    CheckConfig -- "Có" --> RemoteOPA["HTTP POST tới OPA Daemon<br/>(http://localhost:8181/...)"]
    CheckConfig -- "Không / Fallback" --> LocalEngine["Local Policy Engine<br/>(Nạp & đối chiếu quy tắc Rego)"]
    RemoteOPA --> Result{"allow == true?"}
    LocalEngine --> Result
    Result -- "True" --> Accept["200 OK / Cho phép truy cập"]
    Result -- "False" --> Reject["403 Forbidden"]
```

---

## 3. Kế Hoạch Triển Khai Chi Tiết Từng Bước

### PHẦN 1: THỰC HIỆN COMMIT 1
**Commit Message:** `feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF`

#### Bước 1.1: Gỡ Bỏ Thư Viện SimpleJWT
* Sử dụng package manager `uv` để gỡ bỏ `djangorestframework-simplejwt` khỏi `backend/pyproject.toml` và môi trường ảo `.venv`:
  ```bash
  cd backend
  uv remove djangorestframework-simplejwt
  ```
* Kiểm tra `backend/pyproject.toml` đảm bảo mục `dependencies` không còn chứa `djangorestframework-simplejwt`.

#### Bước 1.2: Cập Nhật `backend/config/settings.py`
Thực hiện các thay đổi cấu hình sau trong `settings.py`:
1. **`INSTALLED_APPS`**:
   - Xóa bỏ `"rest_framework_simplejwt.token_blacklist"`.
2. **`REST_FRAMEWORK`**:
   - Thay thế `DEFAULT_AUTHENTICATION_CLASSES`:
     ```python
     REST_FRAMEWORK = {
         "DEFAULT_AUTHENTICATION_CLASSES": (
             "rest_framework.authentication.SessionAuthentication",
         ),
         "DEFAULT_PERMISSION_CLASSES": (
             "rest_framework.permissions.IsAuthenticated",
         ),
         "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
     }
     ```
3. **Cấu Hình Session & CSRF Cookies**:
   - Bổ sung các thiết lập bảo mật Cookie cho Session và CSRF:
     ```python
     # Session & CSRF Cookie Settings
     SESSION_COOKIE_HTTPONLY = True
     SESSION_COOKIE_SAMESITE = "Lax"
     SESSION_COOKIE_AGE = 60 * 60 * 24 * 7  # 7 ngày duy trì phiên
     SESSION_SAVE_EVERY_REQUEST = True

     CSRF_COOKIE_HTTPONLY = False  # Bắt buộc False để Axios/JS đọc được token CSRF
     CSRF_COOKIE_SAMESITE = "Lax"
     CSRF_TRUSTED_ORIGINS = [
         "http://localhost:5173",
         "http://127.0.0.1:5173",
     ]
     ```
4. **Cấu Hình CORS**:
   - Đảm bảo `CORS_ALLOW_CREDENTIALS = True`:
     ```python
     CORS_ALLOW_CREDENTIALS = True
     CORS_ALLOWED_ORIGINS = [
         "http://localhost:5173",
     ]
     ```
5. **Xóa Bỏ Khối `SIMPLE_JWT`**:
   - Xóa bỏ hoàn toàn dictionary `SIMPLE_JWT = { ... }` và biến `timedelta` không còn sử dụng.

#### Bước 1.3: Dọn Dẹp Các Import SimpleJWT Trong `backend/accounts/`
Để bảo đảm toàn bộ hệ thống Django khởi chạy sạch sẽ (không gặp lỗi `ModuleNotFoundError: No module named 'rest_framework_simplejwt'`):
1. **`backend/accounts/views.py`**:
   - Gỡ bỏ import `from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView`.
   - Tạm thời comment hoặc chuyển đổi `CustomTokenObtainPairView` và `CustomTokenRefreshView` sang dạng placeholder chuẩn bị cho Giai đoạn 2 (hoặc gỡ bỏ khỏi `urls.py`).
2. **`backend/accounts/serializers.py`**:
   - Gỡ bỏ import `from rest_framework_simplejwt...`.
   - Loại bỏ các serializer `CustomTokenObtainPairSerializer` và `LogoutSerializer` phụ thuộc vào `RefreshToken`.
3. **`backend/accounts/urls.py`**:
   - Loại bỏ các endpoint `token/` và `token/refresh/` cũ của JWT.

#### Bước 1.4: Viết Bộ Test Kiểm Thử Cấu Hình Session & CSRF
* Tạo file test `backend/accounts/tests/test_session_csrf_setup.py` kiểm tra:
  - Cấu hình settings chuẩn (`SESSION_COOKIE_HTTPONLY == True`, `CSRF_COOKIE_HTTPONLY == False`, `CORS_ALLOW_CREDENTIALS == True`).
  - DRF `DEFAULT_AUTHENTICATION_CLASSES` chứa `SessionAuthentication` và không chứa `JWTAuthentication`.
  - Kiểm tra cơ chế Session Authentication khi client gọi API với session hợp lệ.

#### Bước 1.5: Kiểm Tra Linter & Commit 1
* Chạy kiểm tra định dạng code:
  ```bash
  uv run ruff check .
  ```
* Thực hiện commit 1 bằng `jj` hoặc `git`:
  ```bash
  git add .
  git commit -m "feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF"
  ```

---

### PHẦN 2: THỰC HIỆN COMMIT 2
**Commit Message:** `feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz`

#### Bước 2.1: Khởi Tạo Cấu Trúc Module Policies
Tạo cây thư mục mới tại `backend/authentication/`:
```text
backend/
├── authentication/
│   ├── __init__.py
│   ├── policies/
│   │   ├── __init__.py
│   │   ├── authz.rego
│   │   ├── opa_evaluator.py
│   │   └── permissions.py
│   └── tests/
│       ├── __init__.py
│       └── test_opa_evaluator.py
```

#### Bước 2.2: Soạn Thảo Bộ Quy Tắc Rego (`backend/authentication/policies/authz.rego`)
* Tạo file `authz.rego` với đầy đủ các rule cho Superuser, Staff, Owner, Assignee View, và Assignee Update Job.

#### Bước 2.3: Xây Dựng Engine Đánh Giá `OPAEvaluator` (`opa_evaluator.py`)
Module này phụ trách:
1. `prepare_input(user, action, resource, context=None) -> dict`:
   - Chuẩn hóa thông tin `user` (hỗ trợ cả Django `User` model lẫn raw `dict`). Trích xuất `id`, `email`, `is_superuser`, `is_staff`, `groups`.
   - Chuẩn hóa `action` thành lowercase string (`"view"`, `"create"`, `"update"`, `"delete"`).
   - Chuẩn hóa `resource` (hỗ trợ cả Model instance lẫn raw `dict` chứa `type`, `owner_id`, `assignee_id`).
2. `evaluate(user, action, resource, context=None) -> bool`:
   - Kiểm tra nếu `settings.OPA_URL` được cấu hình, gửi HTTP request tới OPA.
   - Nếu không có `OPA_URL` hoặc kết nối thất bại, tự động chuyển sang chế độ `_evaluate_local()`.
3. `_evaluate_local(input_data: dict) -> bool`:
   - Thực thi thuật toán đối soát chuẩn xác 100% theo các mệnh đề trong `authz.rego`:
     - Rule 1: `input.user.is_superuser == true` -> `True`
     - Rule 2: `input.user.is_staff == true` -> `True`
     - Rule 3: `input.user.id == input.resource.owner_id` -> `True`
     - Rule 4: `input.action == "view" and input.user.id == input.resource.assignee_id` -> `True`
     - Rule 5: `input.action == "update" and input.resource.type == "job" and input.user.id == input.resource.assignee_id` -> `True`
     - Mặc định: `False`.

#### Bước 2.4: Xây Dựng DRF Permission Class `HasOPAPermission` (`permissions.py`)
Tạo class `HasOPAPermission(BasePermission)`:
* Tự động ánh xạ phương thức HTTP (`GET` -> `view`, `POST` -> `create`, `PUT`/`PATCH` -> `update`, `DELETE` -> `delete`).
* Giao tiếp tự động với `OPAEvaluator` trong cả 2 hook:
  - `has_permission(self, request, view)`: Đánh giá quyền chung ở cấp độ View/List.
  - `has_object_permission(self, request, view, obj)`: Đánh giá quyền chi tiết trên từng instance cụ thể (Project, Task, Job).

#### Bước 2.5: Viết Bộ Unit Tests Toàn Diện Cho OPA Module
* Tạo file `backend/authentication/tests/test_opa_evaluator.py` kiểm thử đầy đủ các ma trận quyền:
  1. Superuser có quyền trên mọi action và resource.
  2. Staff có quyền trên mọi action và resource.
  3. Owner có full quyền trên resource của mình, không có quyền trên resource người khác.
  4. Assignee có quyền `view` task/job được gán, không có quyền `view` task/job người khác.
  5. Assignee có quyền `update` trên `job`, nhưng **không** có quyền `update` trên `task` hay `project`.
  6. Assignee **không** có quyền `delete` trên bất kỳ resource nào.
  7. Worker không liên quan bị từ chối (`allow == False`).
  8. Anonymous user bị từ chối (`allow == False`).
  9. DRF Permission `HasOPAPermission` từ chối hoặc cho phép tương ứng với HTTP methods.

#### Bước 2.6: Kiểm Tra Linter & Commit 2
* Chạy linter:
  ```bash
  uv run ruff check .
  ```
* Chạy unit tests OPA:
  ```bash
  uv run pytest authentication/tests/test_opa_evaluator.py
  ```
* Thực hiện commit 2 bằng `jj` hoặc `git`:
  ```bash
  git add .
  git commit -m "feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz"
  ```

---

## 4. Đặc Tả Chi Tiết Mã Nguồn Cần Triển Khai

### 4.1. `backend/config/settings.py` (Đoạn Cấu Hình Thay Đổi)

```python
# ==============================================================================
# AUTHENTICATION & SECURITY SETTINGS (CVAT STANDARD)
# ==============================================================================

# Gỡ bỏ simplejwt khỏi INSTALLED_APPS
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    "accounts",
    "datasets",
    "annotations",
    "imports",
]

# DRF Chuyển sang SessionAuthentication
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# Cấu hình Cookie Session & CSRF
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7  # 7 ngày
SESSION_SAVE_EVERY_REQUEST = True

CSRF_COOKIE_HTTPONLY = False  # Client JS/Axios cần đọc cookie này
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# CORS thiết lập trao đổi Cookie
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
]
CORS_EXPOSE_HEADERS = ["Content-Type", "X-CSRFToken"]

# URL OPA Service (Tùy chọn, để trống sẽ dùng Local Evaluator Fallback)
OPA_URL = env("OPA_URL", default=None)
```

---

### 4.2. `backend/authentication/policies/authz.rego`

```rego
package cvat.authz

# Mặc định cấm tất cả truy cập
default allow = false

# 1. Superuser có toàn quyền
allow {
    input.user.is_superuser == true
}

# 2. Staff/Admin có toàn quyền
allow {
    input.user.is_staff == true
}

# 3. Chủ sở hữu tài nguyên (Project / Task / Job) có toàn quyền
allow {
    input.user.id == input.resource.owner_id
}

# 4. Người được phân công (Assignee) có quyền xem dữ liệu
allow {
    input.action == "view"
    input.user.id == input.resource.assignee_id
}

# 5. Người được phân công (Assignee) có quyền cập nhật dữ liệu gán nhãn cho Job
allow {
    input.action == "update"
    input.resource.type == "job"
    input.user.id == input.resource.assignee_id
}
```

---

### 4.3. `backend/authentication/policies/opa_evaluator.py`

```python
"""
Module đánh giá phân quyền OPA (Open Policy Agent) theo chuẩn CVAT.
Hỗ trợ cơ chế Dual-Engine: OPA Server qua HTTP và Local Fallback Engine.
"""

from __future__ import annotations

import logging
from typing import Any
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class OPAEvaluator:
    """
    Evaluator chịu trách nhiệm chuẩn hóa input và đối soát các quy tắc phân quyền.
    """

    @classmethod
    def prepare_input(
        cls,
        user: Any,
        action: str,
        resource: Any = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Chuẩn hóa dữ liệu đầu vào thành payload JSON chuẩn của OPA:
        {
            "user": { "id": str, "email": str, "is_superuser": bool, "is_staff": bool, "groups": list },
            "action": str,
            "resource": { "type": str, "owner_id": str, "assignee_id": str }
        }
        """
        # 1. Chuẩn hóa thông tin User
        if user is None or getattr(user, "is_anonymous", False):
            user_data = {
                "id": None,
                "email": "",
                "is_superuser": False,
                "is_staff": False,
                "groups": [],
            }
        elif isinstance(user, dict):
            user_data = {
                "id": str(user.get("id")) if user.get("id") else None,
                "email": user.get("email", ""),
                "is_superuser": bool(user.get("is_superuser", False)),
                "is_staff": bool(user.get("is_staff", False)),
                "groups": user.get("groups", []),
            }
        else:
            groups = []
            if hasattr(user, "groups"):
                groups = list(user.groups.values_list("name", flat=True))
            user_data = {
                "id": str(user.id) if getattr(user, "id", None) else None,
                "email": getattr(user, "email", ""),
                "is_superuser": bool(getattr(user, "is_superuser", False)),
                "is_staff": bool(getattr(user, "is_staff", False)),
                "groups": groups,
            }

        # 2. Chuẩn hóa Action
        action_clean = str(action).lower().strip()

        # 3. Chuẩn hóa Resource
        resource_data: dict[str, Any] = {
            "type": "",
            "owner_id": None,
            "assignee_id": None,
        }

        if isinstance(resource, dict):
            resource_data["type"] = str(resource.get("type", "")).lower()
            resource_data["owner_id"] = (
                str(resource.get("owner_id")) if resource.get("owner_id") else None
            )
            resource_data["assignee_id"] = (
                str(resource.get("assignee_id")) if resource.get("assignee_id") else None
            )
        elif resource is not None:
            # Nếu là Django Model instance
            res_type = getattr(resource, "_meta", None)
            resource_data["type"] = res_type.model_name if res_type else type(resource).__name__.lower()
            
            owner_id = getattr(resource, "owner_id", None) or getattr(resource, "owner", None)
            if hasattr(owner_id, "id"):
                owner_id = owner_id.id
            resource_data["owner_id"] = str(owner_id) if owner_id else None

            assignee_id = getattr(resource, "assignee_id", None) or getattr(resource, "assignee", None)
            if hasattr(assignee_id, "id"):
                assignee_id = assignee_id.id
            resource_data["assignee_id"] = str(assignee_id) if assignee_id else None

        return {
            "user": user_data,
            "action": action_clean,
            "resource": resource_data,
            "context": context or {},
        }

    @classmethod
    def evaluate(
        cls,
        user: Any,
        action: str,
        resource: Any = None,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """
        Đánh giá xem user có quyền thực hiện action trên resource hay không.
        Trả về True nếu được phép, False nếu bị từ chối.
        """
        input_data = cls.prepare_input(user, action, resource, context)
        opa_url = getattr(settings, "OPA_URL", None)

        if opa_url:
            try:
                response = requests.post(
                    opa_url,
                    json={"input": input_data},
                    timeout=2.0,
                )
                if response.status_code == 200:
                    data = response.json()
                    # OPA trả về {"result": true/false} hoặc {"result": {"allow": true/false}}
                    result = data.get("result")
                    if isinstance(result, dict):
                        return bool(result.get("allow", False))
                    return bool(result)
            except Exception as exc:
                logger.warning(
                    "Không thể kết nối OPA Server tại %s: %s. Chuyển sang Local Evaluator.",
                    opa_url,
                    exc,
                )

        # Fallback về Local Engine
        return cls._evaluate_local(input_data)

    @classmethod
    def _evaluate_local(cls, input_data: dict[str, Any]) -> bool:
        """
        Động cơ đối chiếu quy tắc local in-memory (mô phỏng chuẩn xác 100% authz.rego).
        """
        user = input_data.get("user", {})
        action = input_data.get("action", "")
        resource = input_data.get("resource", {})

        # Người dùng vô danh (chưa đăng nhập) -> Không có quyền
        user_id = user.get("id")
        if not user_id:
            return False

        # Rule 1: Superuser có toàn quyền
        if user.get("is_superuser") is True:
            return True

        # Rule 2: Staff có toàn quyền
        if user.get("is_staff") is True:
            return True

        # Rule 3: Chủ sở hữu tài nguyên (Owner) có toàn quyền
        owner_id = resource.get("owner_id")
        if owner_id and user_id == owner_id:
            return True

        # Rule 4: Người được phân công (Assignee) có quyền view tài nguyên
        assignee_id = resource.get("assignee_id")
        if action == "view" and assignee_id and user_id == assignee_id:
            return True

        # Rule 5: Assignee có quyền update trên job
        if (
            action == "update"
            and resource.get("type") == "job"
            and assignee_id
            and user_id == assignee_id
        ):
            return True

        # Mặc định từ chối tất cả
        return False
```

---

### 4.4. `backend/authentication/policies/permissions.py`

```python
"""
DRF Permission Bridge: Kết nối DRF API Views với OPA Evaluator.
"""

from __future__ import annotations

from typing import Any
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .opa_evaluator import OPAEvaluator


class HasOPAPermission(BasePermission):
    """
    DRF Permission Class kiểm tra quyền thông qua OPAEvaluator.
    Tự động map HTTP Method sang Action của OPA:
    - GET, HEAD, OPTIONS -> "view"
    - POST -> "create"
    - PUT, PATCH -> "update"
    - DELETE -> "delete"
    """

    METHOD_ACTION_MAP = {
        "GET": "view",
        "HEAD": "view",
        "OPTIONS": "view",
        "POST": "create",
        "PUT": "update",
        "PATCH": "update",
        "DELETE": "delete",
    }

    def get_action(self, request: Request, view: APIView) -> str:
        """Lấy action tương ứng từ HTTP method hoặc thuộc tính của view."""
        if hasattr(view, "action") and getattr(view, "action"):
            custom_action = getattr(view, "action")
            action_map = {
                "list": "view",
                "retrieve": "view",
                "create": "create",
                "update": "update",
                "partial_update": "update",
                "destroy": "delete",
            }
            return action_map.get(custom_action, custom_action)
        return self.METHOD_ACTION_MAP.get(request.method, "view")

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Kiểm tra quyền ở cấp độ danh sách / view."""
        if not request.user or not request.user.is_authenticated:
            return False

        # Superuser và staff luôn được bypass
        if request.user.is_superuser or request.user.is_staff:
            return True

        action = self.get_action(request, view)
        resource_hint = getattr(view, "opa_resource_type", None)
        resource = {"type": resource_hint} if resource_hint else None

        # Cho phép create hoặc view list nếu action là view/create
        return OPAEvaluator.evaluate(
            user=request.user,
            action=action,
            resource=resource,
        )

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        """Kiểm tra quyền chi tiết trên từng đối tượng (object-level)."""
        if not request.user or not request.user.is_authenticated:
            return False

        action = self.get_action(request, view)
        return OPAEvaluator.evaluate(
            user=request.user,
            action=action,
            resource=obj,
        )
```

---

## 5. Ma Trận Kiểm Thử Tự Động (Test Matrix & Verification)

### 5.1. Ma Trận Test Cases Cho Commit 1 (Session & CSRF Setup)
File test: `backend/accounts/tests/test_session_csrf_setup.py`

| ID | Tên Test Case | Điều Kiện Thử Nghiệm | Kỳ Vọng Đầu Ra |
| :--- | :--- | :--- | :--- |
| **TC-SEC-01** | Kiểm tra cấu hình Session Cookie | Khởi động Django settings | `SESSION_COOKIE_HTTPONLY == True`, `SESSION_COOKIE_SAMESITE == "Lax"` |
| **TC-SEC-02** | Kiểm tra cấu hình CSRF Cookie | Khởi động Django settings | `CSRF_COOKIE_HTTPONLY == False`, `CSRF_COOKIE_SAMESITE == "Lax"` |
| **TC-SEC-03** | Kiểm tra CORS Credentials | Khởi động Django settings | `CORS_ALLOW_CREDENTIALS == True`, `http://localhost:5173` trong Whitelist |
| **TC-SEC-04** | Kiểm tra DRF Auth Classes | Kiểm tra cấu hình DRF | Chứa `SessionAuthentication`, **không** chứa `JWTAuthentication` |
| **TC-SEC-05** | Truy cập unauthenticated | Gửi request tới protected view không có session | Nhận mã lỗi HTTP `401 Unauthorized` |

---

### 5.2. Ma Trận Test Cases Cho Commit 2 (OPA Policies & Evaluator)
File test: `backend/authentication/tests/test_opa_evaluator.py`

| ID | Tên Test Case | Vai Trò (User) | Action | Tài Nguyên (Resource) | Kết Quả Kỳ Vọng |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TC-OPA-01** | Superuser bypass | Superuser | delete | Project (người khác) | `True` (Được phép) |
| **TC-OPA-02** | Staff bypass | Staff/Admin | update | Task (người khác) | `True` (Được phép) |
| **TC-OPA-03** | Owner CRUD | User A (Owner) | delete | Project A (owner=User A) | `True` (Được phép) |
| **TC-OPA-04** | Non-owner từ chối | User B | update | Project A (owner=User A) | `False` (Bị cấm) |
| **TC-OPA-05** | Assignee view Job | Worker (Assignee) | view | Job A (assignee=Worker) | `True` (Được phép) |
| **TC-OPA-06** | Assignee update Job | Worker (Assignee) | update | Job A (type=job, assignee=Worker) | `True` (Được phép) |
| **TC-OPA-07** | Assignee update Task | Worker (Assignee) | update | Task A (type=task, assignee=Worker) | `False` (Chỉ cho phép view) |
| **TC-OPA-08** | Assignee delete Job | Worker (Assignee) | delete | Job A (assignee=Worker) | `False` (Bị cấm) |
| **TC-OPA-09** | Unrelated Worker | Worker B | view | Job A (assignee=Worker A) | `False` (Bị cấm) |
| **TC-OPA-10** | Anonymous User | Anonymous | view | Project A | `False` (Bị cấm) |
| **TC-OPA-11** | DRF Bridge Object Check | Worker (Assignee) | GET | Job Object | Cho phép truy cập |

---

## 6. Hướng Dẫn Thao Tác Version Control (Jujutsu / Git)

Để tuân thủ chiến lược Atomic Commits quy định tại `docs/plan.md`, các thao tác dòng lệnh được thực hiện tuần tự như sau:

### Quy Trình Thực Hiện Commit 1
```bash
# 1. Chuyển vào thư mục backend và gỡ bỏ SimpleJWT
cd backend
uv remove djangorestframework-simplejwt

# 2. Chỉnh sửa settings.py, accounts/serializers.py, accounts/views.py, accounts/urls.py
# 3. Viết test case Session & CSRF setup
# 4. Kiểm tra mã nguồn bằng Ruff
uv run ruff check .
uv run ruff format .

# 5. Kiểm tra test
uv run pytest accounts/tests/test_session_csrf_setup.py

# 6. Tạo Commit 1
# Dùng Git:
git add backend/pyproject.toml backend/uv.lock backend/config/settings.py backend/accounts/
git commit -m "feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF"

# Hoặc dùng Jujutsu (jj):
# jj describe -m "feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF"
# jj new
```

### Quy Trình Thực Hiện Commit 2
```bash
# 1. Khởi tạo module authentication/policies/ và authentication/tests/
# 2. Tạo authz.rego, opa_evaluator.py, permissions.py
# 3. Viết bộ unit test test_opa_evaluator.py
# 4. Kiểm tra mã nguồn bằng Ruff
uv run ruff check authentication/
uv run ruff format authentication/

# 5. Chạy toàn bộ test OPA
uv run pytest authentication/tests/test_opa_evaluator.py

# 6. Tạo Commit 2
# Dùng Git:
git add backend/authentication/
git commit -m "feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz"

# Hoặc dùng Jujutsu (jj):
# jj describe -m "feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz"
# jj new
```

---

## 7. Tiêu Chuẩn Nghiệm Thu & Sẵn Sàng Chuyển Giao (Definition of Done)

Giai đoạn 1 được xem là hoàn thành và đủ điều kiện để chuyển giao sang Giai đoạn 2 khi đáp ứng đầy đủ các tiêu chí sau:

- [ ] Gói `djangorestframework-simplejwt` đã được gỡ bỏ sạch sẽ khỏi môi trường và `pyproject.toml`.
- [ ] Django khởi chạy không còn bất kỳ warning hay exception nào liên quan tới simplejwt.
- [ ] Cấu hình Session & CSRF Cookies đạt chuẩn (`SESSION_COOKIE_HTTPONLY=True`, `CSRF_COOKIE_HTTPONLY=False`).
- [ ] CORS credentials đã bật và chấp nhận origin từ frontend Vite (`http://localhost:5173`).
- [ ] Module `backend/authentication/policies/` được khởi tạo hoàn chỉnh với file luật `authz.rego`.
- [ ] Class `OPAEvaluator` hoạt động ổn định ở cả 2 chế độ (Remote OPA & Local In-Memory Fallback).
- [ ] Lớp phân quyền DRF `HasOPAPermission` sẵn sàng gắn vào các View của Giai đoạn 2 và các app `datasets`, `annotations`.
- [ ] 100% test cases của Giai đoạn 1 trong `test_session_csrf_setup.py` và `test_opa_evaluator.py` pass thành công.
- [ ] Toàn bộ code mới đạt chuẩn linter và formatter của `ruff` không có cảnh báo.
- [ ] Lịch sử commit thể hiện đúng 2 atomic commits theo quy chuẩn.
