# LABEL SPACE — Frontend Auth API & Setup Guide

Tài liệu chốt kiến trúc **Frontend kết nối API Auth với Django Backend** theo phương án:  
**Session Cookie (`sessionid` + `csrftoken`) · TanStack Query · Axios · `AuthContext`**.

---

## 1. Kiến trúc tổng quan (3 Lớp A → B → C)

```text
LỚP A (UI & Form):        LoginPage / CreateAccountPage / ProfileSettingsPage / MainLayout (Logout)
                              │ Validate form (React) -> gọi TanStack Query (useMutation / useQuery)
                              ▼
LỚP B (State & Auth API): AuthContext (src/lib/auth-context.tsx) + src/api/auth.ts
                              │ Quản lý user, isAuthenticated, isLoading (Bootstrap F5)
                              ▼
LỚP C (HTTP Client):      Axios (src/lib/api-client.ts) + Vite Proxy (vite.config.ts)
                              │ withCredentials: true + tự gắn header X-CSRFToken
                              ▼
BACKEND (Django DRF):     SessionAuthentication -> Permissions -> PostgreSQL
```

### Vai trò từng công cụ
* **Session Cookie (`sessionid`, `HttpOnly`)**: Lưu danh tính phiên đăng nhập ở trình duyệt, tự động gửi theo mọi request.
* **CSRF Token (`csrftoken`)**: Chống giả mạo request (CSRF). Axios tự đọc cookie `csrftoken` và gắn vào header `X-CSRFToken` cho `POST` / `PATCH` / `DELETE`.
* **Axios (`api-client.ts`)**: Cổng HTTP duy nhất — gắn `baseURL`, tự gửi Cookie + `X-CSRFToken`, hỗ trợ upload progress và bắt lỗi `401` tập trung.
* **TanStack Query (`@tanstack/react-query`)**: Quản lý dữ liệu từ server (`useQuery` cho `GET`, `useMutation` cho `POST/PATCH/DELETE`), tự lo `isPending`, `isError`, cache và refetch.
* **`AuthContext` (`auth-context.tsx`)**: Lưu thông tin `user` hiện tại và trạng thái `isLoading` dùng chung toàn app.

*(Không dùng JWT nên **không cần** `token-storage.ts`, không dùng `Authorization: Bearer ...`, và không cần logic refresh token.)*

---

## 2. Cấu trúc `frontend/` — Cần thay đổi & Giữ nguyên những gì

```text
frontend/
├── package.json                    # [SỬA] Cài thêm axios
├── vite.config.ts                  # [SỬA] Thêm server.proxy: /api -> http://localhost:8000
├── README.md                       # [SỬA] Cập nhật tài liệu cấu trúc mới
├── ApiAuth.md                      # [THÊM MỚI] Tài liệu này
└── src/
    ├── main.tsx                    # [GIỮ NGUYÊN]
    ├── App.tsx                     # [GIỮ NGUYÊN]
    ├── App.css & index.css         # [GIỮ NGUYÊN]
    ├── api/                        # [THÊM MỚI] Thư mục gọi API theo từng module
    │   └── auth.ts                 # [THÊM MỚI] getCsrf, getMe, login, register, logout, updateProfile
    ├── lib/
    │   ├── api-client.ts           # [THÊM MỚI] Axios instance dùng chung
    │   └── auth-context.tsx        # [SỬA] Thêm bootstrap (/csrf + /me), isLoading, nối login/logout API
    ├── app/
    │   ├── providers.tsx           # [GIỮ NGUYÊN] QueryClientProvider + AuthProvider
    │   ├── guards.tsx              # [GIỮ NGUYÊN / BẬT KHI NỐI BE] ProtectedRoute & PublicOnlyRoute
    │   └── router.tsx              # [GIỮ NGUYÊN] Toàn bộ sơ đồ route
    ├── components/
    │   └── DevAuthBar.tsx          # [GIỮ NGUYÊN]
    ├── layouts/                    # [GIỮ NGUYÊN] PublicLayout, AuthLayout, MainLayout, EditorLayout
    └── pages/                      # [GIỮ NGUYÊN] 10 Pages + 2 Modals (nối useMutation khi code UI)
```

### Bảng tóm tắt 6 file cần chạm tới khi set up API Auth

| File | Trạng thái | Việc cần làm |
|---|---|---|
| `frontend/package.json` | **Sửa** | Cài thêm `axios` |
| `frontend/vite.config.ts` | **Sửa** | Cấu hình `server.proxy` cho `/api` → `http://localhost:8000` (tránh lỗi Cookie/CORS khi dev local) |
| `frontend/src/lib/api-client.ts` | **Thêm mới** | Tạo `axios.create({ baseURL: '/api/v1', withCredentials: true, xsrfCookieName: 'csrftoken', xsrfHeaderName: 'X-CSRFToken' })` + Response Interceptor xử lý `401` |
| `frontend/src/api/auth.ts` | **Thêm mới** | Viết các hàm gọi API Auth kèm TypeScript types (`getCsrfApi`, `getMeApi`, `loginApi`, `registerApi`, `logoutApi`, `updateProfileApi`) |
| `frontend/src/lib/auth-context.tsx` | **Sửa** | Thêm `isLoading`, chạy Bootstrap (`getCsrfApi` + `getMeApi`) trong `useEffect`, nối `login()` / `logout()` qua `api/auth.ts` và `queryClient.clear()` khi logout |
| `frontend/README.md` | **Sửa** | Cập nhật cây thư mục có thêm `src/api/auth.ts` và `src/lib/api-client.ts` |

