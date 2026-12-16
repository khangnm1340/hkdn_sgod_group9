"""Comprehensive tests for Backend Ground Truth features (requirements 1-8).

Covers:
1. Ground Truth Job type vs Annotation Job type
2. Create Ground Truth Job (max 1 GT job per task)
3. Validation Image Selection (random by quantity/percentage/seed and manual)
4. Ground Truth Image Management (no image duplication, no change to original Job)
5. Ground Truth Annotation CRUD (reusing existing Annotation endpoints & validation)
6. Ground Truth Isolation (strict separation from regular annotations on the same image)
7. Ground Truth Validation (confirming completion & readiness for Automated QC)
8. Ground Truth Delete (safe removal without affecting original images or regular annotations)
"""

import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse

from annotations.models import Annotation
from imports.services import annotation_snapshot_key
from store.db import new_id
from store.objects import get_store

from . import repo
from .constants import JobStatus, JobType
from .models import GroundTruthImage, Image, Job
from .tests import JobTestBase


@override_settings(STORAGE_BACKEND="memory")
class GroundTruthTestBase(JobTestBase):
    def create_gt_job(self, client=None, via_task=False, **payload):
        c = client or self.client
        if via_task:
            return c.post(reverse("task-ground-truth", args=[self.task_id]), payload, format="json")
        body = {"task_id": self.task_id, "job_type": JobType.GROUND_TRUTH, **payload}
        return c.post(reverse("job-list"), body, format="json")

    def add_gt_annotation(self, gt_job_id, image_id, payload=None, client=None, via_query=False):
        c = client or self.client
        data = payload or {
            "kind": "ocr",
            "shape_type": "rectangle",
            "points": [[10, 10], [50, 30]],
            "transcription": "GT TEXT",
        }
        if via_query:
            url = f"{reverse('image-annotations', args=[image_id])}?job_id={gt_job_id}"
        else:
            url = reverse("job-image-annotations", args=[gt_job_id, image_id])
        return c.post(url, data, format="json")

    def add_regular_annotation(self, image_id, payload=None, client=None):
        c = client or self.client
        data = payload or {
            "kind": "ocr",
            "shape_type": "rectangle",
            "points": [[15, 15], [60, 40]],
            "transcription": "REGULAR TEXT",
        }
        return c.post(reverse("image-annotations", args=[image_id]), data, format="json")


