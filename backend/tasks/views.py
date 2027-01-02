import hashlib

from django.conf import settings
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo
from datasets.models import AILabelTag, JobMode
from imports import services
from store import objects
from store.db import new_id, now
from store.objects import delete_quietly, get_store

from .serializers import (
    ImageUploadResponseSerializer,
    ImageUploadSerializer,
)
from .shapes import image_read, ordinals


TASK_404 = "Không tìm thấy task (không tồn tại hoặc bạn không phải người tạo task)."


def _error(status, code, message, **extra):
    return Response({
        "error": {
            "code": code,
            "message": message,
            **extra
        }
    }, status=status)


def task_status(image_count: int) -> str:
    """Uploading until the task has its first image, then ready."""

    return "ready" if image_count > 0 else "uploading"


def _task(request, task_id):
    return repo.task_for(
        request.user.id,
        str(task_id)
    )


class TaskImageUploadView(APIView):
    """Load images into an empty task in one request."""

    parser_classes = (
        MultiPartParser,
        FormParser
    )

    @extend_schema(
        request=ImageUploadSerializer,
        responses={201: ImageUploadResponseSerializer, 409: OpenApiTypes.OBJECT}
    )
    def post(self, request, task_id):

        task = _task(request, task_id)

        if task is None:
            return _error(
                404,
                "task_not_found",
                TASK_404
            )

        if not repo.manages_task(task, request.user.id):
            return _error(
                403,
                "permission_denied",
                "Chỉ người tạo task mới thêm ảnh trực tiếp vào task."
            )

        # Fast rejection; the authoritative check is repeated under a row lock.
        if repo.count_images(task["_id"]):
            return _error(
                409,
                "task_has_images",
                "Task đã có ảnh, không thể thêm ảnh mới."
            )

        form = ImageUploadSerializer(
            data={
                "files": request.FILES.getlist("files")
            }
        )

        form.is_valid(raise_exception=True)

        # 1. Validate all files before storing anything

        prepared = []

        for f in form.validated_data["files"]:

            if f.size > settings.IMPORT_MAX_IMAGE_BYTES:
                return _error(
                    400,
                    "image_too_large",
                    f'"{f.name}" vượt giới hạn '
                    f"{settings.IMPORT_MAX_IMAGE_BYTES // (1024 * 1024)} MB mỗi ảnh.",
                    file=f.name
                )

            f.seek(0)

            data = f.read()

            try:
                mime, width, height = services._decode_image(data)

            except ValueError as exc:
                return _error(
                    400,
                    "invalid_image",
                    f'"{f.name}": {exc}',
                    file=f.name
                )

            prepared.append(
                (f.name, data, mime, width, height)
            )

        # 2. Store image files and insert database rows

        task_id = task["_id"]

        t = now()

        store = get_store()

        uploaded = []
        images = []

        try:

            # Lock the same Task row used by dataset import and job creation.
            # Keep the lock until image rows and order counters are committed.
            with transaction.atomic():
                from datasets.job_services import split_initial_images
                from datasets.workflow import assert_bulk_annotation_write

                assert_bulk_annotation_write(task, request.user.id, ())
                locked_task = repo.lock_empty_task(task_id)

                first = repo.reserve_image_orders(task_id, len(prepared))

                for i, (name, data, mime, width, height) in enumerate(prepared):

                    image_id = new_id()

                    key = services.image_key(
                        task_id,
                        image_id,
                        mime
                    )

                    uploaded.append(key)

                    store.put(key, data, mime)

                    images.append({
                        "_id": image_id,
                        "task_id": task_id,
                        "order": first + i,

                        "original_filename": (
                            name.replace("\\", "/")
                            .rsplit("/", 1)[-1][:255]
                            or "image"
                        ),

                        "width": width,
                        "height": height,
                        "mime_type": mime,
                        "size_bytes": len(data),

                        "sha256": hashlib.sha256(data).hexdigest(),

                        "storage": objects.storage_ref(key),

                        "job_id": None,
                        "uploaded_by": request.user.id,

                        "import_request_id": None,
                        "created_at": t,
                    })


                repo.insert_image(images)
                split_initial_images(locked_task, request.user.id)

                repo.touch(task_id)

        except repo.TaskHasImages:
            delete_quietly(uploaded)
            return _error(
                409,
                "task_has_images",
                "Task đã có ảnh, không thể thêm ảnh mới."
            )

        except Exception:

            delete_quietly(uploaded)

            raise

        pos = ordinals(task_id)

        return Response({
            "images": [
                image_read(
                    image,
                    pos.get(image["_id"]),
                    request
                )
                for image in images
            ],

            "task_status": task_status(len(pos)),

        }, status=201)


class JobImageByOrdinalView(APIView):
    """Return an image and annotations by its zero-based job position.

    The client saves the successfully opened image through PATCH Job Detail.
    GET stays read-only (prefetching must not change the resume position).
    """

    @extend_schema(responses=OpenApiTypes.OBJECT, parameters=[
        OpenApiParameter("prioritize_tag", str, enum=AILabelTag.values,
                         description="Put images with the selected AI tag first."),
    ])
    def get(self, request, job_id, ordinal):

        # 1. Find job and check access permission

        found = repo.job_for(
            request.user.id,
            str(job_id)
        )

        if found is None:
            return _error(
                404,
                "job_not_found",
                "Không tìm thấy job hoặc bạn không có quyền truy cập."
            )

        job, task = found

        # 2. Get images belonging to this job only

        images = repo.image_list(
            task["_id"],
            job_id=job["_id"]
        )

        is_ai = job["mode"] == JobMode.AI_LABEL
        has_ai_tags = is_ai or any(image["ai_tag"] is not None for image in images)
        priority = request.query_params.get("prioritize_tag")
        if priority is not None:
            if not has_ai_tags:
                raise serializers.ValidationError({"prioritize_tag": "Only AI Label jobs have image tags."})
            priority = serializers.ChoiceField(choices=AILabelTag.values).run_validation(priority)
            images.sort(key=lambda image: image["ai_tag"] != priority)
        total_images = len(images)

        # 3. Validate ordinal

        if ordinal < 0 or ordinal >= total_images:
            return _error(
                404,
                "image_not_found",
                "Không tìm thấy ảnh trong job."
            )

        # 4. Get the selected image

        image = images[ordinal]

        # 5. Get saved annotations

        from annotations.models import Annotation
        from annotations.views import _annotation_data

        annotations = Annotation.objects.filter(
            image_id=image["_id"]
        ).order_by("n", "created_at")

        # 6. Return image and navigation information

        return Response({

            "task_id": task["_id"],

            "job_id": job["_id"],

            "ordinal": ordinal,

            "total_images": total_images,

            "previous_ordinal": (
                ordinal - 1
                if ordinal > 0
                else None
            ),

            "next_ordinal": (
                ordinal + 1
                if ordinal + 1 < total_images
                else None
            ),

            "image": {
                **image_read(image, ordinal, request),
                "ai_tag": image["ai_tag"],
                **({"ai_reviewed_empty": image["ai_reviewed_empty"]} if is_ai else {}),
            },
            **({} if is_ai else {"qc_status": image["qc_status"]}),
            "annotations": [
                _annotation_data(item)
                for item in annotations
            ],
        })
