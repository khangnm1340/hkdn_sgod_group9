from __future__ import annotations

import logging

from django.conf import settings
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

logger = logging.getLogger(__name__)
from rest_framework.views import APIView

from .serializers import (
    EmailResendSerializer,
    EmailVerifySerializer,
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
def _send_verification_email(user) -> None:
    """Gửi email chứa liên kết xác thực cho người dùng mới đăng ký hoặc yêu cầu gửi lại.

    Args:
        user: Đối tượng ``User`` cần xác thực email.

    Returns:
        None
    """
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")
    verify_url = f"{frontend_url}/auth/email/verify?uid={uid}&token={token}"
    send_mail(
        subject="Xác thực địa chỉ email",
        message=f"Vui lòng nhấp vào liên kết sau để xác thực email của bạn:\n{verify_url}",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
        recipient_list=[user.email],
        fail_silently=True,
    )


class RegisterView(generics.CreateAPIView):
    """Đăng ký tài khoản mới và gửi email xác thực."""

    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        """Tạo tài khoản mới và gửi liên kết xác thực email.

        Args:
            request: DRF ``Request`` chứa ``email``, ``password``, và thông tin tùy chọn.
            *args: Positional arguments.
            **kwargs: Keyword arguments.

        Returns:
            Response: HTTP 201 với dữ liệu user vừa tạo và thông báo thành công.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        if getattr(settings, "ACCOUNT_EMAIL_VERIFICATION", "none") != "none":
            _send_verification_email(user)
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
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return UserUpdateSerializer
        return UserSelfSerializer

    def get_object(self):
        return self.request.user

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
                frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")
                reset_url = f"{frontend_url}/auth/password/reset/confirm?uid={uid}&token={token}"
                try:
                    send_mail(
                        subject="[SGOD Platform] Khôi phục mật khẩu",
                        message=(
                            "Xin chào,\n\n"
                            "Bạn vừa yêu cầu đặt lại mật khẩu. Vui lòng truy cập đường dẫn sau để tạo mật khẩu mới:\n"
                            f"{reset_url}\n\n"
                            "Nếu bạn không yêu cầu, vui lòng bỏ qua email này."
                        ),
                        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                        recipient_list=[user.email],
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception("Failed to send password reset email to user_id=%s", user.pk)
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


class MockOPACheckView(APIView):
    """
    Endpoint demo để kiểm thử nhanh OPA phân quyền với mock resource/action.
    Trả về 200 OK nếu ALLOW, hoặc 403 Forbidden nếu DENY.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        from authentication.policies.opa_evaluator import OPAEvaluator

        action = request.data.get("action", "view")
        resource = request.data.get("resource", {})
        opa_input = OPAEvaluator.prepare_input(
            user=request.user,
            action=action,
            resource=resource,
        )
        allowed = OPAEvaluator.evaluate(
            user=request.user,
            action=action,
            resource=resource,
        )
        if allowed:
            return Response(
                {
                    "allowed": True,
                    "detail": "ALLOW: Được phép truy cập.",
                    "input": opa_input,
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "allowed": False,
                "detail": "DENY: Không có quyền truy cập (403 Forbidden).",
                "input": opa_input,
            },
            status=status.HTTP_403_FORBIDDEN,
        )


class AssignRoleView(APIView):
    """
    Gán danh sách role (Django Groups) cho user theo email.
    Chỉ Admin (is_staff / is_superuser) mới có quyền gọi.
    """
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, *args, **kwargs):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group

        email = request.data.get("email", "").strip()
        roles = request.data.get("roles", [])

        if not email or not isinstance(roles, list):
            return Response(
                {"detail": "Cần truyền 'email' (string) và 'roles' (list)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        User = get_user_model()
        user = User.objects.filter(email=email).first()
        if not user:
            return Response(
                {"detail": f"Không tìm thấy user với email: {email}"},
                status=status.HTTP_404_NOT_FOUND,
            )

        group_objs = []
        clean_roles = []
        for role_name in roles:
            name = str(role_name).strip()
            if name:
                group, _ = Group.objects.get_or_create(name=name)
                group_objs.append(group)
                clean_roles.append(name)

        user.groups.set(group_objs)

        if "is_staff" in request.data:
            user.is_staff = bool(request.data["is_staff"])
        if "is_active" in request.data:
            user.is_active = bool(request.data["is_active"])
        user.save()

        return Response(
            {
                "email": user.email,
                "roles": clean_roles,
                "is_staff": user.is_staff,
                "is_active": user.is_active,
                "detail": "Cập nhật quyền và trạng thái tài khoản thành công.",
            },
            status=status.HTTP_200_OK,
        )


class AdminUserListView(APIView):
    """
    Liệt kê danh sách tài khoản trong hệ thống (chỉ Admin).
    """
    permission_classes = [permissions.IsAdminUser]

    def get(self, request, *args, **kwargs):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        users = User.objects.prefetch_related("groups").order_by("id")
        data = [
            {
                "id": str(u.id),
                "email": u.email,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "is_staff": u.is_staff,
                "is_superuser": u.is_superuser,
                "is_active": u.is_active,
                "roles": list(u.groups.values_list("name", flat=True)),
            }
            for u in users
        ]
        return Response(data, status=status.HTTP_200_OK)


class AdminUserDeleteView(APIView):
    """
    Xóa tài khoản theo ID (chỉ Admin).
    """
    permission_classes = [permissions.IsAdminUser]

    def delete(self, request, user_id, *args, **kwargs):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        user = User.objects.filter(id=user_id).first()
        if not user:
            return Response(
                {"detail": f"Không tìm thấy user với id: {user_id}"},
                status=status.HTTP_404_NOT_FOUND,
            )
        if str(user.id) == str(request.user.id):
            return Response(
                {"detail": "Không thể tự xóa tài khoản đang đăng nhập."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        email = user.email
        user.delete()
        return Response(
            {"detail": f"Đã xóa tài khoản {email}."},
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=["Authentication"],
    summary="Xác thực email",
    description="Xác thực địa chỉ email của người dùng bằng uid và token.",
    request=EmailVerifySerializer,
    responses={
        200: OpenApiResponse(description="Xác thực email thành công"),
        400: OpenApiResponse(description="Liên kết không hợp lệ hoặc đã hết hạn"),
    },
)
class EmailVerifyView(APIView):
    """Xác thực địa chỉ email thông qua uid và token."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        """Xác thực email và đánh dấu tài khoản đã xác thực.

        Args:
            request: DRF ``Request`` chứa ``uid`` và ``token``.

        Returns:
            Response: HTTP 200 nếu xác thực thành công, hoặc HTTP 400 nếu token/uid không hợp lệ.
        """
        serializer = EmailVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"detail": "Xác thực email thành công."},
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=["Authentication"],
    summary="Gửi lại email xác thực",
    description="Gửi lại liên kết xác thực email nếu tài khoản chưa được xác thực.",
    request=EmailResendSerializer,
    responses={
        200: OpenApiResponse(description="Đã gửi lại email xác thực nếu tài khoản tồn tại"),
    },
)
class EmailResendView(APIView):
    """Gửi lại liên kết xác thực email (chống user enumeration)."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        """Gửi lại email xác thực nếu email tồn tại và chưa xác thực.

        Args:
            request: DRF ``Request`` chứa ``email``.

        Returns:
            Response: HTTP 200 (luôn trả về 200 để tránh user enumeration).
        """
        serializer = EmailResendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].lower().strip()
        from allauth.account.models import EmailAddress
        from django.contrib.auth import get_user_model

        User = get_user_model()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user and not EmailAddress.objects.filter(user=user, email__iexact=user.email, verified=True).exists():
            _send_verification_email(user)
        return Response(
            {"detail": "Nếu email tồn tại và chưa xác thực, hệ thống đã gửi lại liên kết xác thực."},
            status=status.HTTP_200_OK,
        )
