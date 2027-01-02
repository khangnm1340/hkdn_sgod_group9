"""Lambda AI views for listing Nuclio functions and running direct inference."""

from __future__ import annotations

import base64
import io
from typing import Any

from django.db.models import Q
from PIL import Image, ImageOps
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.models import Task
from datasets.repo import get_image, get_task
from lambda_ai.adapters import normalize_to_sample_json, save_auto_annotations
from lambda_ai.client import NuclioClient, NuclioConnectionError, NuclioTimeoutError
from lambda_ai.models import LambdaRequest
from lambda_ai.runner import enqueue_auto_annotation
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
                    im = ImageOps.exif_transpose(im)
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


def _serialize_request(req: LambdaRequest, include_results: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(req.id),
        "function_id": req.function_id,
        "task_id": str(req.task_id),
        "status": req.status,
        "total_images": req.total_images,
        "processed_images": req.processed_images,
        "progress": req.progress,
        "metrics": req.metrics or {},
        "error": req.error,
        "created_at": req.created_at.isoformat(),
        "updated_at": req.updated_at.isoformat(),
    }
    if include_results:
        data["results"] = req.results or []
    return data


def _user_visible_task_ids(user) -> set[str] | None:
    """Return task IDs visible to the user (creator or job assignee), or None for superuser."""
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    if getattr(user, "is_superuser", False):
        return None
    ids = (
        Task.objects.filter(Q(created_by_id=user.id) | Q(jobs__assignee_id=user.id))
        .values_list("id", flat=True)
        .distinct()
    )
    return {str(tid) for tid in ids}


class LambdaRequestsListCreateView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        visible_ids = _user_visible_task_ids(request.user)
        qs = LambdaRequest.objects.all()
        if visible_ids is not None:
            qs = qs.filter(task_id__in=visible_ids)
        qs = qs[:50]
        return Response([_serialize_request(r, include_results=False) for r in qs], status=status.HTTP_200_OK)

    def post(self, request):
        func_id = request.data.get("function_id") or request.data.get("function")
        task_id = request.data.get("task_id") or request.data.get("task")
        if not func_id or not task_id:
            return Response(
                {"detail": "Both 'function_id' and 'task_id' are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not NuclioClient().get_function(str(func_id)):
            return Response({"detail": f"Function '{func_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        task = get_task(str(task_id))
        if not task:
            return Response({"detail": f"Task '{task_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        req = LambdaRequest.objects.create(
            function_id=str(func_id),
            task_id=task["_id"],
            status=LambdaRequest.STATUS_QUEUED,
        )
        user_id = getattr(request.user, "id", None) or task.get("owner_id")
        enqueue_auto_annotation(str(req.id), user_id=user_id)
        return Response(_serialize_request(req, include_results=False), status=status.HTTP_202_ACCEPTED)


class LambdaRequestDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, request_id: str):
        try:
            req = LambdaRequest.objects.get(id=request_id)
        except LambdaRequest.DoesNotExist:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)
        visible_ids = _user_visible_task_ids(request.user)
        if visible_ids is not None and str(req.task_id) not in visible_ids:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_serialize_request(req, include_results=True), status=status.HTTP_200_OK)

    def delete(self, request, request_id: str):
        try:
            req = LambdaRequest.objects.get(id=request_id)
        except LambdaRequest.DoesNotExist:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)
        visible_ids = _user_visible_task_ids(request.user)
        if visible_ids is not None and str(req.task_id) not in visible_ids:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)

        if req.status in (LambdaRequest.STATUS_QUEUED, LambdaRequest.STATUS_STARTED):
            req.status = LambdaRequest.STATUS_CANCELLED
            req.save(update_fields=["status", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
