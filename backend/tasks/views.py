import mimetypes

from django.core.files.storage import default_storage
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from annotations.serializers import AnnotationSerializer
from datasets.models import Image

from .models import Task
from .serializers import ImageReadSerializer, TaskImageFrameResponseSerializer


class ImageFileRenderer(BaseRenderer):
    media_type = "image/*"
    format = "image"
    charset = None

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


def build_image_frame(request, task, images, ordinal):
    image = get_object_or_404(images, ordinal=ordinal)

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
    annotations = image.annotations.order_by("created_at")

    return Response({
        "task_id": task.pk,
        "ordinal": image.ordinal,
        "total_images": images.count(),
        "previous_ordinal": previous_ordinal,
        "next_ordinal": next_ordinal,
        "image": ImageReadSerializer(
            image,
            context={"request": request},
        ).data,
        "annotations": AnnotationSerializer(annotations, many=True).data,
    })


class TaskImageByOrdinalView(APIView):
    """Navigate task images by ordinal for next, previous, or direct jump."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: TaskImageFrameResponseSerializer})
    def get(self, request, task_id, ordinal):
        task = get_object_or_404(Task, pk=task_id, owner=request.user)
        return build_image_frame(
            request=request,
            task=task,
            images=task.images.all(),
            ordinal=ordinal,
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
