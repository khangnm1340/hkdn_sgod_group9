from django.urls import path

from .views import (
    AnnotationDetailView,
    ImageAnnotationListCreateView,
)

urlpatterns = [
    path(
        "images/<uuid:image_id>/annotations/",
        ImageAnnotationListCreateView.as_view(),
        name="image-annotations",
    ),
    path(
        "jobs/<uuid:job_id>/images/<uuid:image_id>/annotations/",
        ImageAnnotationListCreateView.as_view(),
        name="job-image-annotations",
    ),
    path(
        "annotations/<uuid:annotation_id>/",
        AnnotationDetailView.as_view(),
        name="annotation-detail",
    ),
]