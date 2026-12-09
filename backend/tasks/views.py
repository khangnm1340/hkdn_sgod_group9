"""GET/POST /api/v1/tasks/{task_id}/images/ - list / upload local images of a task.

From branch ``thu_create-task-local-image``, now on the shared tables: a task is a
``datasets.Dataset`` row and every image a ``media`` row, the file being stored in
STORAGE_DIR like the images of an imported dataset. So images uploaded here show up
in the task's jobs, the editor and every export.

* GET  - any member of the task; images in upload order.
* POST - multipart ``files`` (one or more JPG / PNG); task creator only.
  All files are checked first; nothing is stored unless every file is a valid image.
"""

import hashlib

from django.conf import settings
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from imports import services
from store import objects
from store.db import new_id, now
from store.objects import delete_quietly, get_store

from .serializers import (
    ImageReadSerializer,
    ImageUploadResponseSerializer,
    ImageUploadSerializer,
)
from .shapes import image_read, ordinals


def _visible_images(task, user_id):
    media = repo.media_list(task["_id"])
    if repo.is_creator(task, user_id):
        return dict(enumerate(media))
    jobs = {job["_id"] for job, _ in repo.jobs_for(user_id, task["_id"])}
    return {ordinal: image for ordinal, image in enumerate(media) if image.get("job_id") in jobs}


TASK_404 = "Không tìm thấy task (không tồn tại hoặc bạn không phải thành viên)."


def _error(status, code, message, **extra):
    return Response({"error": {"code": code, "message": message, **extra}}, status=status)


def task_status(image_count: int) -> str:
    """"uploading" until the task has its first image, then "ready"."""
    return "ready" if image_count > 0 else "uploading"


def _task(request, task_id):
    return repo.dataset_for(request.user.id, str(task_id))


class TaskImageUploadView(APIView):
    parser_classes = (MultiPartParser, FormParser)

    @extend_schema(responses={200: ImageReadSerializer(many=True)})
    def get(self, request, task_id):
        task = _task(request, task_id)
        if task is None:
            return _error(404, "task_not_found", TASK_404)
        media = _visible_images(task, request.user.id)
        return Response([image_read(image, n, request) for n, image in media.items()])

    @extend_schema(request=ImageUploadSerializer, responses={201: ImageUploadResponseSerializer})
    def post(self, request, task_id):
        task = _task(request, task_id)
        if task is None:
            return _error(404, "task_not_found", TASK_404)
        if not repo.is_creator(task, request.user.id):
            return _error(403, "permission_denied", "Chỉ người tạo task mới thêm ảnh trực tiếp vào task.")

        form = ImageUploadSerializer(data={"files": request.FILES.getlist("files")})
        form.is_valid(raise_exception=True)

        # 1. check every file before storing anything
        prepared = []
        for f in form.validated_data["files"]:
            if f.size > settings.IMPORT_MAX_IMAGE_BYTES:
                return _error(400, "image_too_large", f'"{f.name}" vượt giới hạn '
                              f"{settings.IMPORT_MAX_IMAGE_BYTES // (1024 * 1024)} MB mỗi ảnh.", file=f.name)
            f.seek(0)
            data = f.read()
            try:
                mime, width, height = services._decode_image(data)
            except ValueError as exc:
                return _error(400, "invalid_image", f'"{f.name}": {exc}', file=f.name)
            prepared.append((f.name, data, mime, width, height))

        # 2. store the files, then insert the rows in one transaction
        dataset_id, t, store = task["_id"], now(), get_store()
        first = repo.reserve_media_orders(dataset_id, len(prepared))
        uploaded, media = [], []
        try:
            for i, (name, data, mime, width, height) in enumerate(prepared):
                image_id = new_id()
                key = services.media_key(dataset_id, image_id, mime)
                store.put(key, data, mime)
                uploaded.append(key)
                media.append({
                    "_id": image_id, "dataset_id": dataset_id, "order": first + i,
                    "original_filename": name.replace("\\", "/").rsplit("/", 1)[-1][:255] or "image",
                    "width": width, "height": height, "mime_type": mime, "size_bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(), "storage": objects.storage_ref(key),
                    "job_id": None, "uploaded_by": request.user.id,
                    "import_batch_id": None, "created_at": t,
                })
            with transaction.atomic():
                repo.insert_media(media)
                repo.touch(dataset_id)
        except Exception:
            delete_quietly(uploaded)
            raise

        pos = ordinals(dataset_id)
        return Response({
            "images": [image_read(m, pos.get(m["_id"]), request) for m in media],
            "task_status": task_status(len(pos)),
        }, status=201)


class TaskImageByOrdinalView(APIView):
    """Return an image and its saved annotations by its zero-based task position."""

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, task_id, ordinal):
        task = repo.dataset_for(request.user.id, str(task_id))
        if task is None:
            return _error(404, "task_not_found", TASK_404)
        media = _visible_images(task, request.user.id)
        if ordinal not in media:
            return _error(404, "image_not_found", "Không tìm thấy ảnh trong task.")
        image = media[ordinal]
        visible_ordinals = list(media)
        position = visible_ordinals.index(ordinal)
        from annotations.models import Annotation
        from annotations.views import _annotation_data

        annotations = Annotation.objects.filter(image_id=image["_id"]).order_by("n", "created_at")
        return Response({
            "task_id": task["_id"],
            "ordinal": ordinal,
            "total_images": len(media),
            "previous_ordinal": visible_ordinals[position - 1] if position else None,
            "next_ordinal": visible_ordinals[position + 1] if position + 1 < len(media) else None,
            "image": image_read(image, ordinal, request),
            "annotations": [_annotation_data(item) for item in annotations],
        })
