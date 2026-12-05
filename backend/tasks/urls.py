from django.urls import path

from .views import ImageFileView, TaskImageByOrdinalView

urlpatterns = [
    path(
        "tasks/<uuid:task_id>/images/<int:ordinal>/",
        TaskImageByOrdinalView.as_view(),
        name="task-image-by-ordinal",
    ),
    path(
        "images/<uuid:image_id>/file/",
        ImageFileView.as_view(),
        name="task-image-file",
    ),
]
