# Kế Hoạch Triển Khai Chi Tiết Giai Đoạn 5: Giao Diện Demo Thô, Kiểm Thử Tự Động & Tích Hợp Frontend React (2 Commits + FE)

> **Tài liệu tham chiếu:** [docs/plan.md](file:///c:/hkdn_sgod_group9/docs/plan.md) | [docs/implement-1.md](file:///c:/hkdn_sgod_group9/docs/implement-1.md) | [docs/implement-2.md](file:///c:/hkdn_sgod_group9/docs/implement-2.md) | [docs/implement-3.md](file:///c:/hkdn_sgod_group9/docs/implement-3.md) | [docs/implement-4.md](file:///c:/hkdn_sgod_group9/docs/implement-4.md)  
> **Phiên bản:** 1.0  
> **Trạng thái:** Sẵn sàng triển khai (Ready for Implementation)  
> **Mục tiêu:** Xây dựng giao diện Web HTML demo thô để kiểm thử tương tác trực quan trên trình duyệt Django; hoàn thiện bộ Pytest suite tự động kiểm thử toàn diện 14 API; bàn giao OpenAPI JSON Schema và tích hợp thực tế vào Frontend React SPA.

---

## 1. Tổng Quan & Phạm Vi Giai Đoạn 5

### 1.1. Mục Tiêu Cốt Lõi
Giai đoạn 5 là bước về đích hoàn tất toàn bộ chu trình rebuild phân hệ Authentication & Authorization:
1. **Giao Diện Demo Thô Trên Django (Commit 10)**:
   - Xây dựng 3 trang HTML form đơn giản tại `backend/templates/demo/`:
     - `/demo/login/`: Form đăng nhập, kiểm tra cookie `sessionid` và `csrftoken` trực tiếp trên DevTools trình duyệt.
     - `/demo/tokens/`: Giao diện tạo và xem Personal Access Tokens (PAT).
     - `/demo/permission-check/`: Giao diện thử nghiệm phân quyền OPA trực tiếp (nhập vai trò, chọn action, xem kết quả allow/deny).
2. **Bộ Kiểm Thử Tự Động Pytest Toàn Diện (Commit 11)**:
   - Tổng hợp và phủ 100% test cases tự động cho toàn bộ 14 API endpoints: Session Auth, CSRF Enforcement, PAT Bearer Auth, OPA Rego Evaluation, Password Flows và Rules API.
3. **Bàn Giao & Tích Hợp Frontend React SPA**:
   - Cấu hình Axios Client (`src/api/axios.ts`): Kích hoạt `withCredentials: true`, cấu hình đọc cookie `csrftoken` và đính kèm header `X-CSRFTOKEN`.
   - Cập nhật `src/lib/auth-context.tsx`: Xóa Mock Auth, viết hàm `checkAuth()` tự động gọi `GET /api/users/self` ở phase Bootstrap, nối API `login()` và `logout()`.
   - Cập nhật Route Guards (`src/app/guards.tsx`) và Form Pages (`LoginPage.tsx`, `RegisterPage.tsx`).

### 1.2. Vị Trí Trong Lộ Trình Triển Khai (Atomic Commits Mapping)
* **Commit 10**: `feat(demo): bổ sung các trang HTML form thô để test thủ công trên Django`
* **Commit 11**: `test(auth): viết bộ unit test tự động bằng pytest cho session, PAT và OPA rules`
* **Tích Hợp Frontend**: Cập nhật mã nguồn `frontend/src/` kết nối trực tiếp với backend qua Session Cookie.

```mermaid
flowchart TD
    subgraph Phase5["GIAI ĐOẠN 5: DEMO, KIỂM THỬ TOÀN DIỆN & TÍCH HỢP FE"]
        direction TB
        C10["Commit 10: Django HTML Demo Forms<br/>- /demo/login/<br/>- /demo/tokens/<br/>- /demo/permission-check/"]
        C11["Commit 11: Comprehensive Pytest Suite<br/>- Phủ 100% 14 API Endpoints<br/>- Phủ CSRF, Session, PAT, OPA"]
        FE["Tích Hợp Frontend React SPA<br/>- Axios withCredentials & CSRF<br/>- AuthContext Bootstrap /api/users/self<br/>- Login & Register Pages"]
        C10 --> C11 --> FE
    end
```

---

## 2. Kế Hoạch Triển Khai Chi Tiết Từng Bước

### PHẦN 1: THỰC HIỆN COMMIT 10 (DJANGO DEMO FORMS)
**Commit Message:** `feat(demo): bổ sung các trang HTML form thô để test thủ công trên Django`

#### Bước 10.1: Cấu Hình Thư Mục Templates
* Trong `backend/config/settings.py`, cập nhật cấu hình `TEMPLATES['DIRS']`:
  ```python
  TEMPLATES = [
      {
          "BACKEND": "django.template.backends.django.DjangoTemplates",
          "DIRS": [BASE_DIR / "templates"],
          "APP_DIRS": True,
          # ...
      }
  ]
  ```

#### Bước 10.2: Xây Dựng Các Giao Diện Demo HTML
Tạo thư mục `backend/templates/demo/`:
1. `demo/login.html`:
   - Giao diện form đơn giản với `email` và `password`.
   - Sử dụng thẻ `{% csrf_token %}` và JavaScript Fetch API gọi `POST /api/auth/login`.
   - Hiển thị thông báo trạng thái đăng nhập và các cookie nhận được.
2. `demo/tokens.html`:
   - Giao diện danh sách PAT hiện có và form tạo token mới (`name`, `expiry_date`, `read_only`).
   - Hiển thị raw token được cấp trong hộp thoại cảnh báo (Modal/Alert).
3. `demo/permission_check.html`:
   - Giao diện chọn Action (`view`, `update`, `delete`) và Resource (`job`, `task`, `project`), bấm nút "Check OPA Decision" để kiểm tra kết quả trả về từ `OPAEvaluator`.

#### Bước 10.3: Xây Dựng Demo Views & Routing
* Tạo `backend/accounts/demo_views.py`:
  - `demo_login_view(request)` -> render `demo/login.html`.
  - `demo_tokens_view(request)` -> render `demo/tokens.html`.
  - `demo_permission_check_view(request)` -> render `demo/permission_check.html`.
* Định tuyến tại `backend/config/urls.py`:
  ```python
  path("demo/login/", demo_login_view, name="demo_login"),
  path("demo/tokens/", demo_tokens_view, name="demo_tokens"),
  path("demo/permission-check/", demo_permission_check_view, name="demo_permission_check"),
  ```

#### Bước 10.4: Commit 10
* Chạy Ruff linter và Commit:
  ```bash
  git commit -m "feat(demo): bổ sung các trang HTML form thô để test thủ công trên Django"
  ```

---

### PHẦN 2: THỰC HIỆN COMMIT 11 (PYTEST SUITE TOÀN DIỆN)
**Commit Message:** `test(auth): viết bộ unit test tự động bằng pytest cho session, PAT và OPA rules`

#### Bước 11.1: Xây Dựng Test Suite Hợp Nhất
* Tổ chức thư mục test:
  - `backend/accounts/tests/test_auth_session.py`: Kiểm thử `login`, `logout`, `register`, `users/self`.
  - `backend/accounts/tests/test_password_flows.py`: Kiểm thử `password/change`, `password/reset`, `password/reset/confirm`.
  - `backend/access_tokens/tests/test_pat_api.py`: Kiểm thử trọn bộ 6 API PAT (`list`, `create`, `self`, `detail`, `update`, `delete`).
  - `backend/authentication/tests/test_opa_policies.py`: Kiểm thử toàn bộ ma trận phân quyền OPA Rego và API `/api/auth/rules`.
  - `backend/accounts/tests/test_csrf_enforcement.py`: Kiểm thử cơ chế CSRF Protection khi gửi request thay đổi dữ liệu từ bên ngoài mà thiếu `X-CSRFTOKEN`.

#### Bước 11.2: Chạy Toàn Bộ Test Suite
* Chạy pytest:
  ```bash
  uv run pytest
  ```
* Đảm bảo tỉ lệ pass 100%.

#### Bước 11.3: Commit 11
* Thực hiện commit:
  ```bash
  git commit -m "test(auth): viết bộ unit test tự động bằng pytest cho session, PAT và OPA rules"
  ```

---

### PHẦN 3: TÍCH HỢP FRONTEND REACT SPA

#### Bước 12.1: Cấu Hình Axios Client (`frontend/src/api/axios.ts`)
Tạo instance Axios chuẩn kết nối backend Session Auth:
```typescript
import axios from 'axios';

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
  withCredentials: true, // Bắt buộc để gửi/nhận cookie sessionid và csrftoken
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFTOKEN',
  headers: {
    'Content-Type': 'application/json',
  },
});
```

#### Bước 12.2: Cập Nhật `frontend/src/lib/auth-context.tsx`
Loại bỏ hoàn toàn code Mock Auth giả lập trong bộ nhớ, chuyển sang cơ chế Bootstrap gọi `GET /api/users/self`:
```typescript
import React, { createContext, useContext, useEffect, useState } from 'react';
import { apiClient } from '../api/axios';

export interface User {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  groups: string[];
  is_staff: boolean;
  is_superuser: boolean;
  email_verified: boolean;
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  login: (credentials: any) => Promise<void>;
  logout: () => Promise<void>;
  checkAuth: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const checkAuth = async () => {
    try {
      const response = await apiClient.get<User>('/api/users/self');
      setUser(response.data);
    } catch {
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    checkAuth();
  }, []);

  const login = async (credentials: any) => {
    await apiClient.post('/api/auth/login', credentials);
    await checkAuth();
  };

  const logout = async () => {
    try {
      await apiClient.post('/api/auth/logout');
    } finally {
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, isLoading, login, logout, checkAuth }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
};
```

#### Bước 12.3: Cập Nhật Route Guards (`frontend/src/app/guards.tsx`)
Bảo vệ các route riêng tư (`ProtectedRoute`) và công khai (`PublicOnlyRoute`):
- Trong lúc `isLoading === true`: Hiển thị Spinner tải trang để không bị redirect nhầm khi đang kiểm tra session.
- Nếu `!user` trong `ProtectedRoute`: Chuyển hướng về `/login`.
- Nếu `user` trong `PublicOnlyRoute`: Chuyển hướng về `/datasets`.

#### Bước 12.4: Nối API Vào `LoginPage.tsx` & `RegisterPage.tsx`
- `LoginPage.tsx`: Submit form gửi payload `{ email, password }` tới hàm `login()` của `AuthContext`. Xử lý hiển thị lỗi khi API trả về 400/401.
- `RegisterPage.tsx`: Submit form gửi payload `{ email, password, first_name, last_name, confirmations: ['terms'] }` tới `apiClient.post('/api/auth/register', ...)`. Sau khi thành công, chuyển hướng người dùng sang trang `/login`.

---

## 3. Đặc Tả Chi Tiết Mã Nguồn Cần Triển Khai

### 3.1. `backend/templates/demo/login.html`

```html
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <title>SGOD Auth Demo - Đăng Nhập</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 40px; background: #f4f6f8; }
    .card { background: white; max-width: 450px; margin: 0 auto; padding: 30px; border-radius: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.08); }
    h2 { margin-top: 0; color: #1e293b; }
    .form-group { margin-bottom: 18px; }
    label { display: block; margin-bottom: 6px; font-weight: 500; font-size: 14px; }
    input { width: 100%; padding: 10px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; }
    button { width: 100%; padding: 12px; background: #2563eb; color: white; border: none; border-radius: 6px; font-weight: 600; cursor: pointer; }
    button:hover { background: #1d4ed8; }
    .result { margin-top: 20px; padding: 12px; border-radius: 6px; font-size: 13px; word-break: break-all; }
    .success { background: #dcfce7; color: #15803d; }
    .error { background: #fee2e2; color: #b91c1c; }
  </style>
</head>
<body>
  <div class="card">
    <h2>Đăng Nhập (Session Cookie Demo)</h2>
    <div class="form-group">
      <label>Email:</label>
      <input type="email" id="email" placeholder="user@example.com" value="testuser@example.com">
    </div>
    <div class="form-group">
      <label>Mật khẩu:</label>
      <input type="password" id="password" value="ValidPassword123!">
    </div>
    <button onclick="handleLogin()">Đăng Nhập</button>
    <div id="resultBox" style="display:none;" class="result"></div>
  </div>

  <script>
    async function handleLogin() {
      const email = document.getElementById('email').value;
      const password = document.getElementById('password').value;
      const resultBox = document.getElementById('resultBox');

      try {
        const response = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password }),
          credentials: 'include'
        });
        const data = await response.json();
        resultBox.style.display = 'block';
        if (response.ok) {
          resultBox.className = 'result success';
          resultBox.innerHTML = `<strong>Thành công:</strong> ${data.message}<br/>User: ${data.email}<br/><strong>Cookies:</strong> ${document.cookie || '(HttpOnly sessionid đã được trình duyệt lưu)'}`;
        } else {
          resultBox.className = 'result error';
          resultBox.innerText = data.detail || JSON.stringify(data);
        }
      } catch (err) {
        resultBox.style.display = 'block';
        resultBox.className = 'result error';
        resultBox.innerText = 'Lỗi kết nối: ' + err.message;
      }
    }
  </script>
</body>
</html>
```

---

## 4. Ma Trận Nghiệm Thu Toàn Diện (Final Acceptance Criteria)

| Nhóm Tính Năng | API Endpoint / Hạng Mục | Tiêu Chí Nghiệm Thu |
| :--- | :--- | :--- |
| **Session Auth** | `POST /api/auth/login` | Cấp phát cookie `sessionid` (`HttpOnly`) và `csrftoken` (`Readable`) |
| **Session Auth** | `POST /api/auth/logout` | Hủy session trên server và xóa cookie |
| **Session Auth** | `POST /api/auth/register` | Đăng ký thành công kèm validate confirmations |
| **Session Auth** | `GET /api/users/self` | Trả về thông tin user và mảng roles phục vụ Bootstrap FE |
| **PAT Tokens** | `GET /api/auth/access_tokens` | Xem danh sách token của user hiện tại |
| **PAT Tokens** | `POST /api/auth/access_tokens` | Cấp token, trả về raw token 1 lần duy nhất, lưu SHA-256 hash |
| **PAT Tokens** | `GET /api/auth/access_tokens/self` | Xem thông tin chính token đang gọi API qua Bearer header |
| **PAT Tokens** | `DELETE /api/auth/access_tokens/{id}` | Thu hồi token, token không thể dùng tiếp |
| **Password** | `POST /api/auth/password/change` | Đổi mật khẩu và duy trì session đăng nhập |
| **Password** | `POST /api/auth/password/reset` | Chống User Enumeration, gửi email chứa token reset |
| **Password** | `POST /api/auth/password/reset/confirm` | Reset mật khẩu mới thành công với UID và token |
| **OPA Rules** | `GET /api/auth/rules` | Trả về capabilities cho Frontend UI hiển thị |
| **Frontend** | Axios Client | `withCredentials: true`, đính kèm `X-CSRFTOKEN` header |
| **Frontend** | AuthContext & Guards | Bootstrap tự động, bảo vệ ProtectedRoute không bị chớp nháy |

---

## 5. Tổng Kết Chuỗi 11 Atomic Commits

Khi hoàn thành cả 5 giai đoạn, lịch sử Git sẽ thể hiện trọn vẹn 11 Atomic Commits:
1. `feat(auth): gỡ bỏ JWT, cấu hình Django Session Authentication & bảo mật CSRF` *(Đã hoàn thành)*
2. `feat(opa): tích hợp engine OPA Rego và bộ quy tắc authz` *(Đã hoàn thành)*
3. `feat(api): triển khai API POST /api/auth/login & POST /api/auth/logout`
4. `feat(api): triển khai API POST /api/auth/register`
5. `feat(api): triển khai API GET /api/users/self`
6. `feat(pat): tạo model PersonalAccessToken và API xem danh sách / tạo mới token`
7. `feat(pat): triển khai các API xem chi tiết, token hiện tại, cập nhật và thu hồi PAT`
8. `feat(api): triển khai các API đổi mật khẩu và khôi phục mật khẩu`
9. `feat(api): triển khai API GET /api/auth/rules`
10. `feat(demo): bổ sung các trang HTML form thô để test thủ công trên Django`
11. `test(auth): viết bộ unit test tự động bằng pytest cho session, PAT và OPA rules`
