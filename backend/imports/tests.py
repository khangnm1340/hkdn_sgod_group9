"""Import/export tests using small synthetic images only (spec section 8)."""

import io
import json
import zipfile
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient

from accounts.models import User
from annotations.models import Annotation
from datasets import repo
from datasets.models import Image, Job, Task
from imports.models import BackgroundRequest
from imports import rq, services
from store.db import now
from store.objects import get_store


def task_named(name):
    """The task document called ``name`` as ``.id`` / ``.doc`` (None if missing)."""
    d = Task.objects.filter(name=name).first()
    return SimpleNamespace(id=str(d.id), doc=repo.get_task(d.id)) if d else None


def anns_of(task):
    return [repo.annotation_doc(a) for a in Annotation.objects.filter(task_id=task.id).order_by("created_at", "n")]


def image_count(task):
    return Image.objects.filter(task_id=task.id).count()


def task_export_url(task):
    return reverse("task-detail", args=[task.id]) + "export/"


def task_annotations_import_url(task):
    return reverse("task-detail", args=[task.id]) + "annotations/import/"


def box(a):
    return (a["kind"], a["x1"], a["y1"], a["x2"], a["y2"], a["transcription"])


def png_bytes(w=100, h=80, fmt="PNG"):
    buf = io.BytesIO()
    PILImage.new("RGB", (w, h), (200, 30, 30)).save(buf, fmt)
    return buf.getvalue()


