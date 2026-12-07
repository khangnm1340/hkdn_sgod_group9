"""Account endpoints (JWT).

POST  /auth/token/                       login -> {access, refresh}          (simplejwt)
POST  /auth/token/refresh/               new access token                     (simplejwt)
POST  /auth/register/                    create account -> {user, access, refresh}
GET   /auth/me/                          current user
PATCH /auth/me/                          first_name, last_name, password (optional)
POST  /auth/password-reset/              {email} -> sends a reset link (always 200)
POST  /auth/password-reset/confirm/      {uid, token, password}
"""

import logging

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User

log = logging.getLogger(__name__)


def _error(status: int, code: str, message: str, **extra) -> Response:
    return Response({"error": {"code": code, "message": message, **extra}}, status=status)


def _password_error(password: str, user: User | None = None) -> str | None:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        return " ".join(exc.messages)
    return None


def _tokens(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class AuthThrottle(AnonRateThrottle):
    """Limits anonymous register / password-reset calls per IP."""

    scope = "auth"
    rate = "20/hour"


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "first_name", "last_name")
        read_only_fields = ("id", "email")


class RegisterView(APIView):
    """Create Account page: email + password + first/last name, then signed in."""

    permission_classes = (AllowAny,)
    authentication_classes: tuple = ()
    throttle_classes = (AuthThrottle,)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request):
        email = User.objects.normalize_email(str(request.data.get("email") or "").strip())
        password = str(request.data.get("password") or "")
        first = str(request.data.get("first_name") or "").strip()[:150]
        last = str(request.data.get("last_name") or "").strip()[:150]
        if not first:
            return _error(400, "validation_error", "First name is required.", field="first_name")
        if not email or "@" not in email or len(email) > 254:
            return _error(400, "validation_error", "Please enter a valid email address.", field="email")
        if User.objects.filter(email__iexact=email).exists():
            return _error(400, "email_taken", "An account with this email already exists.", field="email")
        problem = _password_error(password, User(email=email, first_name=first, last_name=last))
        if problem:
            return _error(400, "validation_error", problem, field="password")
        user = User.objects.create_user(email, password, first_name=first, last_name=last)
        return Response({"user": UserSerializer(user).data, **_tokens(user)}, status=201)


class MeView(APIView):
    """GET/PATCH /auth/me/ (spec section 5.1). PATCH may also carry a new ``password``."""

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: UserSerializer, 400: OpenApiTypes.OBJECT})
    def patch(self, request):
        data = {k: v for k, v in request.data.items() if k in ("first_name", "last_name")}
        if "first_name" in data and not str(data["first_name"]).strip():
            return _error(400, "validation_error", "First name is required.", field="first_name")
        password = request.data.get("password")
        if password:
            problem = _password_error(str(password), request.user)
            if problem:
                return _error(400, "validation_error", problem, field="password")
        ser = UserSerializer(request.user, data=data, partial=True)
        ser.is_valid(raise_exception=True)
        user = ser.save()
        if password:
            user.set_password(str(password))
            user.save(update_fields=["password"])
        return Response(UserSerializer(user).data)


class PasswordResetRequestView(APIView):
    """Forgot Password page. Always answers 200 so it does not reveal which emails exist.

    The email goes through MAILERS["default"] (settings); in development that is the console
    backend, so the reset link is printed in the terminal running ``runserver``.
    """

    permission_classes = (AllowAny,)
    authentication_classes: tuple = ()
    throttle_classes = (AuthThrottle,)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request):
        email = str(request.data.get("email") or "").strip()
        if not email or "@" not in email:
            return _error(400, "validation_error", "Please enter a valid email address.", field="email")
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?uid={uid}&token={token}"
            try:
                send_mail(
                    "LABEL SPACE – Reset your password",
                    f"Hi {user.first_name or user.email},\n\n"
                    f"Open this link to choose a new password:\n{link}\n\n"
                    "If you did not ask for this, ignore this email.",
                    settings.DEFAULT_FROM_EMAIL,
                    [user.email],
                )
            except Exception:  # a mail server problem must not reveal whether the account exists
                log.exception("password reset email to user %s failed", user.pk)
        return Response({"detail": "If an account exists for this email, a reset link has been sent."})


class PasswordResetConfirmView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes: tuple = ()
    throttle_classes = (AuthThrottle,)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request):
        invalid = _error(400, "invalid_token", "This reset link is invalid or has expired.")
        try:
            pk = force_str(urlsafe_base64_decode(str(request.data.get("uid") or "")))
            user = User.objects.get(pk=pk, is_active=True)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            return invalid
        if not default_token_generator.check_token(user, str(request.data.get("token") or "")):
            return invalid
        password = str(request.data.get("password") or "")
        problem = _password_error(password, user)
        if problem:
            return _error(400, "validation_error", problem, field="password")
        user.set_password(password)
        user.save(update_fields=["password"])
        return Response({"detail": "Your password has been reset. You can sign in now."})
