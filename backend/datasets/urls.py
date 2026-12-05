from django.urls import path

from .views import AnnotationsImportView, DatasetDetailView, DatasetExportView, DatasetListView

urlpatterns = [
    path("", DatasetListView.as_view(), name="dataset-list"),
    path("<uuid:dataset_id>/", DatasetDetailView.as_view(), name="dataset-detail"),
    path("<uuid:dataset_id>/export/", DatasetExportView.as_view(), name="dataset-export"),
    path("<uuid:dataset_id>/annotations/import/", AnnotationsImportView.as_view(),
         name="dataset-annotations-import"),
]
