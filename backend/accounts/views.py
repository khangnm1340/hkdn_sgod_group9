from __future__ import annotations

from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, mixins, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    UserSerializer,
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


@extend_schema(
    tags=["Authentication"],
    summary="Đăng ký tài khoản mới",
    description="Tạo tài khoản người dùng mới với email, mật khẩu và họ tên.",
    request=RegisterSerializer,
    responses={
        201: OpenApiResponse(
            response=UserSerializer,
            description="Đăng ký tài khoản thành công",
        ),
        400: OpenApiResponse(description="Dữ liệu không hợp lệ hoặc email đã tồn tại"),
    },
)
class RegisterView(generics.CreateAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        response_data = UserSerializer(user).data
        response_data["message"] = "Đăng ký tài khoản thành công"
        return Response(response_data, status=status.HTTP_201_CREATED)





@extend_schema(
    tags=["Authentication"],
    summary="Lấy hoặc cập nhật thông tin hồ sơ cá nhân",
    description="GET: Lấy thông tin tài khoản hiện tại. PATCH: Cập nhật họ và tên.",
    responses={
        200: UserSerializer,
        401: OpenApiResponse(description="Chưa xác thực Bearer Token"),
    },
)
class UserMeView(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, generics.GenericAPIView):
    http_method_names = ["get", "patch", "head", "options"]
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return UserUpdateSerializer
        return UserSerializer

    def get_object(self):
        return self.request.user

    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)

    def patch(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = UserUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Authentication"],
    summary="Đổi mật khẩu tài khoản",
    description="Xác nhận mật khẩu cũ và cập nhật mật khẩu mới.",
    request=ChangePasswordSerializer,
    responses={
        200: OpenApiResponse(description="Đổi mật khẩu thành công"),
        400: OpenApiResponse(description="Mật khẩu cũ không chính xác hoặc mật khẩu mới không hợp lệ"),
        401: OpenApiResponse(description="Chưa xác thực Bearer Token"),
    },
)
class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = ChangePasswordSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"detail": "Đổi mật khẩu thành công."}, status=status.HTTP_200_OK
        )
