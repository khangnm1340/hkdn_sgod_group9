from django.urls import path

from .views import (
    AnnotationDetailView,
    ImageAnnotationListCreateView,
    LabelListCreateView,
)

urlpatterns = [
    path("datasets/<uuid:dataset_id>/labels/", LabelListCreateView.as_view(), name="label-list"),
    path(
        "images/<uuid:image_id>/annotations/",
        ImageAnnotationListCreateView.as_view(),
        name="image-annotations",
    ),
    path(
        "annotations/<uuid:annotation_id>/",
        AnnotationDetailView.as_view(),
        name="annotation-detail",
    ),
]