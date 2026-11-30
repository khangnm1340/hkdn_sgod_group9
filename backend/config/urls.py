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
    path("api/auth/access_tokens/", include("access_tokens.urls")),
    path("api/auth/access_tokens", include("access_tokens.urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/auth", include("accounts.urls")),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/users/self", UserSelfView.as_view(), name="user_self"),
    path("api/users/self/", UserSelfView.as_view(), name="user_self_slash"),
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
