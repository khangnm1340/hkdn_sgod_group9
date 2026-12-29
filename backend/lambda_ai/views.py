"""Lambda AI views for listing Nuclio functions and running direct inference."""

from __future__ import annotations

import base64
import io
from typing import Any

from django.db import transaction
from PIL import Image, ImageOps
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.models import Image as TaskImage
from datasets.repo import task_for
from datasets.workflow import assert_bulk_annotation_write
from lambda_ai.access import image_for_user, save_image_annotations
from lambda_ai.adapters import normalize_to_sample_json
from lambda_ai.client import NuclioClient, NuclioConnectionError, NuclioTimeoutError
from lambda_ai.models import LambdaRequest
from lambda_ai.runner import enqueue_auto_annotation
from organizations.access import manager_filter
from store.objects import get_store, key_of


class LambdaFunctionsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        client = NuclioClient()
        return Response(client.list_functions(), status=status.HTTP_200_OK)


class LambdaFunctionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, func_id: str):
        client = NuclioClient()
        fn = client.get_function(func_id)
        if not fn:
            return Response({"detail": f"Function '{func_id}' not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(fn, status=status.HTTP_200_OK)

    def post(self, request, func_id: str):
        return LambdaFunctionInvokeView().post(request, func_id)


class LambdaFunctionInvokeView(APIView):
    permission_classes = [IsAuthenticated]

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

        save_to_db = bool(request.data.get("save_to_db", False))
        image_id = request.data.get("image_id")
        if image_id:
            image_doc = image_for_user(request.user.id, image_id, write=save_to_db)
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

        if save_to_db and image_doc is not None:
            save_image_annotations(request.user.id, image_doc, normalized)

        return Response(
            {
                "function_id": func_id,
                "image_file_name": image_file_name,
                "annotations": normalized,
                "metrics": metrics,
            },
            status=status.HTTP_200_OK,
        )


def _requests_for(user):
    """AI runs on the tasks this user owns or manages."""
    return LambdaRequest.objects.filter(manager_filter(user.id, "task__"))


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


class LambdaRequestsListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _requests_for(request.user)[:50]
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

        task = task_for(request.user.id, task_id)
        if not task:
            return Response({"detail": f"Task '{task_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            # The run replaces annotations, so refuse it while images of the task are locked for QC.
            image_ids = TaskImage.objects.filter(task_id=task["_id"]).values("pk")
            assert_bulk_annotation_write(task, request.user.id, image_ids)
            req = LambdaRequest.objects.create(
                function_id=str(func_id),
                task_id=task["_id"],
                status=LambdaRequest.STATUS_QUEUED,
            )
        enqueue_auto_annotation(str(req.id), user_id=request.user.id)
        return Response(_serialize_request(req, include_results=False), status=status.HTTP_202_ACCEPTED)


class LambdaRequestDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, request_id: str):
        req = _requests_for(request.user).filter(id=request_id).first()
        if req is None:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_serialize_request(req, include_results=True), status=status.HTTP_200_OK)

    def delete(self, request, request_id: str):
        req = _requests_for(request.user).filter(id=request_id).first()
        if req is None:
            return Response({"detail": "Request not found."}, status=status.HTTP_404_NOT_FOUND)

        if req.status in (LambdaRequest.STATUS_QUEUED, LambdaRequest.STATUS_STARTED):
            req.status = LambdaRequest.STATUS_CANCELLED
            req.save(update_fields=["status", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
