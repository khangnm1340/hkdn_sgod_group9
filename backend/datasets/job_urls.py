from django.urls import path

from imports.task_views import JobDatasetExportView

from .job_views import (
    ImageDetailView,
    ImageFileView,
    JobAnnotationsImportView,
    JobDetailView,
    JobExportView,
    JobListCreateView,
)

from .workflow_views import JobAssignView, JobHistoryView, JobQCImageView, JobQCListView, JobWorkflowView

job_urlpatterns = [
    path("<uuid:job_id>/assign/", JobAssignView.as_view(), name="job-assign"),
    path("<uuid:job_id>/workflow/", JobWorkflowView.as_view(), name="job-workflow"),
    path("<uuid:job_id>/history/", JobHistoryView.as_view(), name="job-history"),
    path("<uuid:job_id>/qc/", JobQCListView.as_view(), name="job-qc-list"),
    path("<uuid:job_id>/images/<uuid:image_id>/qc/", JobQCImageView.as_view(), name="job-qc-image"),
    path("", JobListCreateView.as_view(), name="job-list"),

    path("<uuid:job_id>/", JobDetailView.as_view(), name="job-detail"),

    path("<uuid:job_id>/export/", JobExportView.as_view(), name="job-export"),

    # CVAT-style: format + save_images, background request, download via result_url
    path("<uuid:job_id>/dataset/export/", JobDatasetExportView.as_view(), name="job-dataset-export"),

    path("<uuid:job_id>/annotations/import/", JobAnnotationsImportView.as_view(),
         name="job-annotations-import"),
]

image_urlpatterns = [
    path("<uuid:image_id>/", ImageDetailView.as_view(), name="image-detail"),

    path("<uuid:image_id>/file/", ImageFileView.as_view(), name="image-file"),
]