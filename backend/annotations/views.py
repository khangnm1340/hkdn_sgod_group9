from drf_spectacular.utils import extend_schema, OpenApiParameter, inline_serializer
from rest_framework import serializers
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from datasets.models import Image
from .models import Annotation
from .permissions import require_dataset_owner
from .serializers import AnnotationSerializer, CreateAnnotationSerializer, UpdateOCRTextSerializer

def annotation_response(annotation, http_status=status.HTTP_200_OK):
    return Response(AnnotationSerializer(annotation).data, status=http_status)

class ImageAnnotationListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="annotations_list",
        summary="List annotations of an image",
        parameters=[OpenApiParameter("kind", str, enum=["ocr", "face"], required=False)],
        responses=inline_serializer(
            name="AnnotationList",
            fields={
                "count": serializers.IntegerField(),
                "next": serializers.CharField(allow_null=True),
                "previous": serializers.CharField(allow_null=True),
                "results": AnnotationSerializer(many=True),
            },
        ),
    )

    def get(self, request, image_id):
        image = get_object_or_404(Image.objects.select_related("dataset"), pk=image_id)
        require_dataset_owner(request.user, image.dataset)
        queryset = Annotation.objects.filter(image=image).select_related("created_by", "updated_by", "image")
        kind = request.query_params.get("kind")
        if kind in (Annotation.OCR, Annotation.FACE):
            queryset = queryset.filter(kind=kind)
        data = AnnotationSerializer(queryset, many=True).data
        return Response({"count": len(data), "next": None, "previous": None, "results": data})

    @extend_schema(
        summary="Save Annotations to Server",
        request=CreateAnnotationSerializer,
        responses={201: AnnotationSerializer},
    )
    
    def post(self, request, image_id):
        image = get_object_or_404(Image.objects.select_related("dataset"), pk=image_id)
        require_dataset_owner(request.user, image.dataset)
        serializer = CreateAnnotationSerializer(data=request.data, context={"image": image})
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        box = values["geometry"]
        annotation = Annotation.objects.create(
            image=image, kind=values["kind"], x1=box["x1"], y1=box["y1"], x2=box["x2"], y2=box["y2"],
            transcription=values.get("transcription"), created_by=request.user, updated_by=request.user,
        )
        return annotation_response(annotation, status.HTTP_201_CREATED)

class AnnotationDetailView(APIView):
    permission_classes = [IsAuthenticated]
    def get_owned_annotation(self, user, annotation_id, lock=False):
        qs = Annotation.objects.select_related("image", "image__dataset")
        if lock:
            qs = qs.select_for_update()
        obj = get_object_or_404(qs, pk=annotation_id)
        require_dataset_owner(user, obj.image.dataset)
        return obj
    @extend_schema(summary="Get annotation detail", responses=AnnotationSerializer)
    def get(self, request, annotation_id):
        return annotation_response(self.get_owned_annotation(request.user, annotation_id))

    @extend_schema(
        summary="Edit Object Attribute / OCR Text",
        request=UpdateOCRTextSerializer,
        responses={200: AnnotationSerializer},
    )
    
    def patch(self, request, annotation_id):
        # Feature 25: MVP edits OCR text only, not geometry or label definitions.
        with transaction.atomic():
            obj = self.get_owned_annotation(request.user, annotation_id, lock=True)
            serializer = UpdateOCRTextSerializer(data=request.data, context={"annotation": obj})
            serializer.is_valid(raise_exception=True)
            values = serializer.validated_data
            if values["version"] != obj.version:
                return Response({"error": {"code": "stale_version", "message": "Annotation has changed. Reload it before saving."}}, status=status.HTTP_409_CONFLICT)
            obj.transcription = values["transcription"]
            obj.updated_by = request.user
            obj.version += 1
            obj.save(update_fields=["transcription", "updated_by", "version", "updated_at"])
        return annotation_response(obj)
    @extend_schema(summary="Delete Selected Object", responses={204: None})
    def delete(self, request, annotation_id):
        # Feature 28: delete only the selected annotation.
        obj = self.get_owned_annotation(request.user, annotation_id)
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
