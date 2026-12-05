"""/api/v1/tasks/{id}/images/ on the shared task (datasets.Dataset + media)."""

import io

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from datasets import repo
from datasets.constants import Role
from imports.tests import png_bytes


def image_file(name="a.png", w=40, h=30, fmt="PNG"):
    f = io.BytesIO(png_bytes(w, h, fmt))
    f.name = name
    return f


class TaskImageUploadTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        r = self.client.post(reverse("task-list"), {"name": "Docs", "labels": []}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.task = r.json()
        self.url = reverse("task-image-upload", args=[self.task["id"]])

    def test_new_task_is_uploading_then_ready(self):
        self.assertEqual(self.task["status"], "uploading")
        r = self.client.post(self.url, {"files": [image_file("a.png"), image_file("b.jpg", 50, 20, "JPEG")]},
                             format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body["task_status"], "ready")
        self.assertEqual([(i["filename"], i["width"], i["height"], i["ordinal"]) for i in body["images"]],
                         [("a.png", 40, 30, 0), ("b.jpg", 50, 20, 1)])
        self.assertEqual(len(body["images"][0]["checksum"]), 64)
        detail = self.client.get(reverse("task-detail", args=[self.task["id"]])).json()
        self.assertEqual((detail["status"], detail["image_count"]), ("ready", 2))

    def test_list_and_order_continues(self):
        self.client.post(self.url, {"files": [image_file("a.png")]}, format="multipart")
        self.client.post(self.url, {"files": [image_file("b.png")]}, format="multipart")
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([(i["filename"], i["ordinal"]) for i in r.json()], [("a.png", 0), ("b.png", 1)])
        # the images are ordinary task images: jobs, editor and export see them
        self.assertEqual(repo.count_media(self.task["id"], unassigned=True), 2)

    def test_bad_file_stores_nothing(self):
        bad = io.BytesIO(b"not an image")
        bad.name = "x.png"
        r = self.client.post(self.url, {"files": [image_file("a.png"), bad]}, format="multipart")
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(repo.count_media(self.task["id"]), 0)

    def test_permissions(self):
        reviewer = User.objects.create_user("rev@example.com", "pw-12345-x")
        repo.add_member(self.task["id"], reviewer.id, Role.REVIEWER, self.owner.id)
        other = APIClient()
        other.force_authenticate(reviewer)
        self.assertEqual(other.get(self.url).status_code, 200)            # members may look
        self.assertEqual(other.post(self.url, {"files": [image_file()]}, format="multipart").status_code, 403)
        stranger = APIClient()
        stranger.force_authenticate(User.objects.create_user("x@example.com", "pw-12345-x"))
        self.assertEqual(stranger.get(self.url).status_code, 404)
