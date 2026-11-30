from __future__ import annotations

from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    UserSelfSerializer,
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
        200: UserSelfSerializer,
        401: OpenApiResponse(description="Chưa xác thực"),
    },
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


class UserMeView(UserSelfView):
    pass


@extend_schema(
    tags=["Authentication"],
    summary="Đổi mật khẩu tài khoản",
    description="Xác nhận mật khẩu cũ và cập nhật mật khẩu mới.",
    request=PasswordChangeSerializer,
    responses={
        200: OpenApiResponse(description="Đổi mật khẩu thành công"),
        400: OpenApiResponse(description="Mật khẩu cũ không chính xác hoặc mật khẩu mới không hợp lệ"),
        401: OpenApiResponse(description="Chưa xác thực"),
    },
)
class PasswordChangeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = PasswordChangeSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        update_session_auth_hash(request, user)
        return Response(
            {"detail": "Đổi mật khẩu thành công."}, status=status.HTTP_200_OK
        )


class ChangePasswordView(PasswordChangeView):
    pass


@extend_schema(
    tags=["Authentication"],
    summary="Yêu cầu khôi phục mật khẩu",
    description="Gửi email chứa liên kết khôi phục mật khẩu. Chống User Enumeration (luôn trả về 200).",
    request=PasswordResetRequestSerializer,
    responses={
        200: OpenApiResponse(description="Email hướng dẫn đã được gửi nếu tài khoản tồn tại"),
    },
)
class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        from django.contrib.auth import get_user_model
        user_model = get_user_model()

        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].lower().strip()

        try:
            user = user_model.objects.get(email__iexact=email)
            if user.is_active:
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                reset_url = f"/auth/password/reset/confirm?uid={uid}&token={token}"
                send_mail(
                    subject="[SGOD Platform] Khôi phục mật khẩu",
                    message=f"Xin chào,\n\nBạn vừa yêu cầu đặt lại mật khẩu. Vui lòng truy cập đường dẫn sau để tạo mật khẩu mới:\n{reset_url}\n\nNếu bạn không yêu cầu, vui lòng bỏ qua email này.",
                    from_email=None,
                    recipient_list=[user.email],
                    fail_silently=True,
                )
        except user_model.DoesNotExist:
            pass  # User enumeration defense

        return Response(
            {"detail": "Nếu email tồn tại trong hệ thống, hướng dẫn đặt lại mật khẩu đã được gửi."},
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=["Authentication"],
    summary="Xác nhận đặt lại mật khẩu",
    description="Xác thực uid và token khôi phục và thiết lập mật khẩu mới.",
    request=PasswordResetConfirmSerializer,
    responses={
        200: OpenApiResponse(description="Đặt lại mật khẩu thành công"),
        400: OpenApiResponse(description="Token hoặc UID không hợp lệ"),
    },
)
class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"detail": "Đặt lại mật khẩu thành công."},
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=["Authentication"],
    summary="Lấy danh mục quy tắc phân quyền người dùng",
    description="Trả về các quyền hạn (capabilities/rules) phục vụ Frontend UI rendering.",
    responses={
        200: OpenApiResponse(description="Quy tắc phân quyền chi tiết cho user hiện tại"),
    },
)
class AuthRulesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        from authentication.policies.rules_service import get_user_rules
        rules = get_user_rules(request.user)
        return Response(rules, status=status.HTTP_200_OK)
