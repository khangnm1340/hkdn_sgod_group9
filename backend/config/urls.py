from accounts.demo_views import (
    demo_auth_lab_view,
    demo_login_view,
    demo_permission_check_view,
    demo_tokens_view,
)
from accounts.views import UserSelfView
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("demo/auth/", demo_auth_lab_view, name="demo_auth_lab"),
    path("demo/login/", demo_login_view, name="demo_login"),
    path("demo/tokens/", demo_tokens_view, name="demo_tokens"),
    path("demo/permission-check/", demo_permission_check_view, name="demo_permission_check"),
    # Canonical authentication API. Child routes intentionally do not use a
    # trailing slash so every operation has exactly one OpenAPI path.
    path("api/auth/access_tokens/", include("access_tokens.urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/users/self", UserSelfView.as_view(), name="user_self"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/v1/schema/swagger-ui/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        "api/v1/schema/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
]
