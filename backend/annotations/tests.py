from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from datasets.models import Dataset, Image
from .models import Annotation

class AnnotationMVPAPITests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(email="owner@example.com", password="test-password")
        self.other = User.objects.create_user(email="other@example.com", password="test-password")
        self.dataset = Dataset.objects.create(name="Demo", created_by=self.owner)
        self.image = Image.objects.create(dataset=self.dataset, original_filename="sample.png", width=640, height=480, mime_type="image/png", size_bytes=1000, uploaded_by=self.owner)
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
    def create_annotation(self, user=None, kind="ocr"):
        self.client.force_authenticate(user=user or self.owner)
        payload = {"kind": kind, "geometry": {"x1": 10, "y1": 20, "x2": 100, "y2": 80}}
        if kind == "ocr": payload["transcription"] = "Hello"
        return self.client.post(f"/api/v1/images/{self.image.id}/annotations/", payload, format="json")
    def test_owner_can_save_annotation(self):
        response = self.create_annotation()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Annotation.objects.count(), 1)
        self.assertEqual(response.data["version"], 1)
    def test_owner_can_edit_ocr_and_increment_version(self):
        created = self.create_annotation()
        response = self.client.patch(f"/api/v1/annotations/{created.data['id']}/", {"version": 1, "transcription": "Hello world"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["transcription"], "Hello world")
        self.assertEqual(response.data["version"], 2)
    def test_stale_version_returns_conflict(self):
        created = self.create_annotation()
        response = self.client.patch(f"/api/v1/annotations/{created.data['id']}/", {"version": 99, "transcription": "Overwrite"}, format="json")
        self.assertEqual(response.status_code, 409)
    def test_owner_can_delete_selected_annotation(self):
        created = self.create_annotation()
        response = self.client.delete(f"/api/v1/annotations/{created.data['id']}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Annotation.objects.exists())
    def test_non_owner_cannot_create_or_read(self):
        response = self.create_annotation(user=self.other)
        self.assertEqual(response.status_code, 404)
        self.client.force_authenticate(user=self.other)
        response = self.client.get(f"/api/v1/images/{self.image.id}/annotations/")
        self.assertEqual(response.status_code, 404)
    def test_non_owner_cannot_edit_or_delete(self):
        created = self.create_annotation()
        aid = created.data["id"]
        self.client.force_authenticate(user=self.other)
        edit = self.client.patch(f"/api/v1/annotations/{aid}/", {"version": 1, "transcription": "Changed"}, format="json")
        delete = self.client.delete(f"/api/v1/annotations/{aid}/")
        self.assertEqual(edit.status_code, 404)
        self.assertEqual(delete.status_code, 404)
        self.assertTrue(Annotation.objects.filter(pk=aid).exists())
    def test_geometry_outside_image_is_rejected(self):
        response = self.client.post(f"/api/v1/images/{self.image.id}/annotations/", {"kind": "ocr", "geometry": {"x1": 10, "y1": 20, "x2": 700, "y2": 80}, "transcription": "x"}, format="json")
        self.assertEqual(response.status_code, 400)
    def test_face_annotation_has_null_transcription(self):
        response = self.create_annotation(kind="face")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["transcription"])