def make_zip(files: dict, annotations=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            entry = zipfile.ZipInfo(name)
            entry.filename = name  # Keep raw backslashes in fixtures, including on Windows.
            zf.writestr(entry, data)
        if annotations is not None:
            zf.writestr(
                "annotations.json",
                annotations if isinstance(annotations, (str, bytes)) else json.dumps(annotations),
            )
    return buf.getvalue()


def doc(images, annotations):
    return {"format": "annotation-platform", "version": 1,
            "images": images, "annotations": annotations}


class ImportExportBase(TestCase):
    def setUp(self):
        from store import objects
        self.settings_override = override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        objects.reset()
        self.addCleanup(objects.reset)
        self.user = User.objects.create_user(username="owner", email="owner@example.com", password="pw-12345-x")
        self.other = User.objects.create_user(username="other", email="other@example.com", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def create_task(self, name="Street Sign OCR", description=""):
        res = self.client.post(reverse("task-list"), {"name": name, "description": description}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        return task_named(name)

    def upload(self, task, content, filename="b.zip", client=None):
        return (client or self.client).post(
            reverse("task-dataset-import", args=[task.id]) + "?format=Label%20Space%201.0",
            {"file": SimpleUploadedFile(filename, content, "application/zip")}, format="multipart")

    def request_status(self, rq_id, client=None):
        res = (client or self.client).get(reverse("request-detail", args=[rq_id]))
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    def run_import(self, task, content, filename="b.zip"):
        res = self.upload(task, content, filename)
        self.assertEqual(res.status_code, 202, res.content)
        return self.request_status(res.json()["rq_id"])

    def validate(self, content):
        # Pure validation: no task, request, DB rows or files should be created.
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            return services.analyze_archive(zf, services.FMT_LABEL_SPACE).report()

    def import_good_task(self, name="Street Sign OCR", content=None):
        task = self.create_task(name)
        status = self.run_import(task, self.good_zip() if content is None else content)
        self.assertEqual(status["status"], "finished", status)
        return task_named(name)

    def good_zip(self):
        return make_zip(
            {"images/a.png": png_bytes(100, 80), "images/b.png": png_bytes(50, 50)},
            doc(
                [{"file_name": "images/a.png", "width": 100, "height": 80}],
                [
                    {"id": "1", "image_file_name": "images/a.png", "kind": "ocr",
                     "bbox": [10, 5, 40, 20], "transcription": "Xin chào – 你好"},
                    {"id": "2", "image_file_name": "images/a.png", "kind": "face",
                     "bbox": [60, 10, 30, 40]},
                ],
            ),
        )


class ValidateTests(ImportExportBase):
    def test_valid_zip_returns_summary(self):
        body = self.validate(self.good_zip())
        self.assertEqual(body["status"], "validated")
        self.assertEqual(body["summary"], {
            "images_found": 2, "annotations_found": 2, "ocr_regions": 1,
            "face_regions": 1, "errors_count": 0, "warnings_count": 0})
        self.assertEqual(Task.objects.count(), 0)
        self.assertEqual(Image.objects.count(), 0)
        self.assertEqual(Annotation.objects.count(), 0)

    def test_images_only_zip_is_valid(self):
        res = self.validate(make_zip({"images/a.jpg": png_bytes(10, 10, "JPEG")}))
        self.assertEqual(res["status"], "validated")

    def test_bbox_out_of_bounds_and_missing_image_are_reported(self):
        z = make_zip(
            {"images/a.png": png_bytes(100, 80)},
            doc([], [
                {"id": "1", "image_file_name": "images/a.png", "kind": "face", "bbox": [90, 0, 20, 10]},
                {"id": "2", "image_file_name": "images/missing-04.jpg", "kind": "face", "bbox": [0, 0, 5, 5]},
            ]),
        )
        body = self.validate(z)
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["summary"]["errors_count"], 2)
        self.assertIn("x2=110 > width=100", body["errors"][0]["message"])
        self.assertEqual(body["errors"][0]["location"], "annotations.json #1")
        self.assertIn("images/missing-04.jpg", body["errors"][1]["message"])
        self.assertEqual(Task.objects.count(), 0)

    def test_ocr_requires_transcription_and_face_forbids_it(self):
        z = make_zip(
            {"images/a.png": png_bytes()},
            doc([], [
                {"image_file_name": "images/a.png", "kind": "ocr", "bbox": [0, 0, 5, 5]},
                {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, 5, 5], "transcription": "x"},
            ]),
        )
        codes = [e["code"] for e in self.validate(z)["errors"]]
        self.assertEqual(codes, ["missing_transcription", "unexpected_transcription"])

    def test_zero_or_negative_bbox_rejected(self):
        z = make_zip({"images/a.png": png_bytes()}, doc([], [
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, 0, 5]},
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [-1, 0, 5, 5]},
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, "5", 5]},
        ]))
        self.assertEqual(self.validate(z)["summary"]["errors_count"], 3)

    def test_declared_dimensions_must_match_real_image(self):
        z = make_zip({"images/a.png": png_bytes(100, 80)},
                     doc([{"file_name": "images/a.png", "width": 999, "height": 80}], []))
        self.assertEqual(self.validate(z)["errors"][0]["code"], "dimension_mismatch")

    def test_wrong_format_marker(self):
        z = make_zip({"images/a.png": png_bytes()}, {"format": "coco", "version": 1})
        self.assertEqual(self.validate(z)["errors"][0]["code"], "invalid_format")

    def test_invalid_json(self):
        z = make_zip({"images/a.png": png_bytes()}, "{not json")
        self.assertEqual(self.validate(z)["errors"][0]["code"], "invalid_json")

    def test_corrupt_image_is_skipped_and_valid_images_are_imported(self):
        content = make_zip({"images/a.png": png_bytes(), "images/broken.jpg": b"not an image",
                            "notes.txt": b"keep this note out of the dataset"})
        body = self.validate(content)
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual(body["summary"]["images_found"], 1)
        self.assertEqual({item["code"] for item in body["warnings"]},
                         {"invalid_image_skipped", "unsupported_file_skipped"})
        self.assertEqual(image_count(self.import_good_task(content=content)), 1)

    def test_text_file_renamed_to_jpg_leaves_no_valid_images(self):
        body = self.validate(make_zip({"images/fake.jpg": b"this is not an image"}))
        self.assertEqual(body["status"], "failed")
        self.assertIn("no_images", [entry["code"] for entry in body["errors"]])
        self.assertEqual(body["warnings"][0]["code"], "invalid_image_skipped")

    def test_zip_of_a_folder_is_accepted(self):
        z = make_zip({"dataset/Screenshot 1.png": png_bytes(), "dataset/sub/Screenshot 2.png": png_bytes(),
                      "__MACOSX/dataset/._Screenshot 1.png": b"junk", "dataset/.DS_Store": b"junk"})
        body = self.validate(z)
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual(body["summary"]["images_found"], 2)
        task = self.import_good_task(content=z)
        self.assertEqual(image_count(task), 2)

    def test_annotations_in_wrapped_folder_match_by_path_or_name(self):
        z = make_zip({"dataset/images/a.png": png_bytes(100, 80), "dataset/b.png": png_bytes(50, 50),
                      "dataset/annotations.json": json.dumps(doc([], [
                          {"image_file_name": "images/a.png", "kind": "face", "bbox": [1, 1, 5, 5]},
                          {"image_file_name": "b.png", "kind": "face", "bbox": [1, 1, 5, 5]}]))})
        body = self.validate(z)
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual(body["summary"]["annotations_found"], 2)

    def test_zip_without_images_still_fails(self):
        body = self.validate(make_zip({"readme.txt": b"x"}))
        self.assertIn("no_images", [e["code"] for e in body["errors"]])

    def test_path_traversal_rejected_and_staging_cleaned(self):
        task = self.create_task()
        status = self.run_import(task, make_zip({"images/../evil.png": png_bytes()}))
        self.assertEqual(status["status"], "failed")
        self.assertIn("unsafe_path", [e["code"] for e in status["report"]["errors"]])
        self.assertEqual(image_count(task), 0)
        self.assertEqual(Annotation.objects.count(), 0)
        self.assertEqual(get_store().keys(), [])
        self.assertIsNone(BackgroundRequest.objects.get(pk=status["id"]).staged_key)

    def test_absolute_and_backslash_paths_rejected(self):
        for name in ("/etc/passwd.png", "images\\evil.png", "C:/x.png"):
            with self.subTest(name=name):
                body = self.validate(make_zip({name: png_bytes()}))
                self.assertEqual(body["status"], "failed")
                self.assertIn("unsafe_path", [e["code"] for e in body["errors"]])

    def test_not_a_zip_fails_background_request(self):
        task = self.create_task()
        status = self.run_import(task, b"definitely not a zip")
        self.assertEqual(status["status"], "failed")
        self.assertEqual(image_count(task), 0)
        self.assertEqual(get_store().keys(), [])

    def test_duplicate_entry_names(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("images/a.png", png_bytes())
            zf.writestr("images/A.png", png_bytes())
        body = self.validate(buf.getvalue())
        self.assertIn("duplicate_path", [e["code"] for e in body["errors"]])

    @override_settings(IMPORT_MAX_FILES=2)
    def test_too_many_files(self):
        z = make_zip({f"images/{i}.png": png_bytes(5, 5) for i in range(3)})
        self.assertIn("too_many_files", [e["code"] for e in self.validate(z)["errors"]])

    @override_settings(IMPORT_MAX_ZIP_BYTES=100)
    def test_archive_size_limit(self):
        task = self.create_task()
        res = self.upload(task, self.good_zip())
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "archive_too_large")
        self.assertEqual(BackgroundRequest.objects.count(), 0)

    def test_task_name_required(self):
        res = self.client.post(reverse("task-list"), {"name": "  "}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Task.objects.count(), 0)

    def test_requires_authentication(self):
        task = self.create_task()
        res = self.upload(task, self.good_zip(), client=APIClient())
        self.assertEqual(res.status_code, 403)
        self.assertEqual(BackgroundRequest.objects.count(), 0)


