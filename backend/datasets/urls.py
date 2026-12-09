from django.urls import path

from .views import (
    AnnotationsImportView,
    TaskDetailView,
    TaskExportView,
    TaskListView,
)

urlpatterns = [
    path(
        "",
        TaskListView.as_view(),
        name="task-list"
    ),
    path(
        "<uuid:task_id>/",
        TaskDetailView.as_view(),
        name="task-detail"
    ),
    path(
        "<uuid:task_id>/export/",
        TaskExportView.as_view(),
        name="task-export"
    ),
    path(
        "<uuid:task_id>/annotations/import/",
        AnnotationsImportView.as_view(),
        name="task-annotations-import"
    ),
]