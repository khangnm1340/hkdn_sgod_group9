"""Jobs Management / Job views / editor / review tests (synthetic images only)."""

import hashlib
import io
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient

from accounts.models import User
from annotations.models import Annotation
from store.db import new_id
from store.objects import get_store

from .models import Media

from . import repo


def png_bytes(w=100, h=80):
    buf = io.BytesIO()
    PILImage.new("RGB", (w, h), (30, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


class JobTestBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.worker = User.objects.create_user("worker@example.com", "pw-12345-x")
        self.other = User.objects.create_user("other@example.com", "pw-12345-x")
        doc = repo.create_dataset("Street Sign OCR", "", self.owner.id)
        self.dataset_id = doc["_id"]
        self.images = [self.add_image(i, f"street-{i:03}.png") for i in range(1, 6)]
        self.client = self.as_user(self.owner)

    def add_image(self, order, name, w=100, h=80):
        """Put one image in the file store (memory in tests) and its row in the media table."""
        data = png_bytes(w, h)
        media_id = new_id()
        key = f"raw-images/{self.dataset_id}/{media_id}.png"
        get_store().put(key, data, "image/png")
        Media.objects.create(
            id=media_id, dataset_id=self.dataset_id, order=order, original_filename=name, width=w, height=h,
            mime_type="image/png", size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
            file_path=key, review_status="unlabeled", uploaded_by=self.owner,
        )
        return media_id

    def media(self, media_id):
        return repo.get_media(media_id)

    def sees_project(self, user):
        return repo.dataset_for(user.id, self.dataset_id) is not None

    @staticmethod
    def as_user(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def create_job(self, quantity=2, client=None, **extra):
        body = {"dataset": self.dataset_id, "assignee": self.worker.id, "stage": "worker",
                "status": "in_progress", "quantity": quantity, **extra}
        return (client or self.client).post(reverse("job-list"), body, format="json")


class CreateJobTests(JobTestBase):
    def test_creates_job_with_oldest_unassigned_images(self):
        res = self.create_job(2)
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["seq"], body["image_count"], body["assignee"]["email"]), (1, 2, "worker@example.com"))
        # who does the job (worker) and who created it
        self.assertEqual((body["worker"]["email"], body["created_by"]["email"]), ("worker@example.com", "owner@example.com"))
        assigned = [m["_id"] for m in repo.media_list(self.dataset_id, job_id=body["id"])]
        self.assertEqual(assigned, self.images[:2])
        # no roles: being given a job is what lets the worker open the project
        self.assertTrue(self.sees_project(self.worker))
        self.assertFalse(self.sees_project(self.other))

    def test_jobs_never_share_images_and_numbers_increase(self):
        self.create_job(2)
        res = self.create_job(3)
        self.assertEqual(res.json()["seq"], 2)
        self.assertEqual(Media.objects.filter(job__isnull=True).count(), 0)
        self.assertEqual(len(set(Media.objects.values_list("job_id", flat=True))), 2)

    def test_quantity_limits(self):
        for q in (0, 101, "abc"):
            res = self.create_job(q)
            self.assertEqual(res.status_code, 400, q)
            self.assertIn("Quantity", res.json()["error"]["message"])

    def test_not_enough_unassigned_images(self):
        self.create_job(4)
        res = self.create_job(2)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "not_enough_images")
        self.create_job(1)
        res = self.create_job(1)
        self.assertIn("không còn ảnh", res.json()["error"]["message"])

    def test_only_owner_creates_and_outsiders_get_404(self):
        self.create_job(1)  # the worker now sees the project, but still cannot create jobs
        self.assertEqual(self.create_job(1, client=self.as_user(self.worker)).status_code, 403)
        self.assertEqual(self.create_job(1, client=self.as_user(self.other)).status_code, 404)

    def test_dataset_reports_unassigned_and_next_number(self):
        self.create_job(2)
        body = self.client.get(reverse("dataset-detail", args=[self.dataset_id])).json()
        self.assertEqual((body["unassigned_count"], body["job_count"], body["job_seq"]), (3, 1, 1))


