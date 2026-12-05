from django.urls import path

from imports.project_views import JobDatasetExportView

from .job_views import (
    ImageAnnotationsView, ImageDetailView, ImageFileView, ImageReviewView,
    JobAnnotationsImportView, JobDetailView, JobExportView, JobImagesView,
    JobListCreateView, UserListView,
)

job_urlpatterns = [
    path("", JobListCreateView.as_view(), name="job-list"),
    path("<uuid:job_id>/", JobDetailView.as_view(), name="job-detail"),
    path("<uuid:job_id>/images/", JobImagesView.as_view(), name="job-images"),
    path("<uuid:job_id>/export/", JobExportView.as_view(), name="job-export"),
    # CVAT-style: format + save_images, background request, download via result_url
    path("<uuid:job_id>/dataset/export/", JobDatasetExportView.as_view(), name="job-dataset-export"),
    path("<uuid:job_id>/annotations/import/", JobAnnotationsImportView.as_view(),
         name="job-annotations-import"),
]

image_urlpatterns = [
    path("<uuid:image_id>/", ImageDetailView.as_view(), name="image-detail"),
    path("<uuid:image_id>/file/", ImageFileView.as_view(), name="image-file"),
    path("<uuid:image_id>/annotations/", ImageAnnotationsView.as_view(), name="image-annotations"),
    path("<uuid:image_id>/review/", ImageReviewView.as_view(), name="image-review"),
]

user_urlpatterns = [
    path("", UserListView.as_view(), name="user-list"),
]
