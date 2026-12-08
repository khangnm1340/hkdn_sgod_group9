from django.urls import path

from .views import FormatsView, TaskDatasetExportView, TaskDatasetImportView, TaskFromDatasetView

urlpatterns = [
    path("imports/formats/", FormatsView.as_view(), name="import-formats"),
    path("imports/", TaskFromDatasetView.as_view(), name="task-from-dataset"),
    path("tasks/<uuid:task_id>/dataset/import/", TaskDatasetImportView.as_view(), name="task-dataset-import"),
    path("tasks/<uuid:task_id>/dataset/export/", TaskDatasetExportView.as_view(), name="task-dataset-export"),
]
