"""Root URL configuration. All application API routes live under /api/v1/."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)

from datasets.job_urls import (
    image_urlpatterns,
    job_urlpatterns
    
)

from datasets.views import (
    AnnotationsImportView,
    TaskExportView,
)

from imports.task_urls import (
    request_urlpatterns,
    server_urlpatterns,
    task_urlpatterns,
    upload_urlpatterns,
)


urlpatterns = [
    # Django Admin
    path("admin/", admin.site.urls),

    # Annotation
    path("api/v1/", include("annotations.urls")),

    # Task
    path("api/v1/tasks/", include(task_urlpatterns)),

    # Task export
    path(
        "api/v1/tasks/<uuid:task_id>/export/",
        TaskExportView.as_view(),
        name="task-export",
    ),

    # Task annotation import
    path(
        "api/v1/tasks/<uuid:task_id>/annotations/import/",
        AnnotationsImportView.as_view(),
        name="task-annotations-import",
    ),

    # Job
    path("api/v1/jobs/", include(job_urlpatterns)),

    # Image
    path("api/v1/images/", include(image_urlpatterns)),


    # Background Request
    path("api/v1/requests/", include(request_urlpatterns)),

    # Chunked Upload
    path("api/v1/uploads/", include(upload_urlpatterns)),

    # Server information and formats
    path("api/v1/server/", include(server_urlpatterns)),

    # Upload Local Image, Next, Previous, Jump
    path("api/v1/", include("tasks.urls")),

    # Nuclio AI Lambda API
    path("api/lambda/", include("lambda_ai.urls")),

    # Native Functions API
    path("api/functions/", include("functions.urls")),

    # OpenAPI Schema
    path(
        "api/schema/",
        SpectacularAPIView.as_view(),
        name="schema",
    ),

    # Swagger
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]