class GroundTruthJobTypeAndCreationTests(GroundTruthTestBase):
    """Requirements 1, 2, 3: Job types, max 1 GT per Task, random/manual selection."""

    def test_distinguishes_annotation_and_ground_truth_job_types(self):
        ann = self.create_job(2)
        self.assertEqual(ann.status_code, 201, ann.content)
        self.assertEqual(ann.json()["job_type"], JobType.ANNOTATION)
        self.assertFalse(ann.json()["is_validated"])
        self.assertFalse(ann.json()["ready_for_qc"])

        gt = self.create_gt_job(quantity=3, seed="seed-1")
        self.assertEqual(gt.status_code, 201, gt.content)
        body = gt.json()
        self.assertEqual(body["job_type"], JobType.GROUND_TRUTH)
        self.assertEqual(body["frame_selection_method"], "random")
        self.assertEqual(body["seed"], "seed-1")
        self.assertEqual(body["quantity"], 3)
        self.assertEqual(body["image_count"], 3)
        self.assertEqual(body["status"], JobStatus.IN_PROGRESS)
        self.assertFalse(body["is_validated"])
        self.assertFalse(body["ready_for_qc"])

        # List filtering by job_type
        only_gt = self.client.get(reverse("job-list"), {"job_type": "ground_truth"}).json()
        only_ann = self.client.get(reverse("job-list"), {"job_type": "annotation"}).json()
        self.assertEqual([j["id"] for j in only_gt], [body["id"]])
        self.assertEqual([j["id"] for j in only_ann], [ann.json()["id"]])
        self.assertEqual(
            self.client.get(reverse("job-list"), {"job_type": "invalid"}).status_code,
            400,
        )

        # Task detail exposes ground_truth_job_id and readiness
        task_detail = self.client.get(reverse("task-detail", args=[self.task_id])).json()
        self.assertEqual(task_detail["ground_truth_job_id"], body["id"])
        self.assertFalse(task_detail["ground_truth_ready"])

    def test_at_most_one_ground_truth_job_per_task(self):
        first = self.create_gt_job(quantity=2)
        self.assertEqual(first.status_code, 201, first.content)

        # Second GT job via /jobs/ is rejected with 409
        second = self.create_gt_job(quantity=1)
        self.assertEqual(second.status_code, 409, second.content)
        self.assertEqual(second.json()["error"]["code"], "ground_truth_exists")

        # Second GT job via /tasks/{id}/ground-truth/ is also rejected with 409
        third = self.create_gt_job(via_task=True, quantity=1)
        self.assertEqual(third.status_code, 409, third.content)
        self.assertEqual(third.json()["error"]["code"], "ground_truth_exists")

        # DB-level partial unique constraint also enforces max 1 GT job per task
        with self.assertRaises(IntegrityError), transaction.atomic():
            Job.objects.create(
                task_id=self.task_id,
                seq=99,
                job_type=JobType.GROUND_TRUTH,
                quantity=1,
                created_by=self.owner,
            )

        # Multiple annotation jobs on the same task remain allowed
        self.assertEqual(self.create_job(2).status_code, 201)
        self.assertEqual(self.create_job(2).status_code, 201)

    def test_task_endpoint_create_and_retrieve_ground_truth(self):
        self.assertEqual(
            self.client.get(reverse("task-ground-truth", args=[self.task_id])).status_code,
            404,
        )
        created = self.create_gt_job(via_task=True, quantity=2, seed="42")
        self.assertEqual(created.status_code, 201, created.content)
        fetched = self.client.get(reverse("task-ground-truth", args=[self.task_id]))
        self.assertEqual(fetched.status_code, 200, fetched.content)
        self.assertEqual(fetched.json()["id"], created.json()["id"])
        self.assertEqual(fetched.json()["validation_summary"]["total_images"], 2)

        # Outsider gets 404
        outsider = self.as_user(self.other)
        self.assertEqual(outsider.get(reverse("task-ground-truth", args=[self.task_id])).status_code, 404)
        self.assertEqual(self.create_gt_job(client=outsider, quantity=1).status_code, 404)

    def test_random_selection_by_quantity_percentage_seed_and_limits(self):
        # Deterministic with seed
        gt1 = self.create_gt_job(quantity=3, seed="reproducible-seed")
        self.assertEqual(gt1.status_code, 201, gt1.content)
        gt1_id = gt1.json()["id"]
        imgs1 = [m["id"] for m in self.client.get(reverse("gt-job-images", args=[gt1_id])).json()["images"]]
        self.assertEqual(len(imgs1), 3)
        self.assertEqual(len(set(imgs1)), 3)
        self.assertTrue(set(imgs1).issubset(set(self.images)))

        # Delete & recreate with same seed -> identical subset
        self.assertEqual(self.client.delete(reverse("job-detail", args=[gt1_id])).status_code, 204)
        gt2 = self.create_gt_job(frame_count=3, seed="reproducible-seed")
        self.assertEqual(gt2.status_code, 201, gt2.content)
        imgs2 = [m["id"] for m in self.client.get(reverse("gt-job-images", args=[gt2.json()["id"]])).json()["images"]]
        self.assertEqual(imgs1, imgs2)

        # Recreate using percentage (40% of 5 = 2)
        self.assertEqual(self.client.delete(reverse("job-detail", args=[gt2.json()["id"]])).status_code, 204)
        gt_pct = self.create_gt_job(percentage=40, seed="pct-seed")
        self.assertEqual(gt_pct.status_code, 201, gt_pct.content)
        self.assertEqual(gt_pct.json()["image_count"], 2)

        # Exceeding total images fails with not_enough_images
        self.assertEqual(self.client.delete(reverse("job-detail", args=[gt_pct.json()["id"]])).status_code, 204)
        too_many = self.create_gt_job(quantity=6)
        self.assertEqual(too_many.status_code, 400, too_many.content)
        self.assertEqual(too_many.json()["error"]["code"], "not_enough_images")

        # Empty task fails with not_enough_images
        empty_task = repo.create_task("Empty", "", self.owner.id)
        empty_res = self.client.post(
            reverse("task-ground-truth", args=[empty_task["_id"]]),
            {"quantity": 1},
            format="json",
        )
        self.assertEqual(empty_res.status_code, 400, empty_res.content)
        self.assertEqual(empty_res.json()["error"]["code"], "not_enough_images")

    def test_manual_selection_validates_task_membership(self):
        other_task = repo.create_task("Other Task", "", self.owner.id)
        foreign_image_id = new_id()
        Image.objects.create(
            id=foreign_image_id,
            task_id=other_task["_id"],
            order=1,
            original_filename="foreign.png",
            width=100,
            height=80,
            mime_type="image/png",
            size_bytes=10,
            sha256="a" * 64,
            file_path=f"raw-images/{other_task['_id']}/{foreign_image_id}.png",
            uploaded_by=self.owner,
        )

        bad = self.create_gt_job(image_ids=[self.images[0], foreign_image_id])
        self.assertEqual(bad.status_code, 400, bad.content)
        self.assertEqual(bad.json()["error"]["code"], "invalid_image_ids")

        ok = self.create_gt_job(image_ids=[self.images[1], self.images[3]])
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()["frame_selection_method"], "manual")
        gt_imgs = self.client.get(reverse("gt-job-images", args=[ok.json()["id"]])).json()["images"]
        self.assertEqual([m["id"] for m in gt_imgs], [self.images[1], self.images[3]])


