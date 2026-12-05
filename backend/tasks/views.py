import mimetypes
from hashlib import sha256
from uuid import uuid4
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Max, Q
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
from annotations.models import Annotation
from annotations.serializers import  AnnotationSerializer
from .models import Job, Task
from datasets.models import Image
from .serializers import (
    ImageReadSerializer,
    ImageUploadResponseSerializer,
    ImageUploadSerializer,
    JobAnnotationsResponseSerializer,
    JobCreateSerializer,
    JobReadSerializer,
    TaskCreateSerializer,
    TaskImageFrameResponseSerializer,
    TaskReadSerializer,
    JobImageFrameResponseSerializer,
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


class TaskJobListCreateView(APIView):
    """List a task owner's jobs or create a job from selected task images."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: JobReadSerializer(many=True)})
    def get(self, request, task_id):
        task = get_object_or_404(Task, pk=task_id)
        jobs = Job.objects.filter(task=task)
        if task.owner_id != request.user.pk:
            jobs = jobs.filter(assignee=request.user)
            if not jobs.exists():
                raise Http404

        return Response(
            JobReadSerializer(
                jobs.prefetch_related("images").select_related("assignee"),
                many=True,
                context={"request": request},
            ).data
        )

    @extend_schema(
        request=JobCreateSerializer,
        responses={201: JobReadSerializer},
    )
    def post(self, request, task_id):
        task = get_object_or_404(Task, pk=task_id, owner=request.user)
        serializer = JobCreateSerializer(
            data=request.data,
            context={"task": task},
        )
        serializer.is_valid(raise_exception=True)
        job = serializer.save()
        return Response(
            JobReadSerializer(job, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


def get_accessible_job(request, job_id):
    return get_object_or_404(
        Job.objects.filter(
            Q(task__owner=request.user) | Q(assignee=request.user)
        ).distinct(),
        pk=job_id,
    )


class JobDetailView(APIView):
    """Return job metadata and the first image for opening the workspace."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: JobReadSerializer})
    def get(self, request, job_id):
        job = get_accessible_job(request, job_id)
        return Response(
            JobReadSerializer(
                job,
                context={"request": request},
            ).data
        )


class JobImageListView(APIView):
    """Return the images assigned to a job, in ordinal order."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ImageReadSerializer(many=True)})
    def get(self, request, job_id):
        job = get_accessible_job(request, job_id)
        images = job.images.order_by("ordinal")
        return Response(
            ImageReadSerializer(
                images,
                many=True,
                context={"request": request},
            ).data
        )


class JobAnnotationListView(APIView):
    """Return annotations belonging to a job."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: JobAnnotationsResponseSerializer}
    )
    def get(self, request, job_id):

        job = get_accessible_job(request, job_id)

        annotation_rows = Annotation.objects.filter(
            image__job=job
        ).select_related(
            "image",
            "created_by",
        ).order_by(
            "image__ordinal",
            "created_at",
        )

        return Response({
            "job_id": job.pk,
            "annotations": AnnotationSerializer(
                annotation_rows,
                many=True,
            ).data,
        })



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

        images = Image.objects.filter(
            task=task
        ).order_by("ordinal")

        return Response(
            ImageReadSerializer(
                images,
                many=True,
                context={"request": request},
            ).data
        )

    @extend_schema(
        request=ImageUploadSerializer,
        responses={201: ImageUploadResponseSerializer},
    )
    def post(self, request, task_id):

        task = get_object_or_404(
            Task,
            pk=task_id,
            owner=request.user,
        )

        upload_serializer = ImageUploadSerializer(
            data={
                "files": request.FILES.getlist("files")
            }
        )

        upload_serializer.is_valid(
            raise_exception=True
        )

        uploaded_files = (
            upload_serializer.validated_data["files"]
        )

        prepared_files = []

        # Prepare all uploaded images
        for uploaded_file in uploaded_files:

            if uploaded_file.size > 25 * 1024**3:
                raise serializers.ValidationError({
                    "files": [
                        f"{uploaded_file.name} exceeds "
                        "the 25 GB file limit."
                    ]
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
        created_images = []

        try:

            with transaction.atomic():

                task = get_object_or_404(
                    Task.objects.select_for_update(),
                    pk=task_id,
                    owner=request.user,
                )

                # Find the next available ordinal
                max_ordinal = task.images.aggregate(
                    max_ordinal=Max("ordinal")
                )["max_ordinal"]

                first_ordinal = (
                    0 if max_ordinal is None
                    else max_ordinal + 1
                )

                # Save every uploaded image
                for index, item in enumerate(
                    prepared_files
                ):

                    uploaded_file = item["file"]

                    stored_path = default_storage.save(
                        f"tasks/{task.pk}/"
                        f"{uuid4().hex}{item['extension']}",
                        uploaded_file,
                    )

                    stored_paths.append(stored_path)

                    # IMPORTANT: This must be inside
                    # the for loop
                    created_images.append(
                        Image.objects.create(
                            dataset=task.dataset,
                            task=task,
                            job=None,
                            original_filename=uploaded_file.name,
                            relative_path=stored_path,
                            width=item["width"],
                            height=item["height"],
                            ordinal=first_ordinal + index,
                            size=uploaded_file.size,
                            checksum=item["checksum"],
                        )
                    )

                # Update task after all images are saved
                task.status = Task.Status.READY

                task.save(
                    update_fields=[
                        "status",
                        "updated_at",
                    ]
                )

        except Exception:

            for stored_path in stored_paths:
                default_storage.delete(stored_path)

            raise

        return Response(
            {
                "images": ImageReadSerializer(
                    created_images,
                    many=True,
                    context={"request": request},
                ).data,

                "task_status": task.status,
            },
            status=status.HTTP_201_CREATED,
        )



def build_image_frame(
    request,
    task,
    images,
    ordinal,
    job=None,
):

    image = get_object_or_404(
        images,
        ordinal=ordinal,
    )

    previous_ordinal = (
        images.filter(ordinal__lt=image.ordinal)
        .order_by("-ordinal")
        .values_list("ordinal", flat=True)
        .first()
    )

    next_ordinal = (
        images.filter(ordinal__gt=image.ordinal)
        .order_by("ordinal")
        .values_list("ordinal", flat=True)
        .first()
    )

    annotations = image.annotations.order_by(
        "created_at"
    )

    data = {
        "task_id": task.pk,
        "ordinal": image.ordinal,
        "total_images": images.count(),
        "previous_ordinal": previous_ordinal,
        "next_ordinal": next_ordinal,
        "image": ImageReadSerializer(
            image,
            context={"request": request},
        ).data,
        "annotations": AnnotationSerializer(
            annotations,
            many=True,
        ).data,
    }

    if job is not None:
        data["job_id"] = job.pk

    return Response(data)


class TaskImageByOrdinalView(APIView):
    """Navigate images within a task."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: TaskImageFrameResponseSerializer}
    )
    def get(self, request, task_id, ordinal):

        task = get_object_or_404(
            Task,
            pk=task_id,
            owner=request.user,
        )

        images = task.images.all()

        return build_image_frame(
            request=request,
            task=task,
            images=images,
            ordinal=ordinal,
        )


class JobImageByOrdinalView(APIView):
    """Navigate only the images assigned to a job."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: JobImageFrameResponseSerializer}
    )
    def get(self, request, job_id, ordinal):

        job = get_accessible_job(
            request,
            job_id,
        )

        images = job.images.filter(
            task=job.task,
        )

        return build_image_frame(
            request=request,
            task=job.task,
            images=images,
            ordinal=ordinal,
            job=job,
        )



class ImageFileView(APIView):
    """Stream a stored image to an authorized user."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [ImageFileRenderer]

    def finalize_response(self, request, response, *args, **kwargs):

        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )

        if isinstance(response, Response) and response.status_code >= 400:

            json_renderer = JSONRenderer()

            response.accepted_renderer = json_renderer
            response.accepted_media_type = json_renderer.media_type
            response.renderer_context["response"] = response

        return response

    @extend_schema(responses={(200, "image/*"): bytes})
    def get(self, request, image_id):

        # Check image access permission
        image = get_object_or_404(
            Image.objects.filter(
                Q(dataset__created_by=request.user)
                | Q(job__assignee=request.user)
            ).select_related(
                "dataset",
                "task",
                "job",
            ),
            pk=image_id,
        )

        # Check if the image has a stored file path
        if not image.relative_path:
            raise Http404("Image file was not found.")

        # Open the image file
        try:
            image_file = default_storage.open(
                image.relative_path,
                "rb",
            )

        except (FileNotFoundError, OSError) as error:
            raise Http404(
                "Image file was not found."
            ) from error

        # Detect image content type
        content_type = (
            mimetypes.guess_type(image.relative_path)[0]
            or mimetypes.guess_type(image.original_filename)[0]
            or "application/octet-stream"
        )

        # Return the image to frontend
        return FileResponse(
            image_file,
            content_type=content_type,
            filename=image.original_filename,
            as_attachment=False,
        )