class JobListAndStatusTests(JobTestBase):
    def setUp(self):
        super().setUp()
        self.job_id = self.create_job(2).json()["id"]

    def test_list_filter_and_visibility(self):
        other_ds = repo.create_dataset("Other", "", self.other.id)
        self.assertEqual(len(self.client.get(reverse("job-list")).json()), 1)
        self.assertEqual(len(self.client.get(reverse("job-list"), {"dataset": other_ds["_id"]}).json()), 0)
        self.assertEqual(len(self.as_user(self.other).get(reverse("job-list")).json()), 0)
        self.assertEqual(self.as_user(self.other).get(reverse("job-detail", args=[self.job_id])).status_code, 404)

    def test_assignee_changes_status_but_not_stage(self):
        c = self.as_user(self.worker)
        res = c.patch(reverse("job-detail", args=[self.job_id]), {"status": "rejected"}, format="json")
        self.assertEqual(res.json()["status"], "rejected")
        self.assertEqual(c.patch(reverse("job-detail", args=[self.job_id]), {"stage": "reviewer"},
                                 format="json").status_code, 403)
        self.assertEqual(c.patch(reverse("job-detail", args=[self.job_id]), {"status": "done"},
                                 format="json").status_code, 400)

    def test_assignee_of_another_job_cannot_see_this_job(self):
        self.create_job(1, assignee=self.other.id)  # other works in the same project, on another job
        res = self.as_user(self.other).patch(reverse("job-detail", args=[self.job_id]),
                                             {"status": "completed"}, format="json")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(len(self.as_user(self.other).get(reverse("job-list")).json()), 1)

    def test_job_images_and_file(self):
        body = self.client.get(reverse("job-images", args=[self.job_id])).json()
        self.assertEqual([r["original_filename"] for r in body["results"]], ["street-001.png", "street-002.png"])
        first = body["results"][0]
        self.assertEqual((first["review_status"], first["ocr_count"], first["face_count"]), ("unlabeled", 0, 0))
        res = self.client.get(reverse("image-file", args=[first["id"]]))
        self.assertEqual((res.status_code, res["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.as_user(self.other).get(reverse("image-file", args=[first["id"]])).status_code, 404)

    def test_users_list(self):
        emails = [u["email"] for u in self.client.get(reverse("user-list")).json()]
        self.assertEqual(emails, ["other@example.com", "owner@example.com", "worker@example.com"])


class EditorAndReviewTests(JobTestBase):
    def setUp(self):
        super().setUp()
        self.job_id = self.create_job(2).json()["id"]
        self.img = self.images[0]

    def save(self, anns, client=None):
        return (client or self.as_user(self.worker)).put(
            reverse("image-annotations", args=[self.img]), {"annotations": anns}, format="json")

    def test_assignee_saves_boxes_and_image_becomes_pending(self):
        res = self.save([{"kind": "ocr", "bbox": [10, 5, 40, 20], "transcription": "STOP"},
                         {"kind": "face", "bbox": [60, 10, 30, 40]}])
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()["annotations"]), 2)
        self.assertEqual(self.media(self.img)["review_status"], "pending")
        # saving again replaces, it does not duplicate
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        self.assertEqual(Annotation.objects.filter(media_id=self.img).count(), 1)

    def test_invalid_box_is_rejected_and_nothing_changes(self):
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        res = self.save([{"kind": "face", "bbox": [90, 0, 20, 10]}, {"kind": "ocr", "bbox": [0, 0, 5, 5]}])
        self.assertEqual(res.status_code, 400)
        codes = [e["code"] for e in res.json()["error"]["details"]]
        self.assertEqual(codes, ["bbox_out_of_bounds", "missing_transcription"])
        self.assertEqual(Annotation.objects.filter(media_id=self.img).count(), 1)

    def test_assignee_of_another_job_cannot_edit(self):
        self.create_job(1, assignee=self.other.id)
        self.assertEqual(self.save([], client=self.as_user(self.other)).status_code, 404)

    def test_worker_cannot_review_owner_can_and_job_completes(self):
        url = reverse("image-review", args=[self.img])
        self.assertEqual(self.as_user(self.worker).post(url, {"decision": "approved"}, format="json").status_code, 403)
        for img in repo.media_list(self.dataset_id, job_id=self.job_id):
            res = self.client.post(reverse("image-review", args=[img["_id"]]), {"decision": "approved"}, format="json")
            self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["job_status"], "completed")
        # an edit after approval re-opens the job
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        self.assertEqual(repo.get_job(self.job_id)["status"], "in_progress")

    def test_reviewer_stage_assignee_can_review(self):
        repo.update_job(self.job_id, stage="reviewer")
        res = self.as_user(self.worker).post(reverse("image-review", args=[self.img]),
                                             {"decision": "rejected"}, format="json")
        self.assertEqual(res.json()["review_status"], "rejected")

    def test_owner_deletes_image_and_its_annotations(self):
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        self.assertEqual(self.as_user(self.worker).delete(reverse("image-detail", args=[self.img])).status_code, 403)
        self.assertEqual(self.client.delete(reverse("image-detail", args=[self.img])).status_code, 204)
        self.assertIsNone(self.media(self.img))
        self.assertEqual(Annotation.objects.count(), 0)
        self.assertEqual(get_store().keys(f"raw-images/{self.dataset_id}/{self.img}"), [])  # file removed


class JobImportExportTests(JobTestBase):
    def setUp(self):
        super().setUp()
        self.job_id = self.create_job(2).json()["id"]

    def test_export_annotations_contains_only_job_images(self):
        res = self.client.get(reverse("job-export", args=[self.job_id]), {"include_images": "false"})
        self.assertIn("street-sign-ocr-job-1-annotations.json", res["Content-Disposition"])
        doc = json.loads(res.content)
        self.assertEqual(len(doc["images"]), 2)

    def test_import_matches_only_job_images(self):
        def upload(name):
            doc = {"format": "annotation-platform", "version": 1, "annotations": [
                {"image_file_name": name, "kind": "face", "bbox": [1, 1, 5, 5]}]}
            f = SimpleUploadedFile("a.json", json.dumps(doc).encode(), "application/json")
            return self.as_user(self.worker).post(reverse("job-annotations-import", args=[self.job_id]),
                                                  {"file": f, "mode": "merge"}, format="multipart").json()
        ok = upload("street-001.png")
        self.assertEqual((ok["status"], ok["added"]), ("imported", 1))
        self.assertEqual(Media.objects.get(original_filename="street-001.png").review_status, "pending")
        bad = upload("street-005.png")  # belongs to the project but not to this job
        self.assertEqual(bad["status"], "failed")
        self.assertIn("job này", bad["errors"][0]["message"])
