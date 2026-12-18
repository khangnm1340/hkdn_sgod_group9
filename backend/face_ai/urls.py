"""URL routes for the face_ai Django app."""

from django.urls import path

from .views import FaceAIHealthView, ImageFaceDetectView, JobFaceDetectView

urlpatterns = [
    path("face-ai/health/", FaceAIHealthView.as_view(), name="face-ai-health"),
    path(
        "images/<uuid:image_id>/face-detect/",
        ImageFaceDetectView.as_view(),
        name="image-face-detect",
    ),
    path(
        "jobs/<uuid:job_id>/face-detect/",
        JobFaceDetectView.as_view(),
        name="job-face-detect",
    ),
]