class BackgroundImportTests(ImportExportBase):
    def test_import_creates_images_annotations_with_request_id(self):
        task = self.create_task()
        status = self.run_import(task, self.good_zip())
        self.assertEqual(status["status"], "finished", status)
        self.assertEqual(status["result_id"], task.id)
        self.assertEqual(Task.objects.get(pk=task.id).created_by_id, self.user.id)
        self.assertEqual(image_count(task), 2)
        self.assertEqual(Annotation.objects.filter(task_id=task.id).count(), 2)
        ocr = repo.annotation_doc(Annotation.objects.get(task_id=task.id, kind="ocr"))
        self.assertEqual(ocr["transcription"], "Xin chào – 你好")
        self.assertEqual((ocr["x1"], ocr["y1"], ocr["x2"], ocr["y2"]), (10, 5, 50, 25))
        self.assertIsNone(Annotation.objects.get(task_id=task.id, kind="face").transcription)
        self.assertEqual(set(Image.objects.filter(task_id=task.id).values_list("import_request_id", flat=True)), {status["id"]})
        self.assertEqual(set(Annotation.objects.filter(task_id=task.id).values_list("import_request_id", flat=True)), {status["id"]})
        self.assertEqual(len(get_store().keys(f"raw-images/{task.id}/")), 2)
        self.assertEqual(len(get_store().keys(f"annotations/{task.id}/")), 2)
        self.assertEqual(get_store().keys("raw-images/staging/"), [])
        self.assertIsNone(BackgroundRequest.objects.get(pk=status["id"]).staged_key)

    def test_finished_request_cannot_run_twice(self):
        task = self.create_task()
        status = self.run_import(task, self.good_zip())
        self.assertEqual(status["status"], "finished", status)
        rq.run_import(status["id"])
        self.assertEqual(image_count(task), 2)
        self.assertEqual(Annotation.objects.filter(task_id=task.id).count(), 2)
        self.assertEqual(Task.objects.count(), 1)

    def test_second_import_keeps_existing_task_and_data(self):
        task = self.import_good_task()
        z = make_zip({"images/a.png": png_bytes()},
                     doc([], [{"image_file_name": "nope.png", "kind": "face", "bbox": [0, 0, 1, 1]}]))
        before_images = set(Image.objects.filter(task_id=task.id).values_list("pk", flat=True))
        before_annotations = anns_of(task)
        before_requests = BackgroundRequest.objects.count()
        before_keys = set(get_store().keys())

        # An existing task must reject even a valid dataset before enqueueing.
        for content in (z, self.good_zip()):
            with self.subTest(valid_archive=content is not z):
                res = self.upload(task, content)
                self.assertEqual(res.status_code, 409, res.content)
                self.assertEqual(res.json()["error"]["code"], "task_has_images")
                self.assertEqual(BackgroundRequest.objects.count(), before_requests)
                self.assertEqual(Task.objects.count(), 1)
                self.assertEqual(image_count(task), 2)
                self.assertEqual(set(Image.objects.filter(task_id=task.id).values_list("pk", flat=True)),
                                 before_images)
                self.assertEqual(anns_of(task), before_annotations)
                self.assertEqual(set(get_store().keys()), before_keys)

    def test_expired_request_removed_without_deleting_imported_data(self):
        task = self.create_task()
        status = self.run_import(task, self.good_zip())
        self.assertEqual(status["status"], "finished", status)
        BackgroundRequest.objects.filter(pk=status["id"]).update(expiry_date=now() - timedelta(minutes=1))
        rq.purge_expired()
        self.assertEqual(self.client.get(reverse("request-detail", args=[status["id"]])).status_code, 404)
        self.assertEqual(image_count(task), 2)
        self.assertEqual(len(anns_of(task)), 2)
        self.assertEqual(set(Image.objects.filter(task_id=task.id).values_list("import_request_id", flat=True)), {status["id"]})

    def test_other_user_cannot_see_or_cancel_request_or_import(self):
        task = self.create_task()
        status = self.run_import(task, self.good_zip())
        intruder = APIClient()
        intruder.force_authenticate(self.other)
        self.assertEqual(intruder.get(reverse("request-detail", args=[status["id"]])).status_code, 404)
        self.assertEqual(intruder.post(reverse("request-cancel", args=[status["id"]])).status_code, 404)
        self.assertEqual(self.upload(task, self.good_zip(), client=intruder).status_code, 404)

    def test_detail_returns_report(self):
        task = self.create_task()
        status = self.run_import(task, self.good_zip())
        self.assertEqual(status["status"], "finished")
        self.assertEqual(status["report"]["status"], "validated")
        self.assertEqual(status["report"]["summary"]["images_found"], 2)

    def test_failure_rolls_back_images_and_annotations_and_removes_files(self):
        task = self.create_task()
        with mock.patch("datasets.repo.insert_annotations", side_effect=RuntimeError("boom")):
            status = self.run_import(task, self.good_zip())
        self.assertEqual(status["status"], "failed")
        self.assertEqual(Task.objects.count(), 1)  # created before import
        self.assertEqual(Image.objects.count(), 0)
        self.assertEqual(Annotation.objects.count(), 0)
        self.assertEqual(get_store().keys(), [])
        retry = self.run_import(task, self.good_zip())
        self.assertEqual(retry["status"], "finished", retry)
        self.assertEqual(image_count(task), 2)


