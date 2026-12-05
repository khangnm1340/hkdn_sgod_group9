
from django.urls import path

from .views import (
    ImageFileView,
    JobAnnotationListView,
    JobDetailView,
    JobImageListView,
    JobImageByOrdinalView,
    TaskCreateView,
    TaskDetailView,
    TaskImageByOrdinalView,
    TaskImageUploadView,
    TaskJobListCreateView,
)


urlpatterns = [

    path(
        "tasks/",
        TaskCreateView.as_view(),
        name="task-create",
    ),

    path(
        "tasks/<uuid:pk>/",
        TaskDetailView.as_view(),
        name="task-detail",
    ),

    path(
        "tasks/<uuid:task_id>/jobs/",
        TaskJobListCreateView.as_view(),
        name="task-job-list-create",
    ),

    path(
        "jobs/<uuid:job_id>/",
        JobDetailView.as_view(),
        name="job-detail",
    ),

    path(
        "jobs/<uuid:job_id>/images/",
        JobImageListView.as_view(),
        name="job-image-list",
    ),

    path(
        "jobs/<uuid:job_id>/images/<int:ordinal>/",
        JobImageByOrdinalView.as_view(),
        name="job-image-by-ordinal",
    ),

    path(
        "jobs/<uuid:job_id>/annotations/",
        JobAnnotationListView.as_view(),
        name="job-annotation-list",
    ),

    path(
        "tasks/<uuid:task_id>/images/<int:ordinal>/",
        TaskImageByOrdinalView.as_view(),
        name="task-image-by-ordinal",
    ),

    path(
        "tasks/<uuid:task_id>/images/",
        TaskImageUploadView.as_view(),
        name="task-image-upload",
    ),

    path(
        "images/<uuid:image_id>/file/",
        ImageFileView.as_view(),
        name="task-image-file",
    ),

]
