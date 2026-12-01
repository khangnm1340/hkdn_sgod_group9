import mimetypes
from hashlib import sha256
from uuid import uuid4

from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from PIL import Image as PILImage
from rest_framework import generics, serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from annotations.serializers import AnnotationReadSerializer

from .models import Image, Task
from .serializers import (
    ImageReadSerializer,
    ImageUploadResponseSerializer,
    ImageUploadSerializer,
    TaskCreateSerializer,
    TaskImageFrameResponseSerializer,
    TaskReadSerializer,
)


class ImageFileRenderer(BaseRenderer):
    media_type = "image/*"
    format = "image"
    charset = None

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class TaskCreateView(generics.CreateAPIView):
    queryset = Task.objects.all()
    serializer_class = TaskCreateSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class TaskDetailView(generics.RetrieveAPIView):
    serializer_class = TaskReadSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Task.objects.filter(owner=self.request.user)


class TaskImageUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        responses={200: ImageReadSerializer(many=True)},
    )
    def get(self, request, task_id):
        task = get_object_or_404(
            Task,
            pk=task_id,
            owner=request.user,
        )
        images = Image.objects.filter(task=task).order_by("ordinal")
        return Response(ImageReadSerializer(images, many=True).data)

    @extend_schema(
        request=ImageUploadSerializer,
        responses={201: ImageUploadResponseSerializer},
    )
    def post(self, request, task_id):
        # Giữ nguyên phần xử lý upload hiện tại của bạn


        # MVP owner-only: user khác không tìm thấy Task để upload vào.
        task = get_object_or_404(
            Task,
            pk=task_id,
            owner=request.user,
        )

        upload_serializer = ImageUploadSerializer(
            data={"files": request.FILES.getlist("files")}
        )
        upload_serializer.is_valid(raise_exception=True)
        uploaded_files = upload_serializer.validated_data["files"]

        prepared_files = []
        for uploaded_file in uploaded_files:
            if uploaded_file.size > 25 * 1024**3:
                raise serializers.ValidationError({
                    "files": [f"{uploaded_file.name} exceeds the 25 GB file limit."]
                })

            uploaded_file.seek(0)
            with PILImage.open(uploaded_file) as image:
                width, height = image.size
                image_format = image.format

            uploaded_file.seek(0)
            checksum = sha256()
            for chunk in uploaded_file.chunks():
                checksum.update(chunk)
            uploaded_file.seek(0)

            extension = next(
                (
                    ext
                    for ext, image_format_name
                    in PILImage.registered_extensions().items()
                    if image_format_name == image_format
                ),
                ".img",
            )

            prepared_files.append({
                "file": uploaded_file,
                "width": width,
                "height": height,
                "extension": extension,
                "checksum": checksum.hexdigest(),
            })

        stored_paths = []
        try:
            with transaction.atomic():
                task = get_object_or_404(
                    Task.objects.select_for_update(),
                    pk=task_id,
                    owner=request.user,
                )
                first_ordinal = task.images.count()
                created_images = []

                for index, item in enumerate(prepared_files):
                    uploaded_file = item["file"]
                    stored_path = default_storage.save(
                        f"tasks/{task.pk}/{uuid4().hex}{item['extension']}",
                        uploaded_file,
                    )
                    stored_paths.append(stored_path)

                    created_images.append(Image.objects.create(
                        task=task,
                        filename=uploaded_file.name,
                        relative_path=stored_path,
                        width=item["width"],
                        height=item["height"],
                        ordinal=first_ordinal + index,
                        size=uploaded_file.size,
                        checksum=item["checksum"],
                    ))

                task.status = Task.Status.READY
                task.save(update_fields=["status", "updated_at"])

        except Exception:
            for stored_path in stored_paths:
                default_storage.delete(stored_path)
            raise

        return Response(
            {
                "images": ImageReadSerializer(created_images, many=True).data,
                "task_status": task.status,
            },
            status=status.HTTP_201_CREATED,
        )


class TaskImageByOrdinalView(APIView):
    """Return one task image and its annotations using its zero-based ordinal."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: TaskImageFrameResponseSerializer})
    def get(self, request, task_id, ordinal):
        task = get_object_or_404(Task, pk=task_id, owner=request.user)
        image = get_object_or_404(Image, task=task, ordinal=ordinal)

        task_images = Image.objects.filter(task=task)
        previous_ordinal = (
            task_images.filter(ordinal__lt=image.ordinal)
            .order_by("-ordinal")
            .values_list("ordinal", flat=True)
            .first()
        )
        next_ordinal = (
            task_images.filter(ordinal__gt=image.ordinal)
            .order_by("ordinal")
            .values_list("ordinal", flat=True)
            .first()
        )

        annotations = image.annotations.select_related("label", "created_by").all()
        return Response({
            "task_id": task.pk,
            "ordinal": image.ordinal,
            "total_images": task_images.count(),
            "previous_ordinal": previous_ordinal,
            "next_ordinal": next_ordinal,
            "image": ImageReadSerializer(
                image,
                context={"request": request},
            ).data,
            "annotations": AnnotationReadSerializer(annotations, many=True).data,
        })


class ImageFileView(APIView):
    """Stream a stored image only to its task owner."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [ImageFileRenderer]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if isinstance(response, Response) and response.status_code >= 400:
            json_renderer = JSONRenderer()
            response.accepted_renderer = json_renderer
            response.accepted_media_type = json_renderer.media_type
            response.renderer_context["response"] = response
        return response

    @extend_schema(responses={(200, "image/*"): bytes})
    def get(self, request, image_id):
        image = get_object_or_404(
            Image.objects.select_related("task"),
            pk=image_id,
            task__owner=request.user,
        )
        try:
            image_file = default_storage.open(image.relative_path, "rb")
        except (FileNotFoundError, OSError) as error:
            raise Http404("Image file was not found.") from error

        content_type = (
            mimetypes.guess_type(image.relative_path)[0]
            or mimetypes.guess_type(image.filename)[0]
            or "application/octet-stream"
        )
        return FileResponse(
            image_file,
            content_type=content_type,
            filename=image.filename,
            as_attachment=False,
        )
