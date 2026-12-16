"""Unit and API integration tests for the face_ai Django app."""

from __future__ import annotations

import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from annotations.models import Annotation
from store import objects

from .client import FaceAIUnavailableError
from .models import FaceDetectionRequest

User = get_user_model()


def _make_png_bytes(width: int = 320, height: int = 240) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True)
class FaceAIViewTests(APITestCase):
    """Tests for FaceAIHealthView and ImageFaceDetectView."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username="face_owner",
            email="face-owner@example.com",
            password="Pass-12345",
        )
        self.other = User.objects.create_user(
            username="face_other",
            email="face-other@example.com",
            password="Pass-12345",
        )
        objects.reset()
        self.addCleanup(objects.reset)

    def _create_image(self) -> str:
        self.client.force_authenticate(self.owner)
        task_res = self.client.post(
            "/api/v1/tasks/",
            {"name": "Face AI Task", "description": "Test"},
            format="json",
        )
        self.assertEqual(task_res.status_code, 201)
        task_id = task_res.data["id"]

        upload = SimpleUploadedFile("portrait.png", _make_png_bytes(), content_type="image/png")
        img_res = self.client.post(
            f"/api/v1/tasks/{task_id}/images/",
            {"files": [upload]},
            format="multipart",
        )
        self.assertEqual(img_res.status_code, 201)
        return img_res.data["images"][0]["id"]

    @patch("face_ai.views.check_health")
    def test_health_returns_ok(self, mock_health):
        mock_health.return_value = {"status": "ok", "service": "face-api", "model_loaded": True}
        self.client.force_authenticate(self.owner)
        res = self.client.get("/api/v1/face-ai/health/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["model_loaded"])

    def test_detect_requires_authentication(self):
        image_id = self._create_image()
        self.client.force_authenticate(user=None)
        res = self.client.post(f"/api/v1/images/{image_id}/face-detect/", {}, format="json")
        self.assertIn(res.status_code, (401, 403))

    def test_detect_hides_image_from_other_user(self):
        image_id = self._create_image()
        self.client.force_authenticate(self.other)
        res = self.client.post(f"/api/v1/images/{image_id}/face-detect/", {}, format="json")
        self.assertEqual(res.status_code, 404)

    @patch("face_ai.views.detect_faces")
    def test_detect_saves_ai_face_annotations_and_supports_replace(self, mock_detect):
        image_id = self._create_image()
        mock_detect.return_value = [
            {
                "kind": "face",
                "shape_type": "rectangle",
                "points": [[20.0, 30.0], [120.0, 150.0]],
                "bbox": [20.0, 30.0, 100.0, 120.0],
            }
        ]

        res1 = self.client.post(
            f"/api/v1/images/{image_id}/face-detect/",
            {"threshold": 0.5, "mode": "merge"},
            format="json",
        )
        self.assertEqual(res1.status_code, 200, res1.data)
        self.assertEqual(res1.data["faces_detected"], 1)
        self.assertEqual(len(res1.data["annotations"]), 1)

        ann = Annotation.objects.get(image_id=image_id)
        self.assertEqual(ann.kind, "face")
        self.assertEqual(ann.source, "ai")
        self.assertIsNone(ann.transcription)

        req_log = FaceDetectionRequest.objects.get(pk=res1.data["request_id"])
        self.assertEqual(req_log.status, FaceDetectionRequest.Status.FINISHED)
        self.assertEqual(req_log.faces_detected, 1)

        # Replace mode should replace the old face box instead of duplicating it
        res2 = self.client.post(
            f"/api/v1/images/{image_id}/face-detect/",
            {"threshold": 0.6, "mode": "replace"},
            format="json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(Annotation.objects.filter(image_id=image_id, kind="face").count(), 1)

    @patch("face_ai.views.detect_faces", side_effect=FaceAIUnavailableError("offline"))
    def test_detect_returns_503_when_ai_service_down(self, _mock_detect):
        image_id = self._create_image()
        res = self.client.post(f"/api/v1/images/{image_id}/face-detect/", {}, format="json")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.data["error"]["code"], "ai_service_unavailable")

        req_log = FaceDetectionRequest.objects.filter(image_id=image_id).first()
        self.assertIsNotNone(req_log)
        self.assertEqual(req_log.status, FaceDetectionRequest.Status.FAILED)