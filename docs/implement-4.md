# Kế Hoạch Triển Khai Chi Tiết Giai Đoạn 4: Quản Lý Mật Khẩu & Phân Quyền Rules (2 Commits)

> **Tài liệu tham chiếu:** [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md) | [docs/implement-1.md](file:///c:/hkdn_sgod_group9/docs/implement-1.md) | [docs/implement-2.md](file:///c:/hkdn_sgod_group9/docs/implement-2.md) | [docs/implement-3.md](file:///c:/hkdn_sgod_group9/docs/implement-3.md)  
> **Phiên bản:** 1.0  
> **Trạng thái:** Sẵn sàng triển khai (Ready for Implementation)  
> **Mục tiêu:** Xây dựng nhóm API quản lý mật khẩu an toàn (`/api/auth/password/*`) và API trích xuất quy tắc phân quyền OPA (`GET /api/auth/rules`) phục vụ việc ẩn/hiện các nút thao tác nghiệp vụ trên giao diện Frontend.

---

## 1. Tổng Quan & Phạm Vi Giai Đoạn 4

### 1.1. Mục Tiêu Cốt Lõi
Giai đoạn 4 tập trung hoàn tất 2 khối tính năng thiết yếu còn lại của phân hệ xác thực & phân quyền:
1. **Phân Hệ Quản Lý Mật Khẩu An Toàn (Password Management - 3 APIs)**:
   - `POST /api/auth/password/change`: Cho phép người dùng đang đăng nhập đổi mật khẩu, xác minh mật khẩu cũ, kiểm tra chính sách mật khẩu và duy trì phiên đăng nhập không bị ngắt (`update_session_auth_hash`).
   - `POST /api/auth/password/reset`: Tiếp nhận yêu cầu quên mật khẩu, sinh token đặt lại mật khẩu an toàn qua `default_token_generator` và gửi liên kết khôi phục qua email. Áp dụng kỹ thuật chống dò quét tài khoản (User Enumeration Defense).
   - `POST /api/auth/password/reset/confirm`: Xác thực bộ đôi `uid` + `token` và thiết lập mật khẩu mới.
2. **Phân Hệ Phân Quyền Giao Diện - OPA Rules API (1 API)**:
   - `GET /api/auth/rules`: API tổng hợp các quyền hạn (permissions / capabilities) của người dùng hiện tại dựa trên vai trò hệ thống (`admin`, `user`, `worker`) và bộ luật OPA.
   - Frontend sẽ tiêu thụ API này để kiểm soát trạng thái hiển thị (Render/Hide/Disable) của các nút chức năng trên UI: nút "Tạo Project", "Tạo Task", "Xóa Dữ liệu", "Gán Nhãn", "Review Annotations".

### 1.2. Vị Trí Trong Lộ Trình Triển Khai (Atomic Commits Mapping)
Theo lộ trình tại [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md), Giai đoạn 4 được phân tách thành 2 commits:
* **Commit 8**: `feat(api): triển khai các API đổi mật khẩu và khôi phục mật khẩu`
* **Commit 9**: `feat(api): triển khai API GET /api/auth/rules`

```mermaid
flowchart TD
    subgraph Phase4["GIAI ĐOẠN 4: QUẢN LÝ MẬT KHẨU & PHÂN QUYỀN RULES"]
        direction TB
        C8["Commit 8: Quản Lý Mật Khẩu<br/>- POST /api/auth/password/change<br/>- POST /api/auth/password/reset<br/>- POST /api/auth/password/reset/confirm"]
        C9["Commit 9: OPA Rules API<br/>- GET /api/auth/rules<br/>- Trích xuất capabilities theo vai trò cho Frontend"]
        C8 --> C9
    end
```

---

## 2. Chi Tiết Kiến Trúc Kỹ Thuật

### 2.1. Luồng Khôi Phục Mật Khẩu (Password Reset Flow)

```mermaid
sequenceDiagram
    autonumber
    actor User as Người dùng
    participant FE as React Web UI
    participant BE as Django API
    participant Mail as Mailer Service

    User->>FE: Bấm "Quên mật khẩu" & nhập email
    FE->>BE: POST /api/auth/password/reset { email }
    Note over BE: Tra cứu email (nếu không có vẫn trả 200 OK)
    BE->>BE: Mã hóa uidb64 = urlsafe_base64_encode(user.id)<br/>token = default_token_generator.make_token(user)
    BE->>Mail: Gửi email link: /auth/password/reset/confirm?uid=...&token=...
    BE-->>FE: 200 OK {"detail": "Email hướng dẫn đã được gửi."}
    
    User->>FE: Mở email & nhấp link khôi phục
    FE->>BE: POST /api/auth/password/reset/confirm { uid, token, new_password }
    BE->>BE: Giải mã uid & kiểm tra check_token(user, token)
    BE->>BE: user.set_password(new_password) & user.save()
    BE-->>FE: 200 OK {"detail": "Đặt lại mật khẩu thành công."}
```

#### Nguyên Tắc Bảo Mật:
1. **User Enumeration Defense**: Nếu email gửi lên không tồn tại trong hệ thống, backend vẫn trả về HTTP 200 kèm thông báo thành công giống hệt trường hợp email hợp lệ. Điều này ngăn kẻ xấu quét dò danh sách email người dùng.
2. **One-Time Token**: Token của `default_token_generator` phụ thuộc vào `user.password`. Do đó ngay khi đổi mật khẩu thành công, token cũ lập tức bị vô hiệu hóa vĩnh viễn.

---

### 2.2. Kiến Trúc API Quy Tắc Phân Quyền (`GET /api/auth/rules`)
Frontend cần một endpoint nhẹ và nhanh để xác định quyền hạn của người dùng mà không cần gửi toàn bộ ma trận dữ liệu:
* **Response Payload Chuẩn:**
  ```json
  {
    "roles": ["user"],
    "is_admin": false,
    "is_staff": false,
    "rules": {
      "projects": {
        "can_create": true,
        "can_view_all": false
      },
      "tasks": {
        "can_create": true
      },
      "jobs": {
        "can_update_assigned": true
      },
      "system": {
        "can_manage_users": false,
        "can_view_analytics": false
      }
    }
  }
  ```

---

## 3. Kế Hoạch Triển Khai Chi Tiết Từng Bước

### PHẦN 1: THỰC HIỆN COMMIT 8
**Commit Message:** `feat(api): triển khai các API đổi mật khẩu và khôi phục mật khẩu`

#### Bước 8.1: Xây Dựng Serializers Cho Password
Trong `backend/accounts/serializers.py`:
1. `PasswordChangeSerializer`:
   - Trường `old_password` và `new_password`.
   - Validate `old_password` qua `user.check_password()`.
   - Validate `new_password` không trùng mật khẩu cũ và đạt chuẩn Django Password Validators.
2. `PasswordResetRequestSerializer`:
   - Nhận trường `email`.
3. `PasswordResetConfirmSerializer`:
   - Nhận `uid`, `token`, `new_password`.
   - Giải mã `uid`, tra cứu `user`, kiểm tra `default_token_generator.check_token()`.

#### Bước 8.2: Xây Dựng Views Xử Lý
Trong `backend/accounts/views.py`:
1. `PasswordChangeView(APIView)`:
   - `permission_classes = [permissions.IsAuthenticated]`.
   - Sau khi lưu mật khẩu mới, gọi `update_session_auth_hash(request, user)` để session hiện tại không bị logout.
2. `PasswordResetRequestView(APIView)`:
   - `permission_classes = [permissions.AllowAny]`.
   - Tra cứu user, tạo token khôi phục và gửi email qua `django.core.mail.send_mail`.
3. `PasswordResetConfirmView(APIView)`:
   - `permission_classes = [permissions.AllowAny]`.
   - Validate và thực hiện đặt mật khẩu mới.

#### Bước 8.3: Định Tuyến URLs Nhóm Password
Cập nhật `backend/accounts/urls.py`:
```python
path("password/change", PasswordChangeView.as_view(), name="auth_password_change"),
path("password/reset", PasswordResetRequestView.as_view(), name="auth_password_reset"),
path("password/reset/confirm", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm"),
```

#### Bước 8.4: Viết Unit Tests & Commit 8
* Viết test `backend/accounts/tests/test_password_management.py`:
  - Đổi mật khẩu thành công với mật khẩu cũ hợp lệ.
  - Đổi mật khẩu thất bại khi mật khẩu cũ sai.
  - Quên mật khẩu gửi mail thành công (kiểm tra `mail.outbox`).
  - Quên mật khẩu với email không tồn tại vẫn trả về 200 OK.
  - Xác nhận đổi mật khẩu thành công với uid và token hợp lệ.
  - Token sai hoặc hết hạn bị từ chối 400 Bad Request.
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(api): triển khai các API đổi mật khẩu và khôi phục mật khẩu"
  ```

---

### PHẦN 2: THỰC HIỆN COMMIT 9
**Commit Message:** `feat(api): triển khai API GET /api/auth/rules`

#### Bước 9.1: Xây Dựng Service Trích Xuất Rules (`rules_service.py`)
Tạo file `backend/authentication/policies/rules_service.py`:
* Hàm `get_user_rules(user) -> dict`:
  - Trích xuất danh sách roles/groups của user.
  - Nếu `user.is_superuser` hoặc `user.is_staff` -> Cấp full quyền (`can_create = True`, `can_view_all = True`, `can_manage_users = True`).
  - Nếu user thuộc role `worker` -> Cấp quyền cập nhật gán nhãn trên job, không được tạo Project/Task mới.
  - Nếu user thuộc role `user` tiêu chuẩn -> Cấp quyền tạo Project, Task, Job.

#### Bước 9.2: Xây Dựng View `AuthRulesView`
Tạo `AuthRulesView(APIView)` trong `backend/accounts/views.py`:
* `permission_classes = [permissions.IsAuthenticated]`.
* Gọi `rules_service.get_user_rules(request.user)`.
* Trả về HTTP 200 JSON.

#### Bước 9.3: Định Tuyến URL `/api/auth/rules`
Đăng ký route trong `backend/accounts/urls.py`:
```python
path("rules", AuthRulesView.as_view(), name="auth_rules"),
```

#### Bước 9.4: Viết Unit Tests & Commit 9
* Viết test `backend/authentication/tests/test_auth_rules_api.py`:
  - Gọi API rules khi chưa đăng nhập -> 401/403.
  - Admin/Superuser nhận full quyền.
  - Standard user nhận quyền tạo project/task.
  - Worker nhận quyền hạn chế (chỉ thao tác trên job được giao).
* Chạy Ruff linter và Pytest.
* Commit:
  ```bash
  git commit -m "feat(api): triển khai API GET /api/auth/rules"
  ```

---

## 4. Đặc Tả Chi Tiết Mã Nguồn Cần Triển Khai

### 4.1. Serializers Mật Khẩu (`backend/accounts/serializers.py`)

```python
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
    )

    def validate_old_password(self, value: str) -> str:
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Mật khẩu hiện tại không chính xác.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": "Mật khẩu mới không được trùng với mật khẩu cũ."}
            )
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            uid_decoded = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            raise serializers.ValidationError({"uid": "Liên kết khôi phục không hợp lệ."})

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError({"token": "Token khôi phục không hợp lệ hoặc đã hết hạn."})

        attrs["user"] = user
        return attrs
