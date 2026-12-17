from django.db import transaction
from django.http import Http404

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from drf_spectacular.utils import extend_schema

from datasets import repo

from .data_access import QualityNotReady, load_task_data
from .models import QualityReport, QualitySettings
from .serializers import (
    QualityReportSerializer,
    QualitySettingsSerializer,
)
from .services import evaluate_job


class TaskQualityBaseView(APIView):

    permission_classes = [IsAuthenticated]

    def _authorize(self, request, task_id):

        if repo.task_for(
            request.user.id, str(task_id)
        ) is None:
            raise Http404


def get_target_metric(task_id):

    target_metric = QualitySettings.objects.filter(
        task_id=task_id
    ).values_list(
        "target_metric", flat=True
    ).first()

    return (
        target_metric
        or QualitySettings.TargetMetric.ACCURACY
    )


class TaskQualitySettingsView(TaskQualityBaseView):

    @extend_schema(responses=QualitySettingsSerializer)
    def get(self, request, task_id):

        self._authorize(request, task_id)

        return Response({
            "target_metric": get_target_metric(task_id)
        })


    @extend_schema(
        request=QualitySettingsSerializer,
        responses=QualitySettingsSerializer
    )
    def patch(self, request, task_id):

        self._authorize(request, task_id)

        serializer = QualitySettingsSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        settings, _ = QualitySettings.objects.update_or_create(
            task_id=task_id,
            defaults={
                "target_metric":
                    serializer.validated_data["target_metric"]
            }
        )

        return Response(
            QualitySettingsSerializer(settings).data
        )


class TaskJobQualityView(TaskQualityBaseView):

    def _reports_response(self, task_id, rows):

        target_metric = get_target_metric(task_id)

        serializer = QualityReportSerializer(
            rows,
            many=True,
            context={
                "target_metric": target_metric
            }
        )

        return Response({
            "task_id": str(task_id),
            "target_metric": target_metric,
            "reports": serializer.data,
            "snapshot": True,
        })


    def get(self, request, task_id):

        self._authorize(request, task_id)

        rows = QualityReport.objects.filter(
            job__task_id=task_id
        ).order_by("job__seq")

        return self._reports_response(task_id, rows)


    def post(self, request, task_id):

        self._authorize(request, task_id)

        try:
            data = load_task_data(task_id)

            calculated = []

            for job in data["jobs"]:

                result = evaluate_job(
                    job["job_id"],
                    job["total_images"],
                    job["samples"]
                )

                result.update({
                    "job_seq": job["job_seq"],
                    "job_status": job["job_status"],
                    "ground_truth_job_id":
                        data["ground_truth_job_id"],
                })

                calculated.append(result)

        except QualityNotReady as exc:

            return Response(
                {
                    "code": "quality_not_ready",
                    "message": str(exc)
                },
                status=status.HTTP_409_CONFLICT
            )

        except ValueError as exc:

            return Response(
                {
                    "code": "invalid_annotation_geometry",
                    "message": str(exc)
                },
                status=status.HTTP_409_CONFLICT
            )

        with transaction.atomic():

            rows = [
                QualityReport.objects.update_or_create(
                    job_id=result["job_id"],
                    defaults={"results": result}
                )[0]

                for result in calculated
            ]

        return self._reports_response(task_id, rows)