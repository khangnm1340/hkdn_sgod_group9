"""CVAT-style flow: POST /tasks/ -> POST dataset/import -> GET /requests/{id} -> export -> download.

REQUESTS_SYNC=True (conftest) runs the background work inline, so a request
is already finished or failed when the 202 response returns.
"""

import io
import json
import zipfile
from urllib.parse import quote

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from store import objects
from accounts.models import User

from .tests import make_zip, png_bytes


def face_zip():
    return make_zip({"images/a.png": png_bytes(100, 80)}, {
        "format": "annotation-platform", "version": 1,
        "images": [{"file_name": "images/a.png", "width": 100, "height": 80}],
        "annotations": [{"image_file_name": "images/a.png", "kind": "face", "bbox": [1, 2, 30, 20]}],
    })

@override_settings(
    STORAGE_BACKEND="memory",
    REQUESTS_SYNC=True
)
class TaskDatasetFlowTests(TestCase):
    def setUp(self):
        objects.reset()
        self.addCleanup(objects.reset)

        self.user = User.objects.create_user(username="owner", email="owner@example.com", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def create_task(self, name="Faces"):
        return self.client.post(reverse("task-list"), {"name": name}, format="json")

    def upload(self, pid, data, fmt="Label Space 1.0"):
        f = io.BytesIO(data)
        f.name = "data.zip"
        return self.client.post(f"{reverse('task-dataset-import', args=[pid])}?format={quote(fmt)}",
                                {"file": f}, format="multipart")

    def status(self, rq_id):
        return self.client.get(reverse("request-detail", args=[rq_id])).json()

    def test_formats(self):
        body = self.client.get(reverse("annotation-formats")).json()
        self.assertEqual([f["name"] for f in body["importers"]],
                         ["auto", "Label Space 1.0", "COCO 1.0", "CVAT 1.1", "YOLO 1.1", "Pascal VOC 1.1",
                          "ICDAR Localization 1.0", "WiderFace 1.0"])

    def test_create_task_without_labels(self):
        self.assertEqual(self.create_task(name="").status_code, 400)
        response = self.create_task()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["image_count"], 0)
        self.assertEqual(response.json()["created_by_user"]["email"], "owner@example.com")
        self.assertNotIn("labels", response.json())

    def test_import_then_export_roundtrip(self):
        pid = self.create_task().json()["id"]
        r = self.upload(pid, face_zip())
        self.assertEqual(r.status_code, 202)
        st = self.status(r.json()["rq_id"])
        self.assertEqual(st["status"], "finished", st)
        self.assertEqual(st["result_id"], pid)
        self.assertEqual(self.client.get(reverse("task-detail", args=[pid])).json()["image_count"], 1)

        r = self.client.post(f"{reverse('task-dataset-export', args=[pid])}?format=COCO%201.0&save_images=true")
        self.assertEqual(r.status_code, 202)
        st = self.status(r.json()["rq_id"])
        self.assertEqual(st["status"], "finished", st)
        dl = self.client.get(st["result_url"])
        self.assertEqual(dl.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b"".join(dl.streaming_content))) as zf:
            coco = json.loads(zf.read("annotations/instances_default.json"))
        self.assertEqual(coco["annotations"][0]["bbox"], [1, 2, 30, 20])

    def test_bad_format_and_permissions(self):
        pid = self.create_task().json()["id"]
        self.assertEqual(self.upload(pid, face_zip(), fmt="Datumaro 1.0").status_code, 405)
        stranger = User.objects.create_user(username="x", email="x@example.com", password="pw-12345-x")
        self.client.force_authenticate(stranger)
        self.assertEqual(self.upload(pid, face_zip()).status_code, 404)
        self.assertEqual(self.client.post(reverse("task-dataset-export", args=[pid])).status_code, 404)

    def test_requests_are_private(self):
        pid = self.create_task().json()["id"]
        rq_id = self.upload(pid, face_zip()).json()["rq_id"]
        other = User.objects.create_user(username="o", email="o@example.com", password="pw-12345-x")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(reverse("request-detail", args=[rq_id])).status_code, 404)

@override_settings(
    STORAGE_BACKEND="memory",
    REQUESTS_SYNC=True
)

class TaskDeleteTests(TestCase):
    """DELETE /tasks/{id}/ removes the task, its images and requests."""

    setUp = TaskDatasetFlowTests.setUp
    create_task = TaskDatasetFlowTests.create_task
    upload = TaskDatasetFlowTests.upload
    status = TaskDatasetFlowTests.status

    def test_owner_deletes_task(self):
        pid = self.create_task().json()["id"]
        rq = self.upload(pid, face_zip()).json()["rq_id"]
        self.assertEqual(self.status(rq)["status"], "finished")
        r = self.client.delete(reverse("task-detail", args=[pid]))
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.client.get(reverse("task-detail", args=[pid])).status_code, 404)
        self.assertEqual(self.client.get(reverse("request-list")).json()["results"], [])

    def test_only_task_creator_can_delete(self):
        pid = self.create_task().json()["id"]
        other = User.objects.create_user(username="x", email="x@example.com", password="pw-12345-x")
        c = APIClient()
        c.force_authenticate(other)
        self.assertEqual(c.delete(reverse("task-detail", args=[pid])).status_code, 404)
        self.assertEqual(self.client.get(reverse("task-detail", args=[pid])).status_code, 200)
