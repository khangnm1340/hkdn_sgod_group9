from __future__ import annotations

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, permissions

from .serializers import UserSelfSerializer, UserUpdateSerializer


@extend_schema(
    tags=["Authentication"],
    summary="Lấy hoặc cập nhật thông tin hồ sơ cá nhân",
    description="GET: Lấy thông tin tài khoản hiện tại. PATCH: Cập nhật họ và tên.",
    responses={
        200: UserSelfSerializer,
        401: OpenApiResponse(description="Chưa xác thực"),
    },
)
@method_decorator(ensure_csrf_cookie, name="dispatch")
class UserSelfView(generics.RetrieveUpdateAPIView):
    """
    Xem và cập nhật thông tin hồ sơ của chính người dùng hiện tại (Bootstrap Check).
    """

    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return UserUpdateSerializer
        return UserSelfSerializer

    def get_object(self):
        return self.request.user
