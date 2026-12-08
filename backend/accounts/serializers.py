from __future__ import annotations

from typing import Any

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

User = get_user_model()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs.get("email", "").lower().strip()
        password = attrs.get("password", "")

        user = authenticate(
            request=self.context.get("request"),
            email=email,
            password=password,
        )

        if not user:
            # Fallback nếu backend authenticate mặc định không nhận email parameter
            try:
                candidate = User.objects.get(email__iexact=email)
                if candidate.check_password(password):
                    user = candidate
            except User.DoesNotExist:
                user = None

        if not user:
            raise serializers.ValidationError(
                "Email hoặc mật khẩu không chính xác."
            )

        if not user.is_active:
            raise serializers.ValidationError("Tài khoản đã bị vô hiệu hóa.")

        attrs["user"] = user
        return attrs


class RegisterSerializer(serializers.ModelSerializer):
    """Serializer for registering a new user account."""

    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={"input_type": "password"},
    )
    first_name = serializers.CharField(required=False, allow_blank=True, default="")
    last_name = serializers.CharField(required=False, allow_blank=True, default="")
    confirmations = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )

    class Meta:
        model = User
        fields = ("id", "email", "password", "first_name", "last_name", "confirmations")
        read_only_fields = ("id",)
        extra_kwargs = {
            "email": {
                "error_messages": {
                    "unique": "Email này đã được sử dụng trên hệ thống.",
                }
            }
        }

    def create(self, validated_data: dict[str, Any]) -> Any:
        """Tạo người dùng mới với email và username đã chuẩn hóa.

        Args:
            validated_data: Dữ liệu đăng ký đã hợp lệ gồm ``email``, ``password``,
                và các trường tùy chọn ``first_name``, ``last_name``, ``confirmations``.

        Returns:
            User: Đối tượng người dùng vừa được tạo.
        """
        validated_data.pop("confirmations", None)
        email = validated_data["email"].lower().strip()
        validated_data["email"] = email
        validated_data["username"] = email
        return User.objects.create_user(**validated_data)



class UserSelfSerializer(serializers.ModelSerializer):
    """Serializer for the authenticated user's own profile."""

    groups = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "groups",
            "is_staff",
            "is_superuser",
            "is_active",
            "email_verified",
            "date_joined",
        )
        read_only_fields = (
            "id",
            "email",
            "groups",
            "is_staff",
            "is_superuser",
            "is_active",
            "email_verified",
            "date_joined",
        )

    def get_groups(self, obj: Any) -> list[str]:
        """Trả về danh sách tên các nhóm quyền (Django Group) của người dùng.

        Args:
            obj: Đối tượng ``User`` đang được serialize.

        Returns:
            list[str]: Danh sách tên các nhóm mà người dùng thuộc về.
        """
        return list(obj.groups.values_list("name", flat=True))

    def get_email_verified(self, obj: Any) -> bool:
        """Kiểm tra trạng thái xác thực email từ bảng ``EmailAddress`` của allauth.

        Args:
            obj: Đối tượng ``User`` đang được serialize.

        Returns:
            bool: ``True`` nếu email đã được xác thực trong ``EmailAddress``.
        """
        from allauth.account.models import EmailAddress

        return EmailAddress.objects.filter(user=obj, email__iexact=obj.email, verified=True).exists()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "date_joined",
        )
        read_only_fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "date_joined",
        )


class UserUpdateSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(required=False, allow_blank=True)
    last_name = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = User
        fields = ("first_name", "last_name")


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
        style={"input_type": "password"},
    )

    def validate_old_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Mật khẩu hiện tại không chính xác.")
        return value

    def validate(self, attrs):
        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": "Mật khẩu mới không được trùng với mật khẩu cũ."}
            )
        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save()
        return user


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
        style={"input_type": "password"},
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode

        try:
            uid_decoded = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            raise serializers.ValidationError({"uid": "Liên kết khôi phục không hợp lệ."})

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError({"token": "Token khôi phục không hợp lệ hoặc đã hết hạn."})

        attrs["user"] = user
        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        user.set_password(self.validated_data["new_password"])
        user.save()
        return user


class EmailVerifySerializer(serializers.Serializer):
    """Serializer for verifying a user's email address with uid and token."""

    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Giải mã uid và kiểm tra tính hợp lệ của token xác thực email.

        Args:
            attrs: Dữ liệu đầu vào gồm ``uid`` và ``token``.

        Returns:
            dict[str, Any]: Dữ liệu đã hợp lệ kèm đối tượng ``user``.

        Raises:
            serializers.ValidationError: Nếu ``uid`` hoặc ``token`` không hợp lệ.
        """
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode

        try:
            user_id = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=user_id)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            raise serializers.ValidationError({"token": "Liên kết xác thực không hợp lệ hoặc đã hết hạn."})

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError({"token": "Liên kết xác thực không hợp lệ hoặc đã hết hạn."})

        attrs["user"] = user
        return attrs

    def save(self, **kwargs: Any) -> Any:
        """Đánh dấu email của người dùng là đã xác thực trong bảng ``EmailAddress``.

        Args:
            **kwargs: Tham số tùy chọn không sử dụng.

        Returns:
            User: Đối tượng ``User`` đã xác thực email.
        """
        from allauth.account.models import EmailAddress

        user = self.validated_data["user"]
        EmailAddress.objects.update_or_create(
            user=user,
            email=user.email,
            defaults={"verified": True, "primary": True},
        )
        return user


class EmailResendSerializer(serializers.Serializer):
    """Serializer for requesting a new email verification link."""

    email = serializers.EmailField(required=True)
