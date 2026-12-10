"""Chunked (TUS-style) uploads: create -> PATCH chunks (with resume) -> import with upload_id."""

import base64

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from datasets import repo
from store import objects
from store.objects import get_store

from .models import BackgroundRequest, Upload
from .test_task_dataset import face_zip
from .tests import png_bytes

OCTET = "application/offset+octet-stream"


def meta(name: str) -> str:
    return "filename " + base64.b64encode(name.encode("utf-8")).decode("ascii")


@override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True)
class ChunkedUploadTests(TestCase):
    def setUp(self):
        objects.reset()
        self.addCleanup(objects.reset)
        self.user = User.objects.create_user(username="owner", email="owner@example.com", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        r = self.client.post(reverse("task-list"), {"name": "Faces"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.pid = r.json()["id"]

    def create(self, length, name="data.zip", pid=None):
        return self.client.post(reverse("task-dataset-upload", args=[pid or self.pid]),
                                HTTP_TUS_RESUMABLE="1.0.0", HTTP_UPLOAD_LENGTH=str(length),
                                HTTP_UPLOAD_METADATA=meta(name))

    def patch(self, upload_id, offset, data):
        return self.client.patch(reverse("upload-detail", args=[upload_id]), data=data, content_type=OCTET,
                                 HTTP_TUS_RESUMABLE="1.0.0", HTTP_UPLOAD_OFFSET=str(offset))

    def send(self, data, name="data.zip", chunk=7):
        r = self.create(len(data), name)
        self.assertEqual(r.status_code, 201, r.content)
        uid = r.json()["id"]
        self.assertEqual(r["Location"], f"/api/v1/uploads/{uid}/")
        for off in range(0, len(data), chunk):
            p = self.patch(uid, off, data[off:off + chunk])
            self.assertEqual(p.status_code, 204, p.content)
            self.assertEqual(int(p["Upload-Offset"]), min(off + chunk, len(data)))
        return uid

    def start_import(self, uid, fmt="auto"):
        return self.client.post(f"{reverse('task-dataset-import', args=[self.pid])}?format={fmt}&upload_id={uid}")

    def test_upload_in_chunks_then_import(self):
        data = face_zip()
        uid = self.send(data, chunk=100)
        self.assertEqual(self.client.get(reverse("upload-detail", args=[uid])).json()["offset"], len(data))
        r = self.start_import(uid)
        self.assertEqual(r.status_code, 202, r.content)
        st = self.client.get(reverse("request-detail", args=[r.json()["rq_id"]])).json()
        self.assertEqual(st["status"], "finished", st)
        self.assertEqual(repo.count_images(self.pid), 1)
        # the upload row is gone and the staged file was deleted after the import
        self.assertFalse(Upload.objects.exists())
        self.assertEqual(get_store().keys("raw-images/staging/"), [])

    def test_resume_after_offset_mismatch(self):
        data = face_zip()
        uid = self.create(len(data)).json()["id"]
        self.assertEqual(self.patch(uid, 0, data[:50]).status_code, 204)
        # the client thinks nothing arrived: 409 tells it the real offset
        r = self.patch(uid, 0, data[:50])
        self.assertEqual(r.status_code, 409)
        self.assertEqual(int(r["Upload-Offset"]), 50)
        head = self.client.head(reverse("upload-detail", args=[uid]))
        self.assertEqual((head.status_code, head["Upload-Offset"], head["Upload-Length"]), (200, "50", str(len(data))))
        self.assertEqual(self.patch(uid, 50, data[50:]).status_code, 204)
        self.assertEqual(self.start_import(uid).status_code, 202)

    def test_import_refuses_incomplete_upload(self):
        data = face_zip()
        uid = self.create(len(data)).json()["id"]
        self.patch(uid, 0, data[:10])
        r = self.start_import(uid)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "upload_incomplete"))

    def test_chunk_past_length_is_refused(self):
        uid = self.create(5).json()["id"]
        self.assertEqual(self.patch(uid, 0, b"0123456789").status_code, 400)

    def test_wrong_content_type(self):
        uid = self.create(5).json()["id"]
        r = self.client.patch(reverse("upload-detail", args=[uid]), data=b"abc", content_type="application/json",
                              HTTP_UPLOAD_OFFSET="0")
        self.assertEqual(r.status_code, 415)

    @override_settings(IMPORT_MAX_ZIP_BYTES=100)
    def test_limit_is_checked_before_any_byte(self):
        r = self.create(101)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (413, "archive_too_large"))

    def test_only_zip_or_image(self):
        self.assertEqual(self.create(10, name="notes.txt").status_code, 400)

    def test_single_image_upload(self):
        uid = self.send(png_bytes(40, 30), name="a.png", chunk=64)
        r = self.start_import(uid)
        self.assertEqual(r.status_code, 202, r.content)
        st = self.client.get(reverse("request-detail", args=[r.json()["rq_id"]])).json()
        self.assertEqual(st["status"], "finished", st)
        self.assertEqual(repo.count_images(self.pid), 1)

    def test_other_user_cannot_touch_upload(self):
        uid = self.create(10).json()["id"]
        other = APIClient()
        other.force_authenticate(User.objects.create_user(username="x", email="x@example.com", password="pw-12345-x"))
        self.assertEqual(other.get(reverse("upload-detail", args=[uid])).status_code, 404)
        r = other.patch(reverse("upload-detail", args=[uid]), data=b"1", content_type=OCTET, HTTP_UPLOAD_OFFSET="0")
        self.assertEqual(r.status_code, 404)

    def test_unassigned_account_cannot_start_task_upload(self):
        c = APIClient()
        outsider = User.objects.create_user(username="stranger", email="stranger@example.com", password="pw-12345-x")
        c.force_authenticate(outsider)
        r = c.post(reverse("task-dataset-upload", args=[self.pid]), HTTP_UPLOAD_LENGTH="10",
                   HTTP_UPLOAD_METADATA=meta("a.zip"))
        self.assertEqual(r.status_code, 404)

    def test_cancel_and_task_delete_remove_files(self):
        uid = self.create(10).json()["id"]
        self.patch(uid, 0, b"12345")
        self.assertEqual(self.client.delete(reverse("upload-detail", args=[uid])).status_code, 204)
        self.assertEqual(get_store().keys("raw-images/staging/uploads/"), [])
        uid = self.create(10).json()["id"]
        self.patch(uid, 0, b"12345")
        self.assertEqual(self.client.delete(reverse("task-detail", args=[self.pid])).status_code, 204)
        self.assertEqual(get_store().keys("raw-images/staging/uploads/"), [])
        self.assertFalse(Upload.objects.exists())


class StaleRequestTests(TestCase):
    @override_settings(REQUESTS_TIMEOUT_HOURS=0)
    def test_request_running_too_long_fails(self):
        user = User.objects.create_user(username="owner", email="owner@example.com", password="pw-12345-x")
        client = APIClient()
        client.force_authenticate(user)
        pid = client.post(reverse("task-list"), {"name": "P"}, format="json").json()["id"]
        from datetime import timedelta

        from store.db import now
        r = BackgroundRequest.objects.create(owner=user, status="started", op_type="import:dataset", task_id=pid,
                                             format="auto", created_date=now() - timedelta(minutes=1),
                                             expiry_date=now() + timedelta(hours=1))
        st = client.get(reverse("request-detail", args=[r.id])).json()
        self.assertEqual(st["status"], "failed")
        self.assertIn("Quá thời gian", st["message"])
