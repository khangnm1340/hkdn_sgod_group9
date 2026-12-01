from django.urls import path

from .views import (
    ImageFileView,
    TaskCreateView,
    TaskDetailView,
    TaskImageByOrdinalView,
    TaskImageUploadView,
)

urlpatterns = [
    path("tasks/", TaskCreateView.as_view(), name="task-create"),
    path(
        "tasks/<uuid:pk>/",
        TaskDetailView.as_view(),
        name="task-detail",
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
