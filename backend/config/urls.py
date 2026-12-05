"""Root URL configuration. All API routes are versioned under /api/v1/."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from datasets.job_urls import image_urlpatterns, job_urlpatterns, user_urlpatterns
from imports.task_urls import (
    request_urlpatterns,
    server_urlpatterns,
    task_urlpatterns,
    upload_urlpatterns,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/datasets/", include("datasets.urls")),
    path("api/v1/imports/", include("imports.urls")),
    path("api/v1/jobs/", include(job_urlpatterns)),
    path("api/v1/images/", include(image_urlpatterns)),
    path("api/v1/users/", include(user_urlpatterns)),
    # CVAT-style task dataset import / export with background requests
    path("api/v1/tasks/", include(task_urlpatterns)),
    path("api/v1/requests/", include(request_urlpatterns)),
    # chunked (resumable) uploads of big dataset files, like CVAT's TUS uploads
    path("api/v1/uploads/", include(upload_urlpatterns)),
    path("api/v1/server/", include(server_urlpatterns)),
    # /api/v1/tasks/{id}/images/: upload / list local images of a task (tasks app)
    path("api/v1/", include("tasks.urls")),
    # Swagger UI and the OpenAPI schema
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
