from __future__ import annotations

from typing import Any

from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import PersonalAccessToken


class TokenAuthentication(authentication.BaseAuthentication):
    """
    Xác thực bằng Personal Access Token (Bearer Token).
    Header: Authorization: Bearer <personal_access_token>
    """
    keyword = "Bearer"

    def authenticate(self, request: Any) -> tuple[Any, PersonalAccessToken] | None:
        auth_header = authentication.get_authorization_header(request).split()

        if not auth_header or auth_header[0].lower() != self.keyword.lower().encode():
            return None

        if len(auth_header) == 1:
            raise exceptions.AuthenticationFailed("Thiếu giá trị token trong header Authorization.")
        if len(auth_header) > 2:
            raise exceptions.AuthenticationFailed("Header Authorization không hợp lệ.")

        try:
            raw_token = auth_header[1].decode("utf-8")
        except UnicodeError:
            raise exceptions.AuthenticationFailed("Token chứa ký tự không hợp lệ.")

        token_hash = PersonalAccessToken.hash_token(raw_token)
        try:
            token = PersonalAccessToken.objects.select_related("user").get(token_hash=token_hash)
        except PersonalAccessToken.DoesNotExist:
            raise exceptions.AuthenticationFailed("Token không hợp lệ hoặc đã bị thu hồi.")

        if not token.user.is_active:
            raise exceptions.AuthenticationFailed("Tài khoản người dùng đã bị vô hiệu hóa.")

        if token.is_expired:
            raise exceptions.AuthenticationFailed("Token đã hết hạn.")

        # Kiểm tra giới hạn Read-only đối với các thao tác ghi dữ liệu
        if token.read_only and request.method not in ("GET", "HEAD", "OPTIONS"):
            raise exceptions.PermissionDenied("Token này chỉ có quyền đọc (Read-only).")

        # Cập nhật thời điểm sử dụng cuối cùng
        PersonalAccessToken.objects.filter(id=token.id).update(last_used=timezone.now())

        return (token.user, token)
