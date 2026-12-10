from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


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


class UserUpdateSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(required=False, allow_blank=True)
    last_name = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = User
        fields = ("first_name", "last_name")
