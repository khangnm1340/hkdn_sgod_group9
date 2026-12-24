"""Views for Native Functions (/api/functions/...)."""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.error
import urllib.request
from typing import Any

from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from PIL import Image, ImageOps
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.repo import get_image
from functions.models import NativeFunction
from lambda_ai.adapters import normalize_to_sample_json, save_auto_annotations
from store.objects import get_store, key_of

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
        "has_api_key": bool(fn.api_key),
        "kind": fn.kind,
        "description": fn.description,
        "labels": fn.labels or [],
        "created_at": fn.created_at.isoformat(),
        "updated_at": fn.updated_at.isoformat(),
    }


class NativeFunctionsListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="functions_list")
    def get(self, request):
        items = [_serialize_function(fn) for fn in NativeFunction.objects.filter(owner=request.user)]
        return Response(items, status=status.HTTP_200_OK)

    @extend_schema(operation_id="functions_create")
    def post(self, request):
        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"name": ["This field is required."]}, status=status.HTTP_400_BAD_REQUEST)

        provider = str(request.data.get("provider", "nuclio")).strip() or "nuclio"
        url = str(request.data.get("url", "")).strip()
        api_key = str(request.data.get("api_key", "")).strip()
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
            owner=request.user,
            name=name,
            provider=provider,
            url=url,
            api_key=api_key,
            kind=kind,
            description=description,
            labels=labels,
            preview_image=preview_bytes,
        )
        return Response(_serialize_function(fn), status=status.HTTP_201_CREATED)


class NativeFunctionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="functions_retrieve")
    def get(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id, owner=request.user)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_serialize_function(fn), status=status.HTTP_200_OK)

    @extend_schema(operation_id="functions_destroy")
    def delete(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id, owner=request.user)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        fn.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class NativeFunctionPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="functions_retrieve_preview")
    def get(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id, owner=request.user)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)
        data = bytes(fn.preview_image) if fn.preview_image else _DEFAULT_PNG
        content_type = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
        return HttpResponse(data, content_type=content_type)


def _normalize_external_response(payload: Any, default_kind: str) -> list[dict[str, Any]]:
    """Convert Hugging Face, Roboflow, or standard external inference JSON to raw annotation items."""
    if isinstance(payload, dict) and isinstance(payload.get("annotations"), list):
        return payload["annotations"]

    if isinstance(payload, dict) and isinstance(payload.get("predictions"), list):
        items: list[dict[str, Any]] = []
        for pred in payload["predictions"]:
            if not isinstance(pred, dict):
                continue
            if all(k in pred for k in ("x", "y", "width", "height")):
                cx = float(pred["x"])
                cy = float(pred["y"])
                w = float(pred["width"])
                h = float(pred["height"])
                label = str(pred.get("class") or default_kind or "face").lower()
                kind = "face" if "face" in label or default_kind == "face" else "ocr"
                items.append(
                    {
                        "kind": kind,
                        "shape": "rectangle",
                        "points": [
                            [cx - w / 2.0, cy - h / 2.0],
                            [cx + w / 2.0, cy + h / 2.0],
                        ],
                        "confidence": float(pred.get("confidence", 1.0)),
                        "transcription": None if kind == "face" else str(pred.get("class", "")),
                    }
                )
        return items

    if isinstance(payload, list):
        items: list[dict[str, Any]] = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            box = entry.get("box")
            if isinstance(box, dict) and all(k in box for k in ("xmin", "ymin", "xmax", "ymax")):
                label = str(entry.get("label") or default_kind or "face").lower()
                kind = "face" if "face" in label or default_kind == "face" else "ocr"
                items.append(
                    {
                        "kind": kind,
                        "shape": "rectangle",
                        "points": [
                            [float(box["xmin"]), float(box["ymin"])],
                            [float(box["xmax"]), float(box["ymax"])],
                        ],
                        "confidence": float(entry.get("score", 1.0)),
                        "transcription": None if kind == "face" else str(entry.get("label", "")),
                    }
                )
        return items

    return []


class NativeFunctionInvokeView(APIView):
    """Proxy image inference to an external Native Function URL (e.g. Hugging Face)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="functions_invoke")
    def post(self, request, function_id: str):
        try:
            fn = NativeFunction.objects.get(id=function_id, owner=request.user)
        except NativeFunction.DoesNotExist:
            return Response({"detail": "Function not found."}, status=status.HTTP_404_NOT_FOUND)

        if not fn.url:
            return Response(
                {"detail": "This native function has no endpoint URL configured."},
                status=status.HTTP_400_BAD_REQUEST,
            )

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
                    im = ImageOps.exif_transpose(im)
                    width, height = im.size
            except Exception:
                return Response({"detail": "Invalid image bytes."}, status=status.HTTP_400_BAD_REQUEST)

        target_url = fn.url
        if "roboflow.com" in target_url:
            if fn.api_key and "api_key=" not in target_url:
                sep = "&" if "?" in target_url else "?"
                target_url = f"{target_url}{sep}api_key={fn.api_key}"
            body_bytes = base64.b64encode(image_bytes)
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
        else:
            body_bytes = image_bytes
            headers = {"Content-Type": "application/octet-stream"}
            if fn.api_key:
                headers["Authorization"] = f"Bearer {fn.api_key}"

        req = urllib.request.Request(target_url, data=body_bytes, headers=headers, method="POST")
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw_body = resp.read().decode("utf-8")
                payload = json.loads(raw_body)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            return Response(
                {"detail": f"External endpoint error ({exc.code}): {err_body}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except urllib.error.URLError as exc:
            return Response(
                {"detail": f"Cannot reach external endpoint: {exc.reason}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except Exception as exc:
            return Response(
                {"detail": f"Invalid response from external endpoint: {exc}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_annotations = _normalize_external_response(payload, fn.kind)
        normalized = normalize_to_sample_json(raw_annotations, image_file_name, width, height)

        save_to_db = bool(request.data.get("save_to_db", False))
        if save_to_db and image_doc is not None:
            user_id = getattr(request.user, "id", None) or image_doc.get("uploaded_by")
            if user_id:
                save_auto_annotations(str(image_doc["task_id"]), image_doc, normalized, int(user_id), mode="replace")

        return Response(
            {
                "function_id": str(fn.id),
                "image_file_name": image_file_name,
                "annotations": normalized,
                "metrics": {"inference_ms": inference_ms, "ram_mb": 0.0, "vram_mb": 0.0},
            },
            status=status.HTTP_200_OK,
        )