class GroundTruthImageManagementTests(GroundTruthTestBase):
    """Requirement 4: Manage GT image list without copying images or altering original Job."""

    def test_gt_job_does_not_copy_images_or_change_original_annotation_jobs(self):
        # Assign first 3 images to an annotation job; leave 2 unassigned
        ann_job = self.create_job(3).json()
        before_image_count = Image.objects.filter(task_id=self.task_id).count()
        before_storage_keys = set(get_store().keys(f"raw-images/{self.task_id}/"))
        before_assignments = dict(Image.objects.filter(task_id=self.task_id).values_list("id", "job_id"))

        # Create GT job spanning ALL 5 images (both assigned and unassigned)
        gt = self.create_gt_job(quantity=5, seed="all-5")
        self.assertEqual(gt.status_code, 201, gt.content)
        gt_id = gt.json()["id"]

        # Zero duplicated Image rows, zero copied storage files, zero changes to Image.job
        self.assertEqual(Image.objects.filter(task_id=self.task_id).count(), before_image_count)
        self.assertEqual(set(get_store().keys(f"raw-images/{self.task_id}/")), before_storage_keys)
        after_assignments = dict(Image.objects.filter(task_id=self.task_id).values_list("id", "job_id"))
        self.assertEqual(before_assignments, after_assignments)

        # Unassigned count is still 2, so a second annotation job can still take those 2 images!
        task_info = self.client.get(reverse("task-detail", args=[self.task_id])).json()
        self.assertEqual(task_info["unassigned_count"], 2)
        ann_job_2 = self.create_job(2)
        self.assertEqual(ann_job_2.status_code, 201, ann_job_2.content)
        self.assertEqual(ann_job_2.json()["image_count"], 2)

        # GT image listing reports original_job_id accurately
        listed = self.client.get(reverse("gt-job-images", args=[gt_id])).json()
        self.assertEqual(listed["total_images"], 5)
        self.assertEqual(listed["images"][0]["original_job_id"], ann_job["id"])
        self.assertEqual(listed["images"][3]["original_job_id"], ann_job_2.json()["id"])

    def test_add_replace_and_remove_ground_truth_images(self):
        ann_job = self.create_job(5).json()
        gt_id = self.create_gt_job(image_ids=[self.images[0], self.images[1]]).json()["id"]

        # Add regular + GT annotations on image[0] and image[1]
        self.assertEqual(self.add_regular_annotation(self.images[0]).status_code, 201)
        self.assertEqual(self.add_gt_annotation(gt_id, self.images[0]).status_code, 201)
        self.assertEqual(self.add_gt_annotation(gt_id, self.images[1]).status_code, 201)

        # Add specific image (and duplicate already present -> only 1 added)
        add_res = self.client.post(
            reverse("gt-job-images", args=[gt_id]),
            {"image_ids": [self.images[1], self.images[2]]},
            format="json",
        )
        self.assertEqual(add_res.status_code, 200, add_res.content)
        self.assertEqual(add_res.json()["added_count"], 1)
        self.assertEqual(add_res.json()["total_images"], 3)

        # Add 1 random remaining image
        add_rand = self.client.post(
            reverse("gt-job-images", args=[gt_id]),
            {"random_count": 1, "seed": "extra"},
            format="json",
        )
        self.assertEqual(add_rand.status_code, 200, add_rand.content)
        self.assertEqual(add_rand.json()["added_count"], 1)
        self.assertEqual(add_rand.json()["total_images"], 4)

        # Remove image[0] from GT job: original image, Image.job, and regular annotation stay intact;
        # ONLY GT annotation on image[0] is removed!
        rm = self.client.delete(reverse("gt-job-image-detail", args=[gt_id, self.images[0]]))
        self.assertEqual(rm.status_code, 204, rm.content)
        self.assertIsNotNone(repo.get_image(self.images[0]))
        self.assertEqual(repo.get_image(self.images[0])["job_id"], ann_job["id"])
        self.assertEqual(Annotation.objects.filter(image_id=self.images[0], is_ground_truth=False).count(), 1)
        self.assertEqual(Annotation.objects.filter(image_id=self.images[0], is_ground_truth=True).count(), 0)
        # GT annotation on image[1] is untouched
        self.assertEqual(Annotation.objects.filter(image_id=self.images[1], is_ground_truth=True).count(), 1)

        # Replace GT image set: keeps image[1] (preserving its GT annotation), swaps in image[4]
        rep = self.client.put(
            reverse("gt-job-images", args=[gt_id]),
            {"image_ids": [self.images[1], self.images[4]]},
            format="json",
        )
        self.assertEqual(rep.status_code, 200, rep.content)
        self.assertEqual([m["id"] for m in rep.json()["images"]], [self.images[1], self.images[4]])
        self.assertEqual(Annotation.objects.filter(image_id=self.images[1], is_ground_truth=True).count(), 1)

        # GT image management on an annotation job is rejected
        self.assertEqual(self.client.get(reverse("gt-job-images", args=[ann_job["id"]])).status_code, 400)

    def test_gt_job_ordinal_navigation_and_resume_position(self):
        gt_id = self.create_gt_job(image_ids=[self.images[1], self.images[3]]).json()["id"]

        nav0 = self.client.get(f"/api/v1/jobs/{gt_id}/images/0/")
        self.assertEqual(nav0.status_code, 200, nav0.content)
        self.assertEqual(nav0.json()["job_type"], JobType.GROUND_TRUTH)
        self.assertEqual(nav0.json()["image"]["id"], self.images[1])
        self.assertEqual(nav0.json()["total_images"], 2)
        self.assertEqual(nav0.json()["next_ordinal"], 1)

        # Save resume position to second GT image (images[3])
        patch = self.client.patch(
            reverse("job-detail", args=[gt_id]),
            {"last_image_id": self.images[3]},
            format="json",
        )
        self.assertEqual(patch.status_code, 200, patch.content)
        self.assertEqual(patch.json()["last_image_id"], self.images[3])
        self.assertEqual(patch.json()["resume_ordinal"], 1)

        # Image not in GT job cannot be saved as resume position
        bad_pos = self.client.patch(
            reverse("job-detail", args=[gt_id]),
            {"last_image_id": self.images[0]},
            format="json",
        )
        self.assertEqual(bad_pos.status_code, 400, bad_pos.content)


