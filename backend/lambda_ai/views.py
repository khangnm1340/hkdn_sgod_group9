"""Lambda AI views for listing Nuclio functions and running direct inference."""

from __future__ import annotations

import base64
import io
from typing import Any

from PIL import Image
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.repo import get_image
from lambda_ai.adapters import normalize_to_sample_json, save_auto_annotations
from lambda_ai.client import NuclioClient, NuclioConnectionError, NuclioTimeoutError
from store.objects import get_store, key_of


class LambdaFunctionsListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        client = NuclioClient()
        return Response(client.list_functions(), status=status.HTTP_200_OK)


class LambdaFunctionDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, func_id: str):
        client = NuclioClient()
        fn = client.get_function(func_id)
        if not fn:
            return Response({"detail": f"Function '{func_id}' not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(fn, status=status.HTTP_200_OK)

    def post(self, request, func_id: str):
        return LambdaFunctionInvokeView().post(request, func_id)


class LambdaFunctionInvokeView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, func_id: str):
        client = NuclioClient()
        fn = client.get_function(func_id)
        if not fn:
            return Response({"detail": f"Function '{func_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        image_doc: dict[str, Any] | None = None
        image_bytes: bytes | None = None
        image_file_name = "upload.jpg"
        width = 0
        height = 0

        image_id = request.data.get("image_id")
        if image_id:
            image_doc = get_image(str(image_id))
            if not image_doc:
                return Response({"detail": f"Image '{image_id}' not found."}, status=status.HTTP_404_NOT_FOUND)
            try:
                image_bytes = get_store().get(key_of(image_doc["storage"]))
            except FileNotFoundError:
                return Response({"detail": "Image file missing in storage."}, status=status.HTTP_404_NOT_FOUND)
            image_file_name = image_doc.get("original_filename", f"{image_id}.jpg")
            width = int(image_doc.get("width", 0))
            height = int(image_doc.get("height", 0))
        elif "image" in request.FILES:
            uploaded = request.FILES["image"]
            image_bytes = uploaded.read()
            image_file_name = uploaded.name or "upload.jpg"
        elif request.data.get("image_base64"):
            raw_b64 = str(request.data["image_base64"])
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                image_bytes = base64.b64decode(raw_b64)
            except Exception:
                return Response({"detail": "Invalid image_base64."}, status=status.HTTP_400_BAD_REQUEST)
            image_file_name = str(request.data.get("image_file_name") or "upload.jpg")
        else:
            return Response(
                {"detail": "Provide 'image_id', multipart 'image', or 'image_base64'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if width <= 0 or height <= 0:
            try:
                with Image.open(io.BytesIO(image_bytes)) as im:
                    width, height = im.size
            except Exception:
                return Response({"detail": "Invalid image bytes."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            raw_result = client.invoke_function(func_id, image_bytes)
        except NuclioTimeoutError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_504_GATEWAY_TIMEOUT)
        except NuclioConnectionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        raw_annotations = raw_result.get("annotations", [])
        metrics = raw_result.get("metrics", {"inference_ms": 0.0, "ram_mb": 0.0, "vram_mb": 0.0})
        normalized = normalize_to_sample_json(raw_annotations, image_file_name, width, height)

        save_to_db = bool(request.data.get("save_to_db", False))
        if save_to_db and image_doc is not None:
            user_id = getattr(request.user, "id", None) or image_doc.get("uploaded_by")
            if user_id:
                save_auto_annotations(str(image_doc["task_id"]), image_doc, normalized, int(user_id), mode="replace")

        return Response(
            {
                "function_id": func_id,
                "image_file_name": image_file_name,
                "annotations": normalized,
                "metrics": metrics,
            },
            status=status.HTTP_200_OK,
        )
