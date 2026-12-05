"""Root URL configuration. All API routes are versioned under /api/v1/."""

from django.contrib import admin
from django.urls import include, path

from datasets.job_urls import image_urlpatterns, job_urlpatterns, user_urlpatterns
from imports.project_urls import project_urlpatterns, request_urlpatterns, server_urlpatterns, upload_urlpatterns

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/datasets/", include("datasets.urls")),
    path("api/v1/imports/", include("imports.urls")),
    path("api/v1/jobs/", include(job_urlpatterns)),
    path("api/v1/images/", include(image_urlpatterns)),
    path("api/v1/users/", include(user_urlpatterns)),
    # CVAT-style project dataset import / export with background requests
    path("api/v1/projects/", include(project_urlpatterns)),
    path("api/v1/requests/", include(request_urlpatterns)),
    # chunked (resumable) uploads of big dataset files, like CVAT's TUS uploads
    path("api/v1/uploads/", include(upload_urlpatterns)),
    path("api/v1/server/", include(server_urlpatterns)),
]
