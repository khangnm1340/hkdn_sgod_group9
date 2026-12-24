from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from . import repo, workflow
from .constants import MAX_JOB_QUANTITY
from .job_views import _jobs_json
from .models import Image, ImageQCEvent, JobAssignment, JobMode, JobWorkflowEvent, QCStatus


class AssignSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField(min_value=1)


class TransitionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=workflow.ACTIONS)
    assignee_id = serializers.IntegerField(min_value=1, required=False)
    empty_image_ids = serializers.ListField(
        child=serializers.UUIDField(), max_length=MAX_JOB_QUANTITY, required=False,
    )


class QCDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=(QCStatus.ACCEPTED, QCStatus.REJECTED, QCStatus.RESUBMITTED))
    comment = serializers.CharField(max_length=4000, allow_blank=True, default="")
    annotation_id = serializers.UUIDField(required=False, allow_null=True)


class QCEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImageQCEvent
        fields = ("id", "job_id", "image_id", "status", "comment", "annotation_id", "actor_id", "created_at")


class QCImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = ("id", "original_filename", "order", "qc_status")


class AssignmentEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobAssignment
        fields = ("id", "stage", "assignee_id", "assigned_by_id", "created_at")


class WorkflowEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobWorkflowEvent
        fields = ("id", "action", "stage", "state", "actor_id", "created_at")


class JobHistorySerializer(serializers.Serializer):
    assignments = AssignmentEventSerializer(many=True)
    workflow = WorkflowEventSerializer(many=True)


def _job_for(user_id, job_id):
    found = repo.job_for(user_id, job_id)
    if not found or not found[1].get("organization_id"):
        raise Http404
    return found


class JobAssignView(APIView):
    @extend_schema(request=AssignSerializer, responses={200: dict, 409: None})
    def post(self, request, job_id):
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        workflow.assign_job(job_id, serializer.validated_data["assignee_id"], request.user.id)
        return Response(_jobs_json([_job_for(request.user.id, job_id)], request.user.id)[0])


class JobWorkflowView(APIView):
    @extend_schema(request=TransitionSerializer, responses={200: dict, 409: None})
    def post(self, request, job_id):
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        workflow.transition_job(job_id, data["action"], request.user.id,
                                data.get("assignee_id"), data.get("empty_image_ids", ()))
        return Response(_jobs_json([_job_for(request.user.id, job_id)], request.user.id)[0])


class JobHistoryView(APIView):
    @extend_schema(responses=JobHistorySerializer)
    def get(self, request, job_id):
        _job_for(request.user.id, job_id)
        history = {
            "assignments": JobAssignment.objects.filter(job_id=job_id).order_by("created_at", "pk"),
            "workflow": JobWorkflowEvent.objects.filter(job_id=job_id).order_by("created_at", "pk"),
        }
        return Response(JobHistorySerializer(history).data)


class JobQCListView(APIView):
    @extend_schema(
        parameters=[OpenApiParameter("status", str, enum=QCStatus.values)],
        responses=QCImageSerializer(many=True),
    )
    def get(self, request, job_id):
        job, _ = _job_for(request.user.id, job_id)
        if job["mode"] == JobMode.AI_LABEL:
            raise workflow.WorkflowConflict("AI Label jobs do not use manual QC.")
        images = Image.objects.filter(job_id=job_id).order_by("order", "pk")
        status = request.query_params.get("status")
        if status is not None:
            status = serializers.ChoiceField(choices=QCStatus.values).run_validation(status)
            images = images.filter(qc_status=status)
        return Response(QCImageSerializer(images, many=True).data)


class JobQCImageView(APIView):
    @extend_schema(responses=QCEventSerializer(many=True))
    def get(self, request, job_id, image_id):
        job, _ = _job_for(request.user.id, job_id)
        if job["mode"] == JobMode.AI_LABEL:
            raise workflow.WorkflowConflict("AI Label jobs do not use manual QC.")
        if not Image.objects.filter(pk=image_id, job_id=job_id).exists():
            raise Http404
        events = ImageQCEvent.objects.filter(job_id=job_id, image_id=image_id).order_by("created_at", "pk")
        return Response(QCEventSerializer(events, many=True).data)

    @extend_schema(request=QCDecisionSerializer, responses={201: QCEventSerializer, 409: None})
    def post(self, request, job_id, image_id):
        serializer = QCDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = workflow.review_image(job_id, image_id, request.user.id, **serializer.validated_data)
        return Response(QCEventSerializer(event).data, status=201)