class GroundTruthAnnotationAndIsolationTests(GroundTruthTestBase):
    """Requirements 5 & 6: Reuse Annotation CRUD and strictly isolate GT vs regular annotations."""

    def setUp(self):
        super().setUp()
        self.ann_job_id = self.create_job(3).json()["id"]
        self.gt_job_id = self.create_gt_job(image_ids=[self.images[0], self.images[1]]).json()["id"]
        self.shared_img = self.images[0]

    def test_full_crud_reusing_annotation_endpoints_and_validation(self):
        # Create via job-scoped route
        created = self.add_gt_annotation(
            self.gt_job_id,
            self.shared_img,
            {"kind": "ocr", "shape_type": "rectangle", "points": [[10, 10], [80, 40]], "transcription": "GT-1"},
        )
        self.assertEqual(created.status_code, 201, created.content)
        ann_id = created.json()["id"]
        self.assertTrue(created.json()["is_ground_truth"])
        self.assertEqual(created.json()["job_id"], self.gt_job_id)

        # Create polygon via query-param route on existing /images/{id}/annotations/?job_id=
        created_poly = self.add_gt_annotation(
            self.gt_job_id,
            self.shared_img,
            {"kind": "face", "shape_type": "polygon", "points": [[5, 5], [40, 5], [30, 35]]},
            via_query=True,
        )
        self.assertEqual(created_poly.status_code, 201, created_poly.content)
        self.assertEqual(created_poly.json()["shape_type"], "polygon")
        self.assertTrue(created_poly.json()["is_ground_truth"])

        # Same validation rules apply (out-of-bounds rejected)
        bad = self.add_gt_annotation(
            self.gt_job_id,
            self.shared_img,
            {"kind": "face", "points": [[90, 10], [150, 40]]},
        )
        self.assertEqual(bad.status_code, 400, bad.content)

        # Read single annotation & PATCH via existing /annotations/{id}/
        detail_url = reverse("annotation-detail", args=[ann_id])
        patched = self.client.patch(detail_url, {"transcription": "GT-1-UPDATED"}, format="json")
        self.assertEqual(patched.status_code, 200, patched.content)
        self.assertEqual(patched.json()["transcription"], "GT-1-UPDATED")
        self.assertTrue(patched.json()["is_ground_truth"])
        self.assertEqual(patched.json()["job_id"], self.gt_job_id)

        # PUT replace GT annotations atomically
        put_res = self.client.put(
            reverse("job-image-annotations", args=[self.gt_job_id, self.shared_img]),
            {"annotations": [{"kind": "ocr", "bbox": [5, 5, 20, 20], "transcription": "REPLACED"}]},
            format="json",
        )
        self.assertEqual(put_res.status_code, 200, put_res.content)
        self.assertEqual(len(put_res.json()["annotations"]), 1)
        self.assertEqual(put_res.json()["annotations"][0]["transcription"], "REPLACED")
        self.assertEqual(put_res.json()["image"]["ocr_count"], 1)

        # DELETE via existing /annotations/{id}/
        new_id_val = put_res.json()["annotations"][0]["id"]
        self.assertEqual(self.client.delete(reverse("annotation-detail", args=[new_id_val])).status_code, 204)
        self.assertEqual(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=True).count(), 0)

        # Image not belonging to GT job gets 404
        not_in_gt = self.add_gt_annotation(self.gt_job_id, self.images[4])
        self.assertEqual(not_in_gt.status_code, 404, not_in_gt.content)

    def test_strict_isolation_on_same_image_across_crud_navigation_and_snapshots(self):
        # Save regular annotation on shared image
        reg = self.add_regular_annotation(
            self.shared_img,
            {"kind": "ocr", "bbox": [10, 10, 30, 20], "transcription": "WORKER-LABEL"},
        )
        self.assertEqual(reg.status_code, 201, reg.content)
        reg_id = reg.json()["id"]
        self.assertFalse(reg.json()["is_ground_truth"])
        self.assertIsNone(reg.json()["job_id"])

        snap_key = annotation_snapshot_key(self.task_id, self.shared_img)
        snap_before = get_store().get(snap_key)

        # Save GT annotation on the EXACT SAME image
        gt = self.add_gt_annotation(
            self.gt_job_id,
            self.shared_img,
            {"kind": "ocr", "bbox": [12, 12, 35, 25], "transcription": "GOLD-STANDARD"},
        )
        self.assertEqual(gt.status_code, 201, gt.content)
        gt_id = gt.json()["id"]

        # Regular snapshot was NOT polluted by GT annotation
        self.assertEqual(get_store().get(snap_key), snap_before)

        # GET /images/{id}/annotations/ returns ONLY regular annotation
        reg_list = self.client.get(reverse("image-annotations", args=[self.shared_img])).json()
        self.assertEqual([a["id"] for a in reg_list["annotations"]], [reg_id])
        self.assertEqual(reg_list["image"]["ocr_count"], 1)

        # GET /images/{id}/annotations/?job_id={gt} returns ONLY GT annotation
        gt_list = self.client.get(
            reverse("image-annotations", args=[self.shared_img]),
            {"job_id": self.gt_job_id},
        ).json()
        self.assertEqual([a["id"] for a in gt_list["annotations"]], [gt_id])

        # Ordinal navigation returns isolated annotations per job
        ann_nav = self.client.get(f"/api/v1/jobs/{self.ann_job_id}/images/0/").json()
        gt_nav = self.client.get(f"/api/v1/jobs/{self.gt_job_id}/images/0/").json()
        self.assertEqual([a["transcription"] for a in ann_nav["annotations"]], ["WORKER-LABEL"])
        self.assertEqual([a["transcription"] for a in gt_nav["annotations"]], ["GOLD-STANDARD"])

        # Task annotation_count counts ONLY regular annotations
        task_info = self.client.get(reverse("task-detail", args=[self.task_id])).json()
        self.assertEqual(task_info["annotation_count"], 1)

        # PUT replace on regular annotations does NOT delete GT annotations
        self.assertEqual(
            self.client.put(
                reverse("image-annotations", args=[self.shared_img]),
                {"annotations": [{"kind": "face", "bbox": [1, 1, 10, 10]}]},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=True).count(), 1)
        self.assertEqual(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=False).count(), 1)

        # PUT replace (empty) on GT annotations does NOT delete regular annotations
        self.assertEqual(
            self.client.put(
                reverse("job-image-annotations", args=[self.gt_job_id, self.shared_img]),
                {"annotations": []},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=True).count(), 0)
        self.assertEqual(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=False).count(), 1)

    def test_import_and_export_respect_ground_truth_isolation(self):
        self.add_regular_annotation(
            self.shared_img,
            {"kind": "ocr", "bbox": [10, 10, 20, 20], "transcription": "REGULAR-ONLY"},
        )
        self.add_gt_annotation(
            self.gt_job_id,
            self.shared_img,
            {"kind": "ocr", "bbox": [15, 15, 25, 25], "transcription": "GT-ONLY"},
        )

        # Task export & annotation job export contain ONLY regular annotations
        task_exp = json.loads(
            self.client.get(reverse("task-export", args=[self.task_id]), {"include_images": "false"}).content
        )
        self.assertEqual([a["transcription"] for a in task_exp["annotations"]], ["REGULAR-ONLY"])

        ann_exp = json.loads(
            self.client.get(reverse("job-export", args=[self.ann_job_id]), {"include_images": "false"}).content
        )
        self.assertEqual([a["transcription"] for a in ann_exp["annotations"]], ["REGULAR-ONLY"])

        # GT job export contains ONLY GT annotations
        gt_exp = json.loads(
            self.client.get(reverse("job-export", args=[self.gt_job_id]), {"include_images": "false"}).content
        )
        self.assertEqual([a["transcription"] for a in gt_exp["annotations"]], ["GT-ONLY"])

        # Import replace into GT job replaces ONLY GT annotations, leaving regular intact
        gt_import_doc = {
            "format": "annotation-platform",
            "version": 1,
            "annotations": [
                {"image_file_name": "street-001.png", "kind": "ocr", "bbox": [5, 5, 15, 15], "transcription": "GT-IMPORTED"}
            ],
        }
        gt_file = SimpleUploadedFile("gt.json", json.dumps(gt_import_doc).encode(), "application/json")
        imp_res = self.client.post(
            reverse("job-annotations-import", args=[self.gt_job_id]),
            {"file": gt_file, "mode": "replace"},
            format="multipart",
        )
        self.assertEqual(imp_res.status_code, 200, imp_res.content)
        self.assertEqual((imp_res.json()["status"], imp_res.json()["added"], imp_res.json()["deleted"]), ("imported", 1, 1))
        self.assertEqual(
            list(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=False).values_list("transcription", flat=True)),
            ["REGULAR-ONLY"],
        )
        self.assertEqual(
            list(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=True).values_list("transcription", flat=True)),
            ["GT-IMPORTED"],
        )

        # Import replace into Task replaces ONLY regular annotations, leaving GT intact
        task_import_doc = {
            "format": "annotation-platform",
            "version": 1,
            "annotations": [
                {"image_file_name": "street-001.png", "kind": "face", "bbox": [2, 2, 10, 10]}
            ],
        }
        task_file = SimpleUploadedFile("task.json", json.dumps(task_import_doc).encode(), "application/json")
        task_imp = self.client.post(
            reverse("task-annotations-import", args=[self.task_id]),
            {"file": task_file, "mode": "replace"},
            format="multipart",
        )
        self.assertEqual(task_imp.status_code, 200, task_imp.content)
        self.assertEqual(
            list(Annotation.objects.filter(image_id=self.shared_img, is_ground_truth=True).values_list("transcription", flat=True)),
            ["GT-IMPORTED"],
        )


