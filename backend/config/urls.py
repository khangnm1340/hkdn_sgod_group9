"""Root URL configuration. All application API routes live under /api/v1/."""

from django.contrib import admin
from django.urls import include, path, re_path
from accounts.views import UserSelfView
from allauth.account.views import ConfirmEmailView
from dj_rest_auth.views import PasswordResetConfirmView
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
    path("api/auth/", include("dj_rest_auth.urls")),
    path("api/auth/password/reset/confirm/<uidb64>/<token>/", PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("api/auth/registration/", include("dj_rest_auth.registration.urls")),
    re_path(r"^api/auth/account-confirm-email/(?P<key>[-:\w]+)/$", ConfirmEmailView.as_view(), name="account_confirm_email"),
    path("api/users/self", UserSelfView.as_view(), name="user_self"),
    # Django Admin
    path("admin/", admin.site.urls),

    path("api/v1/", include("organizations.urls")),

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
    path("api/v1/", include("tasks.urls"))    ,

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