```

---

### 4.2. Rules Service (`backend/authentication/policies/rules_service.py`)

```python
from __future__ import annotations

from typing import Any


def get_user_rules(user: Any) -> dict[str, Any]:
    """
    Trích xuất danh mục quyền hạn phục vụ Frontend UI rendering.
    """
    is_admin = bool(getattr(user, "is_superuser", False) or getattr(user, "is_staff", False))
    groups = []
    if hasattr(user, "groups"):
        groups = list(user.groups.values_list("name", flat=True))

    is_worker = "worker" in groups and not is_admin

    if is_admin:
        return {
            "roles": ["admin"] + groups,
            "is_admin": True,
            "is_staff": True,
            "rules": {
                "projects": {"can_create": True, "can_view_all": True, "can_delete_any": True},
                "tasks": {"can_create": True, "can_view_all": True, "can_delete_any": True},
                "jobs": {"can_view_all": True, "can_update_any": True},
                "system": {"can_manage_users": True, "can_view_tokens": True},
            },
        }

    if is_worker:
        return {
            "roles": groups or ["worker"],
            "is_admin": False,
            "is_staff": False,
            "rules": {
                "projects": {"can_create": False, "can_view_all": False, "can_delete_any": False},
                "tasks": {"can_create": False, "can_view_all": False, "can_delete_any": False},
                "jobs": {"can_view_all": False, "can_update_any": False, "can_update_assigned": True},
                "system": {"can_manage_users": False, "can_view_tokens": True},
            },
        }

    # Standard User
    return {
        "roles": groups or ["user"],
        "is_admin": False,
        "is_staff": False,
        "rules": {
            "projects": {"can_create": True, "can_view_all": False, "can_delete_any": False},
            "tasks": {"can_create": True, "can_view_all": False, "can_delete_any": False},
            "jobs": {"can_view_all": False, "can_update_any": False, "can_update_assigned": True},
            "system": {"can_manage_users": False, "can_view_tokens": True},
        },
    }
