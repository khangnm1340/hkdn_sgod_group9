from django.urls import path

from datasets.job_views import JobSplitView, TaskAutoLabelView

from .views import (
    JobImageByOrdinalView,
    TaskImageUploadView,
)

urlpatterns = [
    path("tasks/<uuid:task_id>/jobs/split/", JobSplitView.as_view(), name="task-job-split"),
    path("tasks/<uuid:task_id>/auto-label/", TaskAutoLabelView.as_view(), name="task-auto-label"),
    path(
        "tasks/<uuid:task_id>/images/",
        TaskImageUploadView.as_view(),
        name="task-images",
    ),

    path(
        "jobs/<uuid:job_id>/images/<int:ordinal>/",
        JobImageByOrdinalView.as_view(),
        name="job-image-by-ordinal",
    ),
]
