"""CVAT-style flow: POST /projects/ -> POST dataset/import -> GET /requests/{id} -> export -> download.

REQUESTS_SYNC=True (conftest) runs the background work inline, so a request
is already finished or failed when the 202 response returns.
"""

import io
import json
import zipfile
from urllib.parse import quote

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from datasets import repo
from datasets.constants import Role

from .tests import make_zip, png_bytes

FACE = [{"name": "face", "shape": "rectangle", "color": "#2563eb"}]


def face_zip():
    return make_zip({"images/a.png": png_bytes(100, 80)}, {
        "format": "annotation-platform", "version": 1,
        "images": [{"file_name": "images/a.png", "width": 100, "height": 80}],
        "annotations": [{"image_file_name": "images/a.png", "kind": "face", "bbox": [1, 2, 30, 20]}],
    })


class ProjectDatasetFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def create_project(self, labels=FACE, name="Faces"):
        return self.client.post(reverse("project-list"), {"name": name, "labels": labels}, format="json")

    def upload(self, pid, data, fmt="Label Space 1.0"):
        f = io.BytesIO(data)
        f.name = "data.zip"
        return self.client.post(f"{reverse('project-dataset-import', args=[pid])}?format={quote(fmt)}",
                                {"file": f}, format="multipart")

    def status(self, rq_id):
        return self.client.get(reverse("request-detail", args=[rq_id])).json()

    def test_formats(self):
        body = self.client.get(reverse("annotation-formats")).json()
        self.assertEqual([f["name"] for f in body["importers"]],
                         ["auto", "Label Space 1.0", "COCO 1.0", "CVAT 1.1", "YOLO 1.1", "Pascal VOC 1.1",
                          "ICDAR Localization 1.0", "WiderFace 1.0"])

    def test_create_validates_labels(self):
        self.assertEqual(self.create_project(labels=[{"name": ""}]).status_code, 400)
        self.assertEqual(self.create_project(name="").status_code, 400)
        r = self.create_project()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["labels"][0]["name"], "face")
        self.assertEqual(r.json()["image_count"], 0)
        self.assertEqual(r.json()["created_by_user"]["email"], "owner@example.com")  # người tạo project
        # like CVAT, labels are optional; the first import brings them
        r = self.create_project(labels=[], name="No labels")
        self.assertEqual((r.status_code, r.json()["labels"]), (201, []))
        st = self.status(self.upload(r.json()["id"], face_zip()).json()["rq_id"])
        self.assertEqual(st["status"], "finished", st)
        labels = self.client.get(reverse("project-detail", args=[r.json()["id"]])).json()["labels"]
        self.assertEqual([lbl["name"] for lbl in labels], ["face"])

    def test_import_then_export_roundtrip(self):
        pid = self.create_project().json()["id"]
        r = self.upload(pid, face_zip())
        self.assertEqual(r.status_code, 202)
        st = self.status(r.json()["rq_id"])
        self.assertEqual(st["status"], "finished", st)
        self.assertEqual(st["result_id"], pid)
        self.assertEqual(self.client.get(reverse("project-detail", args=[pid])).json()["image_count"], 1)

        r = self.client.post(f"{reverse('project-dataset-export', args=[pid])}?format=COCO%201.0&save_images=true")
        self.assertEqual(r.status_code, 202)
        st = self.status(r.json()["rq_id"])
        self.assertEqual(st["status"], "finished", st)
        dl = self.client.get(st["result_url"])
        self.assertEqual(dl.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b"".join(dl.streaming_content))) as zf:
            coco = json.loads(zf.read("annotations/instances_default.json"))
        self.assertEqual(coco["annotations"][0]["bbox"], [1, 2, 30, 20])

    def test_unknown_label_fails_without_writing(self):
        pid = self.create_project(labels=[{"name": "ocr", "shape": "any", "color": "#000000"}]).json()["id"]
        st = self.status(self.upload(pid, face_zip()).json()["rq_id"])
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["report"]["errors"][0]["code"], "unknown_label")
        self.assertEqual(self.client.get(reverse("project-detail", args=[pid])).json()["image_count"], 0)

    def test_bad_format_and_permissions(self):
        pid = self.create_project().json()["id"]
        self.assertEqual(self.upload(pid, face_zip(), fmt="Datumaro 1.0").status_code, 405)
        reviewer = User.objects.create_user("rev@example.com", "pw-12345-x")
        repo.add_member(pid, reviewer.id, Role.REVIEWER, self.user.id)
        self.client.force_authenticate(reviewer)
        self.assertEqual(self.upload(pid, face_zip()).status_code, 403)
        stranger = User.objects.create_user("x@example.com", "pw-12345-x")
        self.client.force_authenticate(stranger)
        self.assertEqual(self.client.post(reverse("project-dataset-export", args=[pid])).status_code, 404)

    def test_requests_are_private(self):
        pid = self.create_project().json()["id"]
        rq_id = self.upload(pid, face_zip()).json()["rq_id"]
        other = User.objects.create_user("o@example.com", "pw-12345-x")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(reverse("request-detail", args=[rq_id])).status_code, 404)



class ProjectDeleteTests(TestCase):
    """DELETE /projects/{id}/ removes the project, its images, labels and requests."""

    setUp = ProjectDatasetFlowTests.setUp
    create_project = ProjectDatasetFlowTests.create_project
    upload = ProjectDatasetFlowTests.upload
    status = ProjectDatasetFlowTests.status

    def test_owner_deletes_project(self):
        pid = self.create_project().json()["id"]
        rq = self.upload(pid, face_zip()).json()["rq_id"]
        self.assertEqual(self.status(rq)["status"], "finished")
        r = self.client.delete(reverse("project-detail", args=[pid]))
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.client.get(reverse("project-detail", args=[pid])).status_code, 404)
        self.assertEqual(self.client.get(reverse("request-list")).json()["results"], [])

    def test_only_owner_can_delete(self):
        pid = self.create_project().json()["id"]
        other = User.objects.create_user("x@example.com", "pw-12345-x")
        repo.add_member(pid, other.id, Role.ANNOTATOR, self.user.id)
        c = APIClient()
        c.force_authenticate(other)
        self.assertEqual(c.delete(reverse("project-detail", args=[pid])).status_code, 403)
        self.assertEqual(self.client.get(reverse("project-detail", args=[pid])).status_code, 200)
