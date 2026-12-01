from django.urls import path

from .views import ImportConfirmView, ImportDetailView, ImportValidateView

urlpatterns = [
    path("validate/", ImportValidateView.as_view(), name="import-validate"),
    path("<uuid:import_id>/", ImportDetailView.as_view(), name="import-detail"),
    path("<uuid:import_id>/confirm/", ImportConfirmView.as_view(), name="import-confirm"),
]