class GroundTruthValidationAndDeleteTests(GroundTruthTestBase):
    """Requirements 7 & 8: Automated QC validation readiness & safe GT delete."""

    def test_ground_truth_validation_lifecycle_and_auto_invalidation(self):
        ann_job_id = self.create_job(2).json()["id"]
        gt_id = self.create_gt_job(image_ids=[self.images[0], self.images[1]]).json()["id"]

        # Cannot validate an annotation job
        self.assertEqual(
            self.client.post(reverse("gt-job-validate", args=[ann_job_id])).status_code,
            400,
        )

        # Cannot validate GT job with zero GT annotations (even if regular annotations exist!)
        self.assertEqual(self.add_regular_annotation(self.images[0]).status_code, 201)
        no_anns = self.client.post(reverse("gt-job-validate", args=[gt_id]))
        self.assertEqual(no_anns.status_code, 400, no_anns.content)
        self.assertEqual(no_anns.json()["error"]["code"], "missing_ground_truth_annotations")

        # Add a GT annotation on images[0] -> validate succeeds & marks ready for Automated QC
        gt_ann = self.add_gt_annotation(gt_id, self.images[0]).json()
        val = self.client.post(reverse("gt-job-validate", args=[gt_id]))
        self.assertEqual(val.status_code, 200, val.content)
        body = val.json()
        self.assertEqual(body["status"], JobStatus.COMPLETED)
        self.assertTrue(body["is_validated"])
        self.assertTrue(body["ready_for_qc"])
        self.assertIsNotNone(body["validated_at"])
        self.assertEqual(body["validated_by"]["email"], "owner@example.com")
        self.assertEqual(
            body["validation_summary"],
            {"total_images": 2, "annotated_images": 1, "unannotated_images": 1, "annotation_count": 1},
        )
        self.assertTrue(self.client.get(reverse("task-detail", args=[self.task_id])).json()["ground_truth_ready"])

        # Editing a REGULAR annotation does NOT invalidate GT validation
        self.assertEqual(self.add_regular_annotation(self.images[1]).status_code, 201)
        still_ready = self.client.get(reverse("gt-job-validate", args=[gt_id])).json()
        self.assertTrue(still_ready["ready_for_qc"])

        # Editing a GT annotation automatically invalidates GT validation so QC won't use stale data
        self.assertEqual(
            self.client.patch(
                reverse("annotation-detail", args=[gt_ann["id"]]),
                {"transcription": "EDITED-GT"},
                format="json",
            ).status_code,
            200,
        )
        after_edit = self.client.get(reverse("gt-job-validate", args=[gt_id])).json()
        self.assertFalse(after_edit["is_validated"])
        self.assertFalse(after_edit["ready_for_qc"])
        self.assertEqual(after_edit["status"], JobStatus.IN_PROGRESS)

        # Re-validate via task-level endpoint & unvalidate via DELETE
        reval = self.client.post(reverse("task-ground-truth-validate", args=[self.task_id]))
        self.assertEqual(reval.status_code, 200, reval.content)
        self.assertTrue(reval.json()["ready_for_qc"])

        unval = self.client.delete(reverse("task-ground-truth-validate", args=[self.task_id]))
        self.assertEqual(unval.status_code, 200, unval.content)
        self.assertFalse(unval.json()["is_validated"])
        self.assertFalse(unval.json()["ready_for_qc"])

        # Removing all GT images -> empty GT cannot be validated
        for img_id in (self.images[0], self.images[1]):
            self.assertEqual(self.client.delete(reverse("gt-job-image-detail", args=[gt_id, img_id])).status_code, 204)
        empty_val = self.client.post(reverse("gt-job-validate", args=[gt_id]))
        self.assertEqual(empty_val.status_code, 400, empty_val.content)
        self.assertEqual(empty_val.json()["error"]["code"], "empty_ground_truth")

    def test_delete_ground_truth_preserves_original_images_jobs_and_regular_annotations(self):
        ann_job_id = self.create_job(3).json()["id"]
        gt_id = self.create_gt_job(image_ids=[self.images[0], self.images[1], self.images[3]]).json()["id"]

        # Create regular annotations + GT annotations on the same images
        reg_0 = self.add_regular_annotation(self.images[0]).json()["id"]
        reg_1 = self.add_regular_annotation(self.images[1]).json()["id"]
        self.add_gt_annotation(gt_id, self.images[0])
        self.add_gt_annotation(gt_id, self.images[1])
        self.add_gt_annotation(gt_id, self.images[3])

        snap_0_before = get_store().get(annotation_snapshot_key(self.task_id, self.images[0]))
        raw_files_before = set(get_store().keys(f"raw-images/{self.task_id}/"))

        # Annotation job cannot be deleted via GT delete
        bad_del = self.client.delete(reverse("job-detail", args=[ann_job_id]))
        self.assertEqual(bad_del.status_code, 400, bad_del.content)
        self.assertEqual(bad_del.json()["error"]["code"], "cannot_delete_annotation_job")

        # Outsider cannot delete GT job
        self.assertEqual(self.as_user(self.other).delete(reverse("job-detail", args=[gt_id])).status_code, 404)

        # Delete GT job
        deleted = self.client.delete(reverse("job-detail", args=[gt_id]))
        self.assertEqual(deleted.status_code, 204, deleted.content)

        # GT job, GroundTruthImage memberships, and GT annotations are all gone
        self.assertFalse(Job.objects.filter(pk=gt_id).exists())
        self.assertEqual(GroundTruthImage.objects.filter(job_id=gt_id).count(), 0)
        self.assertEqual(Annotation.objects.filter(task_id=self.task_id, is_ground_truth=True).count(), 0)

        # Original images, image files, annotation job, Image.job links, regular annotations & snapshots are 100% intact!
        self.assertEqual(Image.objects.filter(task_id=self.task_id).count(), 5)
        self.assertEqual(set(get_store().keys(f"raw-images/{self.task_id}/")), raw_files_before)
        self.assertTrue(Job.objects.filter(pk=ann_job_id).exists())
        self.assertEqual(Image.objects.filter(job_id=ann_job_id).count(), 3)
        self.assertEqual(
            {str(pk) for pk in Annotation.objects.filter(task_id=self.task_id, is_ground_truth=False).values_list("id", flat=True)},
            {reg_0, reg_1},
        )
        self.assertEqual(get_store().get(annotation_snapshot_key(self.task_id, self.images[0])), snap_0_before)

        # After deleting GT job, task can create a fresh GT job again
        recreated = self.create_gt_job(via_task=True, quantity=2)
        self.assertEqual(recreated.status_code, 201, recreated.content)
        self.assertEqual(self.client.delete(reverse("task-ground-truth", args=[self.task_id])).status_code, 204)
        self.assertEqual(self.client.delete(reverse("task-ground-truth", args=[self.task_id])).status_code, 404)