**Giữ nguyên hoàn toàn:** `router.tsx`, `providers.tsx`, 4 `Layouts`, 10 `Pages`, 2 `Modals`, `App.tsx`, `main.tsx`.

---

## 3. Luồng chạy chi tiết qua từng file & hàm

### A. Khi vừa mở web / bấm F5 (`Bootstrap`)
```text
App.tsx -> providers.tsx -> auth-context.tsx (useEffect)
  1. gọi api/auth.ts: getCsrfApi() -> api-client.ts -> GET /api/v1/auth/csrf/
     => Trình duyệt lưu cookie "csrftoken"
  2. gọi api/auth.ts: getMeApi()   -> api-client.ts -> GET /api/v1/auth/me/ (kèm cookie sessionid)
     => 200 OK: setUser(data), isLoading = false -> giữ nguyên trang hiện tại
     => 401:    setUser(null), isLoading = false -> guards.tsx đẩy về /login
```

### B. Khi người dùng bấm `Sign In` ở `LoginPage.tsx`
```text
LoginPage.tsx (handleSubmit)
  │ 1. Validate form bằng React (nếu lỗi -> setErrors & dừng, không gọi mạng)
  │ 2. Hợp lệ -> gọi TanStack Query: loginMutation.mutate({ email, password })
  ▼
auth-context.tsx (login)
  ▼
api/auth.ts (loginApi)
  ▼
api-client.ts (Axios Request Interceptor: withCredentials + X-CSRFToken)
  ▼
vite.config.ts (proxy /api -> http://localhost:8000) -> Django POST /api/v1/auth/login/
  │
  ├── 200 OK + Set-Cookie: sessionid (HttpOnly)
  │     -> auth-context.tsx: setUser(user)
  │     -> LoginPage.tsx (onSuccess): navigate('/projects', { replace: true })
  └── 400 / 401
        -> LoginPage.tsx: đọc loginMutation.error -> hiện thông báo lỗi tiếng Việt
```

### C. Phân biệt Client Validation và TanStack Query trong `LoginPage.tsx`
```tsx
const loginMutation = useMutation({
  mutationFn: login, // Gọi từ useAuth() -> api/auth.ts -> api-client.ts
  onSuccess: () => navigate('/projects', { replace: true }),
});

const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();

  // 1. React Client-side Validation (chưa gọi API)
  const nextErrors = validateLogin(email, password);
  if (Object.keys(nextErrors).length > 0) {
    setErrors(nextErrors);
    return;
  }

  // 2. TanStack Query gửi API sang Backend
  loginMutation.mutate({ email, password });
};
```

### D. Khi bấm `Logout` (trên `MainLayout`)
```text
Nút Logout -> useMutation -> api/auth.ts: logoutApi()
  -> api-client.ts: POST /api/v1/auth/logout/ (kèm sessionid + X-CSRFToken)
  -> Django xóa session trong DB
  -> auth-context.tsx: setUser(null) + queryClient.clear()
  -> navigate('/login', { replace: true })
```

---

## 4. Hợp đồng Endpoint Auth cần đồng bộ với Backend (Django DRF)

| Method | Endpoint | Mục đích |
|---|---|---|
| `GET` | `/api/v1/auth/csrf/` | Cấp cookie `csrftoken` (`@ensure_csrf_cookie`) |
| `POST` | `/api/v1/auth/login/` | Đăng nhập, tạo session và trả `Set-Cookie: sessionid` |
| `POST` | `/api/v1/auth/register/` | Đăng ký tài khoản mới |
| `POST` | `/api/v1/auth/logout/` | Xóa session trên server |
| `GET` | `/api/v1/auth/me/` | Lấy thông tin user đang đăng nhập (Bootstrap F5) |
| `PATCH` | `/api/v1/auth/me/` | Cập nhật hồ sơ (`first_name`, `last_name`) |

**Cấu hình cần khớp ở Django `settings.py`:**
* `DEFAULT_AUTHENTICATION_CLASSES`: dùng `SessionAuthentication`.
* `CORS_ALLOW_CREDENTIALS = True`, `CORS_ALLOWED_ORIGINS = ["http://localhost:5173"]`, `CSRF_TRUSTED_ORIGINS = ["http://localhost:5173"]`.
* `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Lax"`.