```

---

## 5. Ma Trận Kiểm Thử Tự Động (Test Matrix & Verification)

| ID | Test Case | Endpoint | Điều Kiện Thử Nghiệm | Kết Quả Kỳ Vọng |
| :--- | :--- | :--- | :--- | :--- |
| **TC-PWD-01** | Đổi mật khẩu thành công | `POST /api/auth/password/change` | Old pass đúng, New pass mạnh | `200 OK`, mật khẩu mới được lưu, session duy trì |
| **TC-PWD-02** | Đổi mật khẩu sai pass cũ | `POST /api/auth/password/change` | Old pass sai | `400 Bad Request` ("Mật khẩu hiện tại không chính xác") |
| **TC-PWD-03** | Trùng mật khẩu cũ | `POST /api/auth/password/change` | Old pass == New pass | `400 Bad Request` ("Không được trùng") |
| **TC-RST-01** | Yêu cầu reset pass | `POST /api/auth/password/reset` | Email tồn tại | `200 OK`, email được gửi trong `mail.outbox` |
| **TC-RST-02** | Email không tồn tại | `POST /api/auth/password/reset` | Email lạ | `200 OK` (chống lộ thông tin tài khoản) |
| **TC-RST-03** | Xác nhận reset pass | `POST /api/auth/password/reset/confirm` | UID và Token hợp lệ | `200 OK`, mật khẩu mới kích hoạt thành công |
| **TC-RST-04** | Token reset giả mạo | `POST /api/auth/password/reset/confirm` | Token sai | `400 Bad Request` ("Token không hợp lệ") |
| **TC-RULE-01** | Xem rules của Admin | `GET /api/auth/rules` | Đăng nhập là Admin/Staff | `200 OK`, `is_admin = True`, full capabilities |
| **TC-RULE-02** | Xem rules của Worker | `GET /api/auth/rules` | Đăng nhập là Worker | `200 OK`, `can_create = False`, `can_update_assigned = True` |
| **TC-RULE-03** | Xem rules unauthenticated | `GET /api/auth/rules` | Chưa đăng nhập | `401 Unauthorized` / `403 Forbidden` |

---

## 6. Tiêu Chuẩn Nghiệm Thu (Definition of Done)

- [ ] Hoàn thành trọn vẹn 3 API quản lý mật khẩu (`change`, `reset`, `reset/confirm`).
- [ ] Khôi phục mật khẩu bảo mật chống User Enumeration và token một lần (One-Time Token).
- [ ] API `GET /api/auth/rules` trả về tập quyền hạn chi tiết cho Frontend.
- [ ] 2 commits atomic (Commit 8, Commit 9) đúng quy chuẩn.
- [ ] 100% test cases pass thành công và code đạt chuẩn `ruff`.