class ExportTests(ImportExportBase):
    def import_good(self):
        return self.import_good_task()

    def read_export(self, task):
        res = self.client.get(task_export_url(task))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/zip")
        self.assertIn("street-sign-ocr.zip", res["Content-Disposition"])
        return res, zipfile.ZipFile(io.BytesIO(b"".join(res.streaming_content)))

    def test_export_layout_and_content(self):
        task = self.import_good()
        _, zf = self.read_export(task)
        names = zf.namelist()
        self.assertIn("annotations.json", names)
        imgs = [n for n in names if n.startswith("images/")]
        self.assertEqual(len(imgs), 2)
        for n in imgs:  # "<uuid>_<original name>"
            self.assertRegex(n, r"^images/[0-9a-f-]{36}_[ab]\.png$")
        data = json.loads(zf.read("annotations.json"))
        self.assertEqual((data["format"], data["version"]), ("annotation-platform", 1))
        self.assertEqual(len(data["images"]), 2)
        ocr = next(a for a in data["annotations"] if a["kind"] == "ocr")
        self.assertEqual(ocr["bbox"], [10, 5, 40, 20])
        self.assertEqual(ocr["transcription"], "Xin chào – 你好")
        face = next(a for a in data["annotations"] if a["kind"] == "face")
        self.assertNotIn("transcription", face)

    def test_round_trip_preserves_geometry_and_text(self):
        task = self.import_good()
        res = self.client.get(task_export_url(task))
        self.assertEqual(res.status_code, 200)
        exported = b"".join(res.streaming_content)
        copy = self.import_good_task("Round trip", exported)
        self.assertEqual(sorted(box(a) for a in anns_of(task)), sorted(box(a) for a in anns_of(copy)))
        self.assertEqual(image_count(copy), image_count(task))

    def test_same_filenames_do_not_collide(self):
        z = make_zip({"images/x/a.png": png_bytes(10, 10), "images/y/a.png": png_bytes(12, 12)})
        task = self.import_good_task(content=z)
        _, zf = self.read_export(task)
        self.assertEqual(len([n for n in zf.namelist() if n.startswith("images/")]), 2)

    def test_outsider_gets_404(self):
        task = self.import_good()
        outsider = APIClient()
        outsider.force_authenticate(self.other)
        self.assertEqual(outsider.get(task_export_url(task)).status_code, 404)

    def test_task_creator_can_export(self):
        task = self.import_good()
        self.assertEqual(self.client.get(task_export_url(task)).status_code, 200)

    @override_settings(EXPORT_MAX_BYTES=10)
    def test_export_size_limit(self):
        task = self.import_good()
        res = self.client.get(task_export_url(task))
        self.assertEqual(res.status_code, 413)
        self.assertEqual(res.json()["error"]["code"], "export_too_large")

    def test_requires_authentication(self):
        task = self.import_good()
        res = APIClient().get(task_export_url(task))
        self.assertEqual(res.status_code, 403)


