from django.urls import path

from .views import TaskImageUploadView

# Mounted at /api/v1/ (config/urls.py). /tasks/ and /tasks/{id}/ themselves are in
# imports/task_urls.py: there is one Task for the whole app (datasets.Dataset).
urlpatterns = [
    path("tasks/<uuid:task_id>/images/", TaskImageUploadView.as_view(), name="task-image-upload"),
]
