from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets import repo

from .data_access import QualityNotReady, load_task_data
from .models import QualityReport
from .serializers import QualityReportSerializer
from .services import evaluate_job


class TaskJobQualityView(APIView):
    """GET stored Job reports; POST evaluates and replaces them, no Task score."""

    permission_classes = [IsAuthenticated]

    def _authorize(self, request, task_id):
        # ZIP version: tasks are scoped to their creator. Replace with an explicit
        # review/quality-report permission when Organization is integrated.
        if repo.task_for(request.user.id, str(task_id)) is None:
            raise Http404

    def get(self, request, task_id):
        self._authorize(request, task_id)
        rows = QualityReport.objects.filter(job__task_id=task_id).order_by("job__seq")
        return Response({
            "task_id": str(task_id),
            "reports": QualityReportSerializer(rows, many=True).data,
            "snapshot": True,
        })

    def post(self, request, task_id):
        self._authorize(request, task_id)
        try:
            data = load_task_data(task_id)
            calculated = []
            for job in data["jobs"]:
                result = evaluate_job(job["job_id"], job["total_images"], job["samples"])
                result.update({
                    "job_seq": job["job_seq"],
                    "job_status": job["job_status"],
                    "ground_truth_job_id": data["ground_truth_job_id"],
                })
                calculated.append(result)
        except QualityNotReady as exc:
            return Response({"code": "quality_not_ready", "message": str(exc)},
                            status=status.HTTP_409_CONFLICT)
        except ValueError as exc:
            return Response({"code": "invalid_annotation_geometry",
                             "message": str(exc)}, status=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            rows = [
                QualityReport.objects.update_or_create(
                    job_id=result["job_id"], defaults={"results": result}
                )[0]
                for result in calculated
            ]
        return Response({
            "task_id": str(task_id),
            "reports": QualityReportSerializer(rows, many=True).data,
            "snapshot": True,
        })
