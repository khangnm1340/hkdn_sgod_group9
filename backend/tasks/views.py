from hashlib import sha256
from uuid import uuid4

from drf_spectacular.utils import extend_schema
from PIL import Image as PILImage
from django.core.files.storage import default_storage
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Image, Task
from .serializers import (
    ImageReadSerializer,
    ImageUploadResponseSerializer,
    ImageUploadSerializer,
    TaskCreateSerializer,
    TaskReadSerializer,
)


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