class TaskListTests(ImportExportBase):
    def test_list_shows_created_tasks_and_hides_private_tasks_with_counts(self):
        self.import_good_task("Mine")
        repo.create_task("Private", "", self.other.id)
        body = self.client.get(reverse("task-list")).json()
        self.assertEqual(body["count"], 1)
        row = body["results"][0]
        self.assertEqual((row["name"], row["image_count"], row["can_manage"]), ("Mine", 2, True))
        self.assertGreater(row["total_size_bytes"], 0)


# ---------------------------------------------------------------------------
# CVAT-style additions: annotation-only export/import, loose files, description
# ---------------------------------------------------------------------------


class TaskMaker:
    def make_task(self, name="Street Sign OCR"):
        return self.import_good_task(name)

    def as_user(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def post_annotations(self, task, payload, mode=None, client=None, name="annotations.json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        data = {"file": SimpleUploadedFile(name, raw, "application/json")}
        if mode:
            data["mode"] = mode
        return (client or self.client).post(
            task_annotations_import_url(task), data, format="multipart")


class AnnotationExportTests(TaskMaker, ImportExportBase):
    def test_export_annotations_only_returns_json_without_images(self):
        task = self.make_task()
        res = self.client.get(task_export_url(task), {"include_images": "false"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/json")
        self.assertIn("street-sign-ocr-annotations.json", res["Content-Disposition"])
        data = json.loads(res.content)
        self.assertEqual((data["format"], data["version"]), ("annotation-platform", 1))
        self.assertEqual(len(data["images"]), 2)
        self.assertEqual(len(data["annotations"]), 2)

    def test_annotation_export_requires_creator_access(self):
        task = self.make_task()
        res = self.as_user(self.other).get(task_export_url(task), {"include_images": "false"})
        self.assertEqual(res.status_code, 404)


class AnnotationImportTests(TaskMaker, ImportExportBase):
    def exported(self, task):
        res = self.client.get(task_export_url(task), {"include_images": "false"})
        return json.loads(res.content)

    def test_merge_skips_exact_duplicates(self):
        task = self.make_task()
        res = self.post_annotations(task, self.exported(task))
        body = res.json()
        self.assertEqual(res.status_code, 200)
        self.assertEqual((body["status"], body["added"], body["skipped_duplicates"], body["deleted"]),
                         ("imported", 0, 2, 0))
        self.assertEqual(len(anns_of(task)), 2)

    def test_merge_adds_new_annotation_matched_by_original_filename(self):
        task = self.make_task()
        extra = doc([], [{"image_file_name": "a.png", "kind": "ocr", "bbox": [1, 1, 10, 10],
                          "transcription": "mới"}])
        body = self.post_annotations(task, extra, mode="merge").json()
        self.assertEqual((body["status"], body["added"]), ("imported", 1))
        self.assertEqual(len(anns_of(task)), 3)

    def test_replace_deletes_existing_first(self):
        task = self.make_task()
        extra = doc([], [{"image_file_name": "images/b.png", "kind": "face", "bbox": [0, 0, 20, 20]}])
        body = self.post_annotations(task, extra, mode="replace").json()
        self.assertEqual((body["status"], body["added"], body["deleted"]), ("imported", 1, 2))
        left = anns_of(task)
        self.assertEqual(len(left), 1)
        self.assertEqual(Image.objects.get(pk=left[0]["image_id"]).original_filename, "b.png")

    def test_invalid_file_changes_nothing(self):
        task = self.make_task()
        bad = doc([], [{"image_file_name": "ghost.png", "kind": "face", "bbox": [0, 0, 5, 5]}])
        body = self.post_annotations(task, bad, mode="replace").json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["errors"][0]["code"], "missing_image")
        self.assertEqual(len(anns_of(task)), 2)  # replace did not run

    def test_bbox_checked_against_stored_image_size(self):
        task = self.make_task()
        bad = doc([], [{"image_file_name": "a.png", "kind": "face", "bbox": [90, 0, 30, 10]}])
        body = self.post_annotations(task, bad).json()
        self.assertEqual(body["status"], "failed")
        self.assertIn("x2=120 > width=100", body["errors"][0]["message"])

    def test_ambiguous_filename_is_rejected(self):
        z = make_zip({"images/x/a.png": png_bytes(10, 10), "images/y/a.png": png_bytes(10, 10)})
        task = self.import_good_task("Dup names", z)
        body = self.post_annotations(task, doc([], [{"image_file_name": "a.png", "kind": "face", "bbox": [0, 0, 5, 5]}])).json()
        self.assertEqual(body["status"], "failed")

    def test_only_task_creator_can_import_annotations(self):
        task = self.make_task()
        payload = self.exported(task)
        self.assertEqual(self.post_annotations(task, payload, client=self.as_user(self.other)).status_code, 404)
        self.assertEqual(self.post_annotations(task, payload, client=self.client).status_code, 200)

    def test_outsider_gets_404_and_bad_inputs_400(self):
        task = self.make_task()
        self.assertEqual(self.post_annotations(task, {}, client=self.as_user(self.other)).status_code, 404)
        self.assertEqual(self.post_annotations(task, self.exported(task), mode="wipe").status_code, 400)
        res = self.client.post(task_annotations_import_url(task), {}, format="multipart")
        self.assertEqual(res.status_code, 400)

    def test_not_json_is_reported_as_failed(self):
        task = self.make_task()
        body = self.post_annotations(task, b"{oops").json()
        self.assertEqual((body["status"], body["errors"][0]["code"]), ("failed", "invalid_json"))


class CreateTaskFlowTests(TaskMaker, ImportExportBase):
    def test_segment_size_splits_direct_upload_and_zip_import(self):
        for import_zip in (False, True):
            with self.subTest(import_zip=import_zip):
                response = self.client.post(reverse("task-list"), {
                    "name": f"Auto split {import_zip}", "segment_size": 2,
                    "annotation_color": "#12AB34",
                }, format="json")
                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(response.json()["segment_size"], 2)
                self.assertEqual(response.json()["annotation_color"], "#12AB34")
                task = SimpleNamespace(id=response.json()["id"])
                files = {f"{i}.png": png_bytes() for i in range(5)}
                if import_zip:
                    status = self.run_import(task, make_zip(files))
                    self.assertEqual(status["status"], "finished", status)
                else:
                    upload = self.client.post(reverse("task-images", args=[task.id]), {
                        "files": [SimpleUploadedFile(name, data, "image/png") for name, data in files.items()],
                    }, format="multipart")
                    self.assertEqual(upload.status_code, 201, upload.content)
                jobs = Job.objects.filter(task_id=task.id).order_by("seq")
                self.assertEqual(list(jobs.values_list("quantity", "mode")),
                                 [(2, "manual"), (2, "manual"), (1, "manual")])
                self.assertEqual(list(Image.objects.filter(task_id=task.id).order_by("order").values_list(
                    "job__seq", flat=True)), [1, 1, 2, 2, 3])
                detail = self.client.get(reverse("task-detail", args=[task.id])).json()
                self.assertEqual(detail["annotation_color"], "#12AB34")
                job_detail = self.client.get(reverse("job-detail", args=[jobs.first().id])).json()
                self.assertEqual(job_detail["task"]["annotation_color"], "#12AB34")
                self.assertEqual((detail["segment_size"], detail["job_count"], detail["unassigned_count"]), (2, 3, 0))

    def test_task_rejects_invalid_segment_size(self):
        for segment_size in (0, 101, 1.5):
            response = self.client.post(reverse("task-list"), {
                "name": "Invalid segment", "segment_size": segment_size,
            }, format="json")
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(Task.objects.filter(name="Invalid segment").exists())

    def test_task_rejects_invalid_annotation_color(self):
        response = self.client.post(reverse("task-list"), {
            "name": "Invalid color", "annotation_color": "rgb(1, 2, 3)",
        }, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(Task.objects.filter(name="Invalid color").exists())

    def upload_loose(self, task, files):
        return self.client.post(reverse("task-dataset-import", args=[task.id]), {"files": files}, format="multipart")

    def test_multiple_loose_files_rejected_use_zip_instead(self):
        task = self.create_task()
        files = [SimpleUploadedFile("a.png", png_bytes(), "image/png"),
                 SimpleUploadedFile("b.jpg", png_bytes(40, 40, "JPEG"), "image/jpeg"),
                 SimpleUploadedFile("labels.json", b"{}", "application/json")]
        res = self.upload_loose(task, files)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(image_count(task), 0)
        self.assertEqual(BackgroundRequest.objects.count(), 0)

    def test_unsupported_loose_file_is_rejected(self):
        task = self.create_task()
        res = self.upload_loose(task, [SimpleUploadedFile("notes.txt", b"hi", "text/plain")])
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "unsupported_file")

    def test_single_image_without_json_imports_no_annotations(self):
        task = self.create_task()
        res = self.upload_loose(task, [SimpleUploadedFile("a.png", png_bytes(), "image/png")])
        self.assertEqual(res.status_code, 202, res.content)
        status = self.request_status(res.json()["rq_id"])
        self.assertEqual(status["status"], "finished", status)
        self.assertEqual(image_count(task), 1)
        self.assertEqual(len(anns_of(task)), 0)

    def test_create_task_saves_description(self):
        task = self.create_task("With desc", "Biển báo đường phố")
        self.assertEqual(task.doc["description"], "Biển báo đường phố")

    def test_list_has_annotation_count_and_search(self):
        self.make_task("Street Sign OCR")
        self.make_task("License Plate")
        body = self.client.get(reverse("task-list"), {"search": "street"}).json()
        self.assertEqual(body["count"], 1)
        row = body["results"][0]
        self.assertEqual((row["image_count"], row["annotation_count"]), (2, 2))
        self.assertGreater(row["total_size_bytes"], 0)
