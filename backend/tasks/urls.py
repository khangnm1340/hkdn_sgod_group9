from django.urls import path

from .views import TaskCreateView,TaskDetailView, TaskImageUploadView

urlpatterns = [
    path("tasks/", TaskCreateView.as_view(), name="task-create"),
    path(
    "tasks/<uuid:pk>/",
    TaskDetailView.as_view(),
    name="task-detail",
),
    path(
        "tasks/<uuid:task_id>/images/",
        TaskImageUploadView.as_view(),
        name="task-image-upload",
    ),
]