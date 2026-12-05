"""CVAT-style routes: /tasks/ (the "project" of this app, named Task in the UI), /requests/, /server/annotation/formats/ (see project_views)."""

from django.urls import path

from .uploads import UploadCreateView, UploadDetailView

from .project_views import (
    AboutView, FormatsView, ProjectDatasetDownloadView, ProjectDatasetExportView, ProjectDatasetImportView,
    ProjectDetailView, ProjectListCreateView, RequestCancelView, RequestDetailView, RequestListView,
)

project_urlpatterns = [
    path("", ProjectListCreateView.as_view(), name="task-list"),
    path("<uuid:dataset_id>/", ProjectDetailView.as_view(), name="task-detail"),
    path("<uuid:project_id>/dataset/uploads/", UploadCreateView.as_view(), name="task-dataset-upload"),
    path("<uuid:project_id>/dataset/import/", ProjectDatasetImportView.as_view(), name="task-dataset-import"),
    path("<uuid:project_id>/dataset/export/", ProjectDatasetExportView.as_view(), name="task-dataset-export"),
    path("<uuid:project_id>/dataset/download/", ProjectDatasetDownloadView.as_view(),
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
