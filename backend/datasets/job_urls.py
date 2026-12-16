from django.urls import path

from imports.task_views import JobDatasetExportView

from .job_views import (
    GroundTruthImageDetailView,
    GroundTruthImagesView,
    GroundTruthValidationView,
    ImageDetailView,
    ImageFileView,
    JobAnnotationsImportView,
    JobDetailView,
    JobExportView,
    JobListCreateView,
)

job_urlpatterns = [
    path("", JobListCreateView.as_view(), name="job-list"),

    path("<uuid:job_id>/", JobDetailView.as_view(), name="job-detail"),

    path("<uuid:job_id>/ground-truth/images/", GroundTruthImagesView.as_view(), name="gt-job-images"),

    path(
        "<uuid:job_id>/ground-truth/images/<uuid:image_id>/",
        GroundTruthImageDetailView.as_view(),
        name="gt-job-image-detail",
    ),

    path("<uuid:job_id>/validate/", GroundTruthValidationView.as_view(), name="gt-job-validate"),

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
