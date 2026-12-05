"""CVAT-style routes: /tasks/, /requests/, /uploads/, /server/annotation/formats/ (see task_views)."""

from django.urls import path

from .task_views import (
    AboutView,
    FormatsView,
    RequestCancelView,
    RequestDetailView,
    RequestListView,
    TaskDatasetDownloadView,
    TaskDatasetExportView,
    TaskDatasetImportView,
    TaskDetailView,
    TaskListCreateView,
)
from .uploads import UploadCreateView, UploadDetailView

task_urlpatterns = [
    path("", TaskListCreateView.as_view(), name="task-list"),
    path("<uuid:task_id>/", TaskDetailView.as_view(), name="task-detail"),
    path("<uuid:task_id>/dataset/uploads/", UploadCreateView.as_view(), name="task-dataset-upload"),
    path("<uuid:task_id>/dataset/import/", TaskDatasetImportView.as_view(), name="task-dataset-import"),
    path("<uuid:task_id>/dataset/export/", TaskDatasetExportView.as_view(), name="task-dataset-export"),
    path("<uuid:task_id>/dataset/download/", TaskDatasetDownloadView.as_view(),
         name="task-dataset-download"),
]
request_urlpatterns = [
    path("", RequestListView.as_view(), name="request-list"),
    path("<uuid:rq_id>/", RequestDetailView.as_view(), name="request-detail"),
    path("<uuid:rq_id>/cancel/", RequestCancelView.as_view(), name="request-cancel"),
]
upload_urlpatterns = [
    path("<uuid:upload_id>/", UploadDetailView.as_view(), name="upload-detail"),
]

server_urlpatterns = [
    path("annotation/formats/", FormatsView.as_view(), name="annotation-formats"),
    path("about/", AboutView.as_view(), name="server-about"),
]
