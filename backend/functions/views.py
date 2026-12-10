"""Views for Native Functions (/api/functions/...)."""

from __future__ import annotations

import base64
from typing import Any

from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from functions.models import NativeFunction

# 1x1 transparent PNG fallback when a function has no custom preview image
_DEFAULT_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _serialize_function(fn: NativeFunction) -> dict[str, Any]:
    return {
        "id": str(fn.id),
        "name": fn.name,
        "provider": fn.provider,
        "url": fn.url,
        "kind": fn.kind,
        "description": fn.description,
        "labels": fn.labels or [],
        "created_at": fn.created_at.isoformat(),
        "updated_at": fn.updated_at.isoformat(),
    }


class NativeFunctionsListCreateView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(operation_id="functions_list")
    def get(self, request):
        items = [_serialize_function(fn) for fn in NativeFunction.objects.all()]
        return Response(items, status=status.HTTP_200_OK)

    @extend_schema(operation_id="functions_create")
    def post(self, request):
        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"name": ["This field is required."]}, status=status.HTTP_400_BAD_REQUEST)

        provider = str(request.data.get("provider", "nuclio")).strip() or "nuclio"
        url = str(request.data.get("url", "")).strip()
        kind = str(request.data.get("kind", "ocr")).strip() or "ocr"
        description = str(request.data.get("description", "")).strip()
        labels = request.data.get("labels", [])
        if not isinstance(labels, list):
            return Response({"labels": ["Must be a list."]}, status=status.HTTP_400_BAD_REQUEST)

        preview_bytes: bytes | None = None
        if "preview_image" in request.FILES:
            preview_bytes = request.FILES["preview_image"].read()
        elif request.data.get("preview_image_base64"):
            raw_b64 = str(request.data["preview_image_base64"])
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                preview_bytes = base64.b64decode(raw_b64)
            except Exception:
                return Response({"preview_image_base64": ["Invalid base64."]}, status=status.HTTP_400_BAD_REQUEST)

        fn = NativeFunction.objects.create(
            name=name,
            provider=provider,
            url=url,
            kind=kind,
            description=description,
            labels=labels,
            preview_image=preview_bytes,
        )
        return Response(_serialize_function(fn), status=status.HTTP_201_CREATED)


class NativeFunctionDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(operation_id="functions_retrieve")
    def get(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_serialize_function(fn), status=status.HTTP_200_OK)

    @extend_schema(operation_id="functions_destroy")
    def delete(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        fn.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class NativeFunctionPreviewView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(operation_id="functions_retrieve_preview")
    def get(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        data = bytes(fn.preview_image) if fn.preview_image else _DEFAULT_PNG
        content_type = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
        return HttpResponse(data, content_type=content_type)
