from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PersonalAccessToken
from .serializers import (
    AccessTokenCreateSerializer,
    AccessTokenReadSerializer,
    AccessTokenUpdateSerializer,
)


@extend_schema(tags=["Personal Access Tokens"])
class AccessTokenListCreateView(generics.ListCreateAPIView):
    """
    GET: Xem danh sách API Tokens của user hiện tại.
    POST: Tạo mới token, trả về raw token 1 lần duy nhất.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return PersonalAccessToken.objects.filter(user=self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AccessTokenCreateSerializer
        return AccessTokenReadSerializer


@extend_schema(tags=["Personal Access Tokens"])
class AccessTokenSelfView(APIView):
    """
    Xem thông tin của chính token đang gửi request qua Bearer header.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs) -> Response:
        token = request.auth
        if not token or not isinstance(token, PersonalAccessToken):
            raise ValidationError("Yêu cầu này phải được gửi bằng Personal Access Token (Bearer header).")

        serializer = AccessTokenReadSerializer(token)
        return Response(serializer.data, status=status.HTTP_200_OK)


@extend_schema(tags=["Personal Access Tokens"])
class AccessTokenDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET: Xem chi tiết một token theo ID.
    PATCH: Cập nhật name, expiry_date, read_only.
    DELETE: Thu hồi vĩnh viễn token.
    """
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return PersonalAccessToken.objects.filter(user=self.request.user)

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return AccessTokenUpdateSerializer
        return AccessTokenReadSerializer
