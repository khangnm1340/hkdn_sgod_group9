"""Task-owned jobs and annotation tests (synthetic images only)."""

import hashlib
import io
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient

from accounts.models import User
from annotations.models import Annotation
from store import objects
from store.db import new_id
from store.objects import get_store

from .models import Image, Job

from . import repo


def png_bytes(w=100, h=80):
    buf = io.BytesIO()
    PILImage.new("RGB", (w, h), (30, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


@override_settings(STORAGE_BACKEND="memory")
class JobTestBase(TestCase):
    def setUp(self):
        objects.reset()
        self.addCleanup(objects.reset)
        self.owner = User.objects.create_user(username="owner", email="owner@example.com", password="pw-12345-x")
        self.other = User.objects.create_user(username="other", email="other@example.com", password="pw-12345-x")
        doc = repo.create_task("Street Sign OCR", "", self.owner.id)
        self.task_id = doc["_id"]
        first = repo.reserve_image_orders(self.task_id, 5)
        self.images = [self.add_image(i, f"street-{i:03}.png") for i in range(first, first + 5)]
        self.client = self.as_user(self.owner)

    def add_image(self, order, name, w=100, h=80):
        """Put one image in the file store (memory in tests) and its row in the images table."""
        data = png_bytes(w, h)
        image_id = new_id()
        key = f"raw-images/{self.task_id}/{image_id}.png"
        get_store().put(key, data, "image/png")
        Image.objects.create(
            id=image_id, task_id=self.task_id, order=order, original_filename=name, width=w, height=h,
            mime_type="image/png", size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
            file_path=key, uploaded_by=self.owner,
        )
        return image_id

    def image(self, image_id):
        return repo.get_image(image_id)

    @staticmethod
    def as_user(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def create_job(self, quantity=2, client=None, **extra):
        body = {"task_id": self.task_id, "quantity": quantity, **extra}
        return (client or self.client).post(reverse("job-list"), body, format="json")


class CreateJobTests(JobTestBase):
    def test_creates_job_with_oldest_unassigned_images(self):
        res = self.create_job(2)
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(body["task_id"], self.task_id)
        self.assertEqual((body["seq"], body["image_count"]), (1, 2))
        self.assertEqual(body["created_by"]["email"], "owner@example.com")
        assigned = [m["_id"] for m in repo.image_list(self.task_id, job_id=body["id"])]
        self.assertEqual(assigned, self.images[:2])

    def test_jobs_never_share_images_and_numbers_increase(self):
        self.create_job(2)
        res = self.create_job(3)
        self.assertEqual(res.json()["seq"], 2)
        self.assertEqual(Image.objects.filter(job__isnull=True).count(), 0)
        self.assertEqual(len(set(Image.objects.values_list("job_id", flat=True))), 2)

    def test_personal_job_keeps_its_unassigned_api_contract(self):
        res = self.create_job(2)
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertNotIn("assignee", body)
        self.assertNotIn("worker", body)
        self.assertIsNone(Job.objects.get(pk=body["id"]).assignee_id)
        self.assertTrue(body["can_manage"])
        self.assertTrue(body["can_edit"])
        self.assertEqual(body["task_id"], self.task_id)
        self.assertEqual(body["image_count"], 2)
        self.assertEqual([m["_id"] for m in repo.image_list(self.task_id, job_id=body["id"])], self.images[:2])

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

    def test_only_task_creator_creates_jobs_and_outsiders_get_404(self):
        self.assertEqual(self.create_job(1).status_code, 201)
        self.assertEqual(self.create_job(1, client=self.as_user(self.other)).status_code, 404)
        self.assertEqual(Job.objects.filter(task_id=self.task_id).count(), 1)

    def test_task_reports_unassigned_and_next_number(self):
        self.create_job(2)
        body = self.client.get(reverse("task-detail", args=[self.task_id])).json()
        self.assertEqual((body["unassigned_count"], body["job_count"], body["job_seq"]), (3, 1, 1))


class JobListAndStatusTests(JobTestBase):
    def setUp(self):
        super().setUp()
        self.job_id = self.create_job(2).json()["id"]

    def test_list_filter_and_visibility(self):
        second_job = self.create_job(1).json()["id"]
        other_task = repo.create_task("Other", "", self.other.id)
        # Seed an independent job belonging to another task owner.
        foreign_job = Job.objects.create(
            task_id=other_task["_id"], seq=1, quantity=1, created_by=self.other,
        )
        other_client = self.as_user(self.other)
        self.assertEqual(
            {j["id"] for j in self.client.get(reverse("job-list")).json()},
            {self.job_id, second_job},
        )
        self.assertEqual(self.client.get(reverse("job-list"), {"task_id": other_task["_id"]}).json(), [])
        self.assertEqual(len(self.client.get(reverse("job-list"), {"task_id": self.task_id}).json()), 2)
        self.assertEqual(
            [j["id"] for j in other_client.get(reverse("job-list")).json()], [str(foreign_job.id)]
        )
        self.assertEqual(other_client.get(reverse("job-detail", args=[second_job])).status_code, 404)
        self.assertEqual(self.client.get(reverse("job-detail", args=[foreign_job.id])).status_code, 404)

    def test_owner_changes_job_status(self):
        c = self.client
        res = c.patch(reverse("job-detail", args=[self.job_id]), {"status": "completed"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["status"], "completed")
        self.assertEqual(c.patch(reverse("job-detail", args=[self.job_id]), {"status": "done"},
                                 format="json").status_code, 400)

    def test_outsider_cannot_change_status(self):
        res = self.as_user(self.other).patch(reverse("job-detail", args=[self.job_id]),
                                             {"status": "completed"}, format="json")
        self.assertEqual(res.status_code, 404)

    def test_job_image_list_endpoint_removed(self):
        with self.assertRaises(NoReverseMatch):
            reverse("job-images", args=[self.job_id])
        self.assertEqual(self.client.get(f"/api/v1/jobs/{self.job_id}/images/").status_code, 404)

    def test_job_image_by_ordinal_and_file(self):
        res = self.client.get(f"/api/v1/jobs/{self.job_id}/images/0/")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        first = body["image"]
        self.assertEqual(first["id"], self.images[0])
        self.assertEqual(first["filename"], "street-001.png")
        self.assertEqual(body["annotations"], [])
        self.assertEqual(body["next_ordinal"], 1)
        url = reverse("image-file", args=[first["id"]])
        res = self.client.get(url)
        self.assertEqual((res.status_code, res["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)

    def test_user_selection_endpoint_removed(self):
        with self.assertRaises(NoReverseMatch):
            reverse("user-list")

    def test_job_rejects_unsupported_update_fields(self):
        url = reverse("job-detail", args=[self.job_id])
        for payload in ({"quantity": 3}, {"assignee": self.other.id}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400)
        self.assertEqual(repo.get_job(self.job_id)["quantity"], 2)


class JobResumeTests(JobTestBase):
    def setUp(self):
        super().setUp()
        res = self.create_job(3)
        self.assertEqual(res.status_code, 201, res.content)
        self.job_id = res.json()["id"]
        self.url = reverse("job-detail", args=[self.job_id])

    def save_position(self, image_id, client=None, **extra):
        return (client or self.client).patch(
            self.url, {"last_image_id": str(image_id), **extra}, format="json")

    def detail(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    def test_new_job_opens_first_image(self):
        body = self.detail()
        self.assertIsNone(body["last_image_id"])
        self.assertEqual(body["resume_ordinal"], 0)
        self.assertEqual(body["image_count"], 3)

    def test_resume_saved_position_and_status(self):
        res = self.save_position(self.images[2], status="in_progress")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["resume_ordinal"], 2)
        self.assertEqual(str(Job.objects.get(pk=self.job_id).last_image_id), self.images[2])
        # Simulate reopening the job in a new authenticated session.
        fresh_client = self.as_user(self.owner)
        body = fresh_client.get(self.url).json()
        self.assertEqual(body["last_image_id"], self.images[2])
        self.assertEqual(body["resume_ordinal"], 2)
        self.assertEqual(body["status"], "in_progress")
        res = fresh_client.get(f"/api/v1/jobs/{self.job_id}/images/{body['resume_ordinal']}/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["image"]["id"], self.images[2])

    def test_reading_another_image_does_not_change_resume_position(self):
        self.assertEqual(self.save_position(self.images[1]).status_code, 200)
        res = self.client.get(f"/api/v1/jobs/{self.job_id}/images/2/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.detail()["last_image_id"], self.images[1])
        self.assertEqual(self.detail()["resume_ordinal"], 1)

    def test_invalid_position_does_not_change_job(self):
        self.assertEqual(self.save_position(self.images[0]).status_code, 200)
        self.assertEqual(self.create_job(1).status_code, 201)
        # Image in another job, unassigned image, nonexistent UUID, malformed UUID.
        for image_id in (self.images[3], self.images[4], new_id(), "bad-uuid"):
            with self.subTest(image_id=image_id):
                res = self.save_position(image_id, status="completed")
                self.assertEqual(res.status_code, 400, res.content)
                body = self.detail()
                self.assertEqual(body["last_image_id"], self.images[0])
                self.assertEqual(body["status"], "in_progress")

    def test_outsider_cannot_save_resume_position(self):
        res = self.save_position(self.images[1], client=self.as_user(self.other))
        self.assertEqual(res.status_code, 404, res.content)
        self.assertIsNone(self.detail()["last_image_id"])

    def test_resume_ordinal_recomputed_after_earlier_image_deleted(self):
        self.assertEqual(self.save_position(self.images[2]).status_code, 200)
        res = self.client.delete(reverse("image-detail", args=[self.images[0]]))
        self.assertEqual(res.status_code, 204, res.content)
        body = self.detail()
        self.assertEqual(body["last_image_id"], self.images[2])
        self.assertEqual(body["resume_ordinal"], 1)
        self.assertEqual(body["image_count"], 2)

    def test_deleted_saved_image_falls_back_to_first_image(self):
        self.assertEqual(self.save_position(self.images[1]).status_code, 200)
        res = self.client.delete(reverse("image-detail", args=[self.images[1]]))
        self.assertEqual(res.status_code, 204, res.content)
        body = self.detail()
        self.assertIsNone(body["last_image_id"])
        self.assertEqual(body["resume_ordinal"], 0)
        self.assertEqual(body["image_count"], 2)

    def test_empty_job_has_no_resume_ordinal(self):
        self.assertEqual(self.save_position(self.images[2]).status_code, 200)
        for image_id in self.images[:3]:
            res = self.client.delete(reverse("image-detail", args=[image_id]))
            self.assertEqual(res.status_code, 204, res.content)
        body = self.detail()
        self.assertEqual(body["image_count"], 0)
        self.assertIsNone(body["last_image_id"])
        self.assertIsNone(body["resume_ordinal"])
        self.assertEqual(self.client.get(f"/api/v1/jobs/{self.job_id}/images/0/").status_code, 404)


class EditorTests(JobTestBase):
    def setUp(self):
        super().setUp()
        self.job_id = self.create_job(2).json()["id"]
        self.img = self.images[0]

    def save(self, anns, client=None):
        return (client or self.client).put(
            reverse("image-annotations", args=[self.img]), {"annotations": anns}, format="json")

    def test_owner_saves_and_replaces_annotations(self):
        res = self.save([{"kind": "ocr", "bbox": [10, 5, 40, 20], "transcription": "STOP"},
                         {"kind": "face", "bbox": [60, 10, 30, 40]}])
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()["annotations"]), 2)
        self.assertEqual(res.json()["image"]["id"], str(self.img))
        # saving again replaces, it does not duplicate
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        self.assertEqual(Annotation.objects.filter(image_id=self.img).count(), 1)

    def test_invalid_box_is_rejected_and_nothing_changes(self):
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        res = self.save([{"kind": "face", "bbox": [90, 0, 20, 10]}, {"kind": "ocr", "bbox": [0, 0, 5, 5]}])
        self.assertEqual(res.status_code, 400)
        codes = [e["code"] for e in res.json()["error"]["details"]]
        self.assertEqual(codes, ["bbox_out_of_bounds", "missing_transcription"])
        self.assertEqual(Annotation.objects.filter(image_id=self.img).count(), 1)

    def test_outsider_cannot_edit(self):
        self.assertEqual(self.save([], client=self.as_user(self.other)).status_code, 404)

    def test_owner_deletes_image_and_its_annotations(self):
        self.save([{"kind": "face", "bbox": [1, 1, 5, 5]}])
        self.assertEqual(self.as_user(self.other).delete(reverse("image-detail", args=[self.img])).status_code, 404)
        self.assertEqual(self.client.delete(reverse("image-detail", args=[self.img])).status_code, 204)
        self.assertIsNone(self.image(self.img))
        self.assertEqual(Annotation.objects.count(), 0)
        self.assertEqual(get_store().keys(f"raw-images/{self.task_id}/{self.img}"), [])  # file removed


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
            return self.client.post(reverse("job-annotations-import", args=[self.job_id]),
                                                  {"file": f, "mode": "merge"}, format="multipart").json()
        ok = upload("street-001.png")
        self.assertEqual((ok["status"], ok["added"]), ("imported", 1))
        bad = upload("street-005.png")  # belongs to the task but not to this job
        self.assertEqual(bad["status"], "failed")
        self.assertIn("job này", bad["errors"][0]["message"])


    def test_outsider_cannot_import_or_export_job(self):
        client = self.as_user(self.other)
        doc = {"format": "annotation-platform", "version": 1, "annotations": [
            {"image_file_name": "street-001.png", "kind": "face", "bbox": [1, 1, 5, 5]},
        ]}
        f = SimpleUploadedFile("a.json", json.dumps(doc).encode(), "application/json")
        self.assertEqual(client.post(reverse("job-annotations-import", args=[self.job_id]),
                                     {"file": f, "mode": "merge"}, format="multipart").status_code, 404)
        self.assertEqual(client.get(reverse("job-export", args=[self.job_id]),
                                    {"include_images": "false"}).status_code, 404)
        self.assertFalse(Annotation.objects.filter(task_id=self.task_id).exists())


class TaskDashboardTests(JobTestBase):
    def test_dashboard_handles_empty_mixed_ai_sources_and_outsider(self):
        # Empty task
        res_empty = self.client.get(reverse("task-dashboard", args=[self.task_id]))
        self.assertEqual(res_empty.status_code, 200, res_empty.content)
        body_empty = res_empty.json()
        self.assertEqual(body_empty["image_count"], 5)
        self.assertEqual(body_empty["empty_image_count"], 5)
        self.assertEqual(body_empty["duplicate_image_count"], 4)
        self.assertEqual(body_empty["annotation_count"], 0)
        self.assertIsNone(body_empty["avg_confidence"])
        self.assertEqual(body_empty["low_confidence_images"], [])

        # Mix: manual, lambda_ai ("auto"), org ai_label ("ai"), and imported JSON with confidence ("import")
        Annotation.objects.create(
            task_id=self.task_id, image_id=self.images[0], n=1, kind="ocr",
            x1=0, y1=0, x2=20, y2=10, transcription="Manual", source="manual",
            created_by=self.owner,
        )
        Annotation.objects.create(
            task_id=self.task_id, image_id=self.images[0], n=2, kind="ocr",
            x1=25, y1=0, x2=60, y2=10, transcription="Lambda AI", source="auto",
            attributes={"confidence": 0.94}, created_by=self.owner,
        )
        Annotation.objects.create(
            task_id=self.task_id, image_id=self.images[1], n=1, kind="ocr",
            x1=0, y1=15, x2=30, y2=25, transcription="Org AI", source="ai",
            attributes={"confidence": 0.82}, created_by=self.owner,
        )
        Annotation.objects.create(
            task_id=self.task_id, image_id=self.images[2], n=1, kind="ocr",
            x1=0, y1=15, x2=15, y2=25, transcription="", source="import",
            attributes={"confidence": 0.52}, created_by=self.owner,
        )

        res = self.client.get(reverse("task-dashboard", args=[self.task_id]))
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["mode"], "ocr")
        self.assertEqual(body["annotation_count"], 4)
        self.assertEqual(body["empty_image_count"], 2)
        self.assertEqual(body["empty_ocr_count"], 1)
        self.assertEqual(body["source_counts"], {"ai": 2, "manual": 1, "import": 1})
        self.assertEqual(body["ai_labeled_percent"], 75)
        self.assertEqual(body["avg_confidence"], 76.0)
        self.assertEqual(body["low_confidence_count"], 1)
        self.assertEqual(len(body["low_confidence_images"]), 1)
        self.assertEqual(body["low_confidence_images"][0]["min_confidence"], 52.0)
        # Z tiers: [Manual/Import(no conf), AI >=90%, AI 70-89%, AI <70%]
        row_totals = [sum(row) for row in body["histogram"]["values"]]
        self.assertEqual(row_totals, [1, 1, 1, 1])

        # Outsider gets 404
        self.assertEqual(
            self.as_user(self.other).get(reverse("task-dashboard", args=[self.task_id])).status_code,
            404,
        )
