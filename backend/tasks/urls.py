from django.urls import path

from .views import (
    JobImageByOrdinalView,
    TaskImageUploadView,
)

urlpatterns = [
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