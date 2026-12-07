from django.urls import path

from .views import TaskImageByOrdinalView, TaskImageUploadView

urlpatterns = [
    path("tasks/<uuid:task_id>/images/", TaskImageUploadView.as_view(), name="task-images"),
    path("tasks/<uuid:task_id>/images/<int:ordinal>/", TaskImageByOrdinalView.as_view(), name="task-image-by-ordinal"),
]
