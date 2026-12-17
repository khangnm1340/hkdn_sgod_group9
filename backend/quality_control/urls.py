from django.urls import path

from .views import TaskJobQualityView

urlpatterns = [
    path("tasks/<uuid:task_id>/reports/", TaskJobQualityView.as_view(),
         name="task-job-quality-reports"),
]
