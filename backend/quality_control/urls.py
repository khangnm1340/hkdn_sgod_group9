from django.urls import path

from .views import (
    TaskJobQualityView,
    TaskQualitySettingsView,
)


urlpatterns = [

    path(
        "tasks/<uuid:task_id>/reports/",
        TaskJobQualityView.as_view(),
        name="task-job-quality-reports"
    ),

    path(
        "tasks/<uuid:task_id>/settings/",
        TaskQualitySettingsView.as_view(),
        name="task-quality-settings"
    ),

]