"""Import/export tests using small synthetic images only (spec section 8)."""

import io
import json
import zipfile
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient
from django.test import TestCase

from accounts.models import User
from datasets import repo
from annotations.models import Annotation
from datasets.models import Dataset, Media
from imports.models import ImportBatch
from store.db import now
from store.objects import get_store


def ds_named(name):
    """The dataset document called ``name`` as ``.id`` / ``.doc`` (None if missing)."""
    d = Dataset.objects.filter(name=name).first()
    return SimpleNamespace(id=str(d.id), doc=repo.get_dataset(d.id)) if d else None


def anns_of(ds):
    return [repo.annotation_doc(a) for a in Annotation.objects.filter(dataset_id=ds.id).order_by("created_at", "n")]


def media_count(ds):
    return Media.objects.filter(dataset_id=ds.id).count()


def add_member(ds, user, role):
    repo.add_member(ds.id, user.id, role, None)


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
            zf.writestr(name, data)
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
        self.user = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.other = User.objects.create_user("other@example.com", "pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def validate(self, content, name="Batch", filename="b.zip"):
        return self.client.post(
            reverse("import-validate"),
            {"file": SimpleUploadedFile(filename, content, "application/zip"),
             "dataset_name": name},
            format="multipart",
        )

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
        res = self.validate(self.good_zip())
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "validated")
        self.assertEqual(body["summary"], {
            "images_found": 2, "annotations_found": 2, "ocr_regions": 1,
            "face_regions": 1, "errors_count": 0, "warnings_count": 0})
        self.assertEqual(Dataset.objects.count(), 0)  # nothing created yet

    def test_images_only_zip_is_valid(self):
        res = self.validate(make_zip({"images/a.jpg": png_bytes(10, 10, "JPEG")}))
        self.assertEqual(res.json()["status"], "validated")

    def test_bbox_out_of_bounds_and_missing_image_are_reported(self):
        z = make_zip(
            {"images/a.png": png_bytes(100, 80)},
            doc([], [
                {"id": "1", "image_file_name": "images/a.png", "kind": "face", "bbox": [90, 0, 20, 10]},
                {"id": "2", "image_file_name": "images/missing-04.jpg", "kind": "face", "bbox": [0, 0, 5, 5]},
            ]),
        )
        body = self.validate(z).json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["summary"]["errors_count"], 2)
        self.assertIn("x2=110 > width=100", body["errors"][0]["message"])
        self.assertEqual(body["errors"][0]["location"], "annotations.json #1")
        self.assertIn("images/missing-04.jpg", body["errors"][1]["message"])
        self.assertEqual(Dataset.objects.count(), 0)

    def test_ocr_requires_transcription_and_face_forbids_it(self):
        z = make_zip(
            {"images/a.png": png_bytes()},
            doc([], [
                {"image_file_name": "images/a.png", "kind": "ocr", "bbox": [0, 0, 5, 5]},
                {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, 5, 5], "transcription": "x"},
            ]),
        )
        codes = [e["code"] for e in self.validate(z).json()["errors"]]
        self.assertEqual(codes, ["missing_transcription", "unexpected_transcription"])

    def test_zero_or_negative_bbox_rejected(self):
        z = make_zip({"images/a.png": png_bytes()}, doc([], [
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, 0, 5]},
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [-1, 0, 5, 5]},
            {"image_file_name": "images/a.png", "kind": "face", "bbox": [0, 0, "5", 5]},
        ]))
        self.assertEqual(self.validate(z).json()["summary"]["errors_count"], 3)

    def test_declared_dimensions_must_match_real_image(self):
        z = make_zip({"images/a.png": png_bytes(100, 80)},
                     doc([{"file_name": "images/a.png", "width": 999, "height": 80}], []))
        self.assertEqual(self.validate(z).json()["errors"][0]["code"], "dimension_mismatch")

    def test_wrong_format_marker(self):
        z = make_zip({"images/a.png": png_bytes()}, {"format": "coco", "version": 1})
        self.assertEqual(self.validate(z).json()["errors"][0]["code"], "invalid_format")

    def test_invalid_json(self):
        z = make_zip({"images/a.png": png_bytes()}, "{not json")
        self.assertEqual(self.validate(z).json()["errors"][0]["code"], "invalid_json")

    def test_text_file_renamed_to_jpg_rejected(self):
        res = self.validate(make_zip({"images/fake.jpg": b"this is not an image"}))
        body = res.json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["errors"][0]["code"], "invalid_image")

    def test_zip_of_a_folder_is_accepted(self):
        # Zipping the folder itself ("dataset/...") instead of its contents.
        z = make_zip({"dataset/Screenshot 1.png": png_bytes(), "dataset/sub/Screenshot 2.png": png_bytes(),
                      "__MACOSX/dataset/._Screenshot 1.png": b"junk", "dataset/.DS_Store": b"junk"})
        body = self.validate(z).json()
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual(body["summary"]["images_found"], 2)
        iid = body["import_id"]
        self.assertEqual(self.client.post(reverse("import-confirm", args=[iid])).status_code, 201)

    def test_annotations_in_wrapped_folder_match_by_path_or_name(self):
        z = make_zip({"dataset/images/a.png": png_bytes(100, 80), "dataset/b.png": png_bytes(50, 50),
                      "dataset/annotations.json": json.dumps(doc([], [
                          {"image_file_name": "images/a.png", "kind": "face", "bbox": [1, 1, 5, 5]},
                          {"image_file_name": "b.png", "kind": "face", "bbox": [1, 1, 5, 5]}]))})
        body = self.validate(z).json()
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual(body["summary"]["annotations_found"], 2)

    def test_unsupported_file_and_missing_images_dir(self):
        body = self.validate(make_zip({"images/a.png": png_bytes(), "notes.txt": b"x"})).json()
        self.assertEqual(body["errors"][0]["code"], "unsupported_file")
        body = self.validate(make_zip({"readme.txt": b"x"})).json()
        self.assertIn("no_images", [e["code"] for e in body["errors"]])

    def test_path_traversal_rejected_with_400_and_nothing_staged(self):
        res = self.validate(make_zip({"images/../evil.png": png_bytes()}))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "unsafe_path")
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_absolute_and_backslash_paths_rejected(self):
        for name in ("/etc/passwd.png", "images\\evil.png", "C:/x.png"):
            res = self.validate(make_zip({name: png_bytes()}))
            self.assertEqual(res.status_code, 400, name)

    def test_not_a_zip_is_400(self):
        res = self.validate(b"definitely not a zip")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "invalid_archive")

    def test_duplicate_entry_names(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("images/a.png", png_bytes())
            zf.writestr("images/A.png", png_bytes())
        body = self.validate(buf.getvalue()).json()
        self.assertIn("duplicate_path", [e["code"] for e in body["errors"]])

    @override_settings(IMPORT_MAX_FILES=2)
    def test_too_many_files(self):
        z = make_zip({f"images/{i}.png": png_bytes(5, 5) for i in range(3)})
        self.assertEqual(self.validate(z).status_code, 400)

    @override_settings(IMPORT_MAX_ZIP_BYTES=100)
    def test_archive_size_limit(self):
        self.assertEqual(self.validate(self.good_zip()).status_code, 400)

    def test_dataset_name_required(self):
        res = self.validate(self.good_zip(), name="  ")
        self.assertEqual(res.status_code, 400)

    def test_requires_authentication(self):
        res = APIClient().post(reverse("import-validate"), {}, format="multipart")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()["error"]["code"], "not_authenticated")


class ConfirmTests(ImportExportBase):
    def test_confirm_creates_dataset_owner_images_annotations(self):
        iid = self.validate(self.good_zip(), name="Street Sign OCR").json()["import_id"]
        res = self.client.post(reverse("import-confirm", args=[iid]))
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["image_count"], 2)
        ds = ds_named("Street Sign OCR")
        self.assertEqual(repo.role_of(ds.doc, self.user.id), "owner")
        self.assertEqual(media_count(ds), 2)
        ocr = repo.annotation_doc(Annotation.objects.filter(kind="ocr").first())
        self.assertEqual(ocr["transcription"], "Xin chào – 你好")
        self.assertEqual((ocr["x1"], ocr["y1"], ocr["x2"], ocr["y2"]), (10, 5, 50, 25))
        self.assertIsNone(Annotation.objects.filter(kind="face").first().transcription)
        # images are in storage/raw-images/<id>/, the staged ZIP is gone
        store = get_store()
        self.assertEqual(len(store.keys(f"raw-images/{ds.id}/")), 2)       # folder raw-images
        self.assertEqual(len(store.keys(f"annotations/{ds.id}/")), 2)      # JSON copy per image
        self.assertEqual(store.keys("raw-images/staging/"), [])
        batch = ImportBatch.objects.get(pk=iid)
        self.assertEqual((batch.status, batch.staged_key, str(batch.dataset_id)), ("imported", None, ds.id))
        # an image with annotations starts as "pending", one without as "unlabeled"
        states = sorted(Media.objects.filter(dataset_id=ds.id).values_list("review_status", flat=True))
        self.assertEqual(states, ["pending", "unlabeled"])

    def test_confirm_twice_is_conflict(self):
        iid = self.validate(self.good_zip()).json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        res = self.client.post(reverse("import-confirm", args=[iid]))
        self.assertEqual(res.status_code, 409)
        self.assertEqual(Dataset.objects.count(), 1)

    def test_failed_batch_cannot_be_confirmed(self):
        z = make_zip({"images/a.png": png_bytes()},
                     doc([], [{"image_file_name": "nope.png", "kind": "face", "bbox": [0, 0, 1, 1]}]))
        iid = self.validate(z).json()["import_id"]
        res = self.client.post(reverse("import-confirm", args=[iid]))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "not_validated")
        self.assertEqual(Dataset.objects.count(), 0)

    def test_expired_batch_cannot_be_confirmed(self):
        iid = self.validate(self.good_zip()).json()["import_id"]
        ImportBatch.objects.filter(pk=iid).update(expires_at=now() - timedelta(minutes=1))
        res = self.client.post(reverse("import-confirm", args=[iid]))
        self.assertEqual(res.json()["error"]["code"], "import_expired")

    def test_other_user_cannot_see_or_confirm_batch(self):
        iid = self.validate(self.good_zip()).json()["import_id"]
        intruder = APIClient()
        intruder.force_authenticate(self.other)
        self.assertEqual(intruder.get(reverse("import-detail", args=[iid])).status_code, 404)
        self.assertEqual(intruder.post(reverse("import-confirm", args=[iid])).status_code, 404)

    def test_detail_returns_report(self):
        iid = self.validate(self.good_zip()).json()["import_id"]
        body = self.client.get(reverse("import-detail", args=[iid])).json()
        self.assertEqual(body["status"], "validated")
        self.assertEqual(body["summary"]["images_found"], 2)

    def test_failure_during_creation_leaves_no_partial_dataset(self):
        iid = self.validate(self.good_zip()).json()["import_id"]
        # inserting the annotations fails after the dataset and media rows were written:
        # the transaction is rolled back and the image files are deleted
        with mock.patch("datasets.repo.insert_annotations", side_effect=RuntimeError("boom")):
            res = self.client.post(reverse("import-confirm", args=[iid]))
        self.assertEqual(res.status_code, 500)
        self.assertEqual(Dataset.objects.count(), 0)
        self.assertEqual(Media.objects.count(), 0)
        self.assertEqual([k for k in get_store().keys("raw-images/") if "/staging/" not in k], [])  # images removed
        self.assertEqual(ImportBatch.objects.get(pk=iid).status, "validated")
        # and the batch can still be confirmed afterwards
        self.assertEqual(self.client.post(reverse("import-confirm", args=[iid])).status_code, 201)


class ExportTests(ImportExportBase):
    def import_good(self):
        iid = self.validate(self.good_zip(), name="Street Sign OCR").json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        return ds_named("Street Sign OCR")

    def read_export(self, ds):
        res = self.client.get(reverse("dataset-export", args=[ds.id]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/zip")
        self.assertIn("street-sign-ocr.zip", res["Content-Disposition"].lower())
        return res, zipfile.ZipFile(io.BytesIO(b"".join(res.streaming_content)))

    def test_export_layout_and_content(self):
        ds = self.import_good()
        _, zf = self.read_export(ds)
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
        ds = self.import_good()
        res = self.client.get(reverse("dataset-export", args=[ds.id]))
        exported = b"".join(res.streaming_content)
        iid = self.validate(exported, name="Round trip").json()
        self.assertEqual(iid["status"], "validated", iid["errors"])
        self.client.post(reverse("import-confirm", args=[iid["import_id"]]))
        before = sorted(box(a) for a in anns_of(ds))
        copy = ds_named("Round trip")
        after = sorted(box(a) for a in anns_of(copy))
        self.assertEqual(before, after)
        self.assertEqual(media_count(copy), media_count(ds))

    def test_same_filenames_do_not_collide(self):
        z = make_zip({"images/x/a.png": png_bytes(10, 10), "images/y/a.png": png_bytes(12, 12)})
        iid = self.validate(z, name="Street Sign OCR").json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        ds = ds_named("Street Sign OCR")
        _, zf = self.read_export(ds)
        self.assertEqual(len([n for n in zf.namelist() if n.startswith("images/")]), 2)

    def test_non_member_gets_404(self):
        ds = self.import_good()
        outsider = APIClient()
        outsider.force_authenticate(self.other)
        self.assertEqual(outsider.get(reverse("dataset-export", args=[ds.id])).status_code, 404)

    def test_every_role_can_export(self):
        ds = self.import_good()
        for role in ("annotator", "reviewer"):
            u = User.objects.create_user(f"{role}@example.com", "pw-12345-x")
            add_member(ds, u, role)
            c = APIClient()
            c.force_authenticate(u)
            self.assertEqual(c.get(reverse("dataset-export", args=[ds.id])).status_code, 200)

    @override_settings(EXPORT_MAX_BYTES=10)
    def test_export_size_limit(self):
        ds = self.import_good()
        res = self.client.get(reverse("dataset-export", args=[ds.id]))
        self.assertEqual(res.status_code, 413)
        self.assertEqual(res.json()["error"]["code"], "export_too_large")

    def test_requires_authentication(self):
        ds = self.import_good()
        res = APIClient().get(reverse("dataset-export", args=[ds.id]))
        self.assertEqual(res.status_code, 401)


class DatasetListTests(ImportExportBase):
    def test_list_shows_only_member_datasets_with_counts(self):
        iid = self.validate(self.good_zip(), name="Mine").json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        repo.create_dataset("Private", "", self.other.id)
        body = self.client.get(reverse("dataset-list")).json()
        self.assertEqual(body["count"], 1)
        row = body["results"][0]
        self.assertEqual((row["name"], row["image_count"], row["current_user_role"]), ("Mine", 2, "owner"))
        self.assertGreater(row["total_size_bytes"], 0)


# ---------------------------------------------------------------------------
# CVAT-style additions: annotation-only export/import, loose files, description
# ---------------------------------------------------------------------------


class DatasetMaker:
    def make_dataset(self, name="Street Sign OCR"):
        iid = self.validate(self.good_zip(), name=name).json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        return ds_named(name)

    def as_user(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def post_annotations(self, ds, payload, mode=None, client=None, name="annotations.json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        data = {"file": SimpleUploadedFile(name, raw, "application/json")}
        if mode:
            data["mode"] = mode
        return (client or self.client).post(
            reverse("dataset-annotations-import", args=[ds.id]), data, format="multipart")


class AnnotationExportTests(DatasetMaker, ImportExportBase):
    def test_export_annotations_only_returns_json_without_images(self):
        ds = self.make_dataset()
        res = self.client.get(reverse("dataset-export", args=[ds.id]), {"include_images": "false"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/json")
        self.assertIn("street-sign-ocr-annotations.json", res["Content-Disposition"].lower())
        data = json.loads(res.content)
        self.assertEqual((data["format"], data["version"]), ("annotation-platform", 1))
        self.assertEqual(len(data["images"]), 2)
        self.assertEqual(len(data["annotations"]), 2)

    def test_annotation_export_requires_membership(self):
        ds = self.make_dataset()
        res = self.as_user(self.other).get(reverse("dataset-export", args=[ds.id]), {"include_images": "false"})
        self.assertEqual(res.status_code, 404)


class AnnotationImportTests(DatasetMaker, ImportExportBase):
    def exported(self, ds):
        res = self.client.get(reverse("dataset-export", args=[ds.id]), {"include_images": "false"})
        return json.loads(res.content)

    def test_merge_skips_exact_duplicates(self):
        ds = self.make_dataset()
        res = self.post_annotations(ds, self.exported(ds))
        body = res.json()
        self.assertEqual(res.status_code, 200)
        self.assertEqual((body["status"], body["added"], body["skipped_duplicates"], body["deleted"]),
                         ("imported", 0, 2, 0))
        self.assertEqual(len(anns_of(ds)), 2)

    def test_merge_adds_new_annotation_matched_by_original_filename(self):
        ds = self.make_dataset()
        extra = doc([], [{"image_file_name": "a.png", "kind": "ocr", "bbox": [1, 1, 10, 10],
                          "transcription": "mới"}])
        body = self.post_annotations(ds, extra, mode="merge").json()
        self.assertEqual((body["status"], body["added"]), ("imported", 1))
        self.assertEqual(len(anns_of(ds)), 3)

    def test_replace_deletes_existing_first(self):
        ds = self.make_dataset()
        extra = doc([], [{"image_file_name": "images/b.png", "kind": "face", "bbox": [0, 0, 20, 20]}])
        body = self.post_annotations(ds, extra, mode="replace").json()
        self.assertEqual((body["status"], body["added"], body["deleted"]), ("imported", 1, 2))
        left = anns_of(ds)
        self.assertEqual(len(left), 1)
        self.assertEqual(Media.objects.get(pk=left[0]["media_id"]).original_filename, "b.png")

    def test_invalid_file_changes_nothing(self):
        ds = self.make_dataset()
        bad = doc([], [{"image_file_name": "ghost.png", "kind": "face", "bbox": [0, 0, 5, 5]}])
        body = self.post_annotations(ds, bad, mode="replace").json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["errors"][0]["code"], "missing_image")
        self.assertEqual(len(anns_of(ds)), 2)  # replace did not run

    def test_bbox_checked_against_stored_image_size(self):
        ds = self.make_dataset()
        bad = doc([], [{"image_file_name": "a.png", "kind": "face", "bbox": [90, 0, 30, 10]}])
        body = self.post_annotations(ds, bad).json()
        self.assertEqual(body["status"], "failed")
        self.assertIn("x2=120 > width=100", body["errors"][0]["message"])

    def test_ambiguous_filename_is_rejected(self):
        z = make_zip({"images/x/a.png": png_bytes(10, 10), "images/y/a.png": png_bytes(10, 10)})
        iid = self.validate(z, name="Dup names").json()["import_id"]
        self.client.post(reverse("import-confirm", args=[iid]))
        ds = ds_named("Dup names")
        body = self.post_annotations(
            ds, doc([], [{"image_file_name": "a.png", "kind": "face", "bbox": [0, 0, 5, 5]}])).json()
        self.assertEqual(body["status"], "failed")

    def test_reviewer_cannot_import_but_annotator_can(self):
        ds = self.make_dataset()
        rev = User.objects.create_user("rev@example.com", "pw-12345-x")
        ann = User.objects.create_user("ann@example.com", "pw-12345-x")
        add_member(ds, rev, "reviewer")
        add_member(ds, ann, "annotator")
        payload = self.exported(ds)
        self.assertEqual(self.post_annotations(ds, payload, client=self.as_user(rev)).status_code, 403)
        self.assertEqual(self.post_annotations(ds, payload, client=self.as_user(ann)).status_code, 200)

    def test_non_member_gets_404_and_bad_inputs_400(self):
        ds = self.make_dataset()
        self.assertEqual(self.post_annotations(ds, {}, client=self.as_user(self.other)).status_code, 404)
        self.assertEqual(self.post_annotations(ds, self.exported(ds), mode="wipe").status_code, 400)
        res = self.client.post(reverse("dataset-annotations-import", args=[ds.id]), {}, format="multipart")
        self.assertEqual(res.status_code, 400)

    def test_not_json_is_reported_as_failed(self):
        ds = self.make_dataset()
        body = self.post_annotations(ds, b"{oops").json()
        self.assertEqual((body["status"], body["errors"][0]["code"]), ("failed", "invalid_json"))


class CreateProjectFlowTests(DatasetMaker, ImportExportBase):
    def validate_loose(self, files, name="Loose"):
        return self.client.post(reverse("import-validate"),
                                {"files": files, "dataset_name": name}, format="multipart")

    def test_multiple_images_and_json_are_accepted(self):
        files = [
            SimpleUploadedFile("a.png", png_bytes(100, 80), "image/png"),
            SimpleUploadedFile("b.jpg", png_bytes(40, 40, "JPEG"), "image/jpeg"),
            SimpleUploadedFile("labels.json", json.dumps(doc([], [
                {"image_file_name": "images/a.png", "kind": "face", "bbox": [1, 1, 20, 20]}])).encode(),
                "application/json"),
        ]
        body = self.validate_loose(files).json()
        self.assertEqual(body["status"], "validated", body["errors"])
        self.assertEqual((body["summary"]["images_found"], body["summary"]["annotations_found"]), (2, 1))
        self.assertEqual(body["batch_name"], "a.png (+2 tệp)")  # first file + how many others

    def test_unsupported_loose_file_is_rejected(self):
        files = [SimpleUploadedFile("a.png", png_bytes(), "image/png"),
                 SimpleUploadedFile("notes.txt", b"hi", "text/plain")]
        res = self.validate_loose(files)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "unsupported_file")

    def test_images_without_json_create_empty_project(self):
        body = self.validate_loose([SimpleUploadedFile("a.png", png_bytes(), "image/png")]).json()
        self.assertEqual(body["status"], "validated")

    def test_confirm_saves_description(self):
        iid = self.validate(self.good_zip(), name="With desc").json()["import_id"]
        res = self.client.post(reverse("import-confirm", args=[iid]),
                               {"description": "Biển báo đường phố"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(ds_named("With desc").doc["description"], "Biển báo đường phố")

    def test_list_has_annotation_count_and_search(self):
        self.make_dataset("Street Sign OCR")
        self.make_dataset("License Plate")
        body = self.client.get(reverse("dataset-list"), {"search": "street"}).json()
        self.assertEqual(body["count"], 1)
        row = body["results"][0]
        self.assertEqual((row["image_count"], row["annotation_count"]), (2, 2))
        self.assertGreater(row["total_size_bytes"], 0)

    def test_confirm_saves_labels_and_defaults(self):
        iid = self.validate(self.good_zip(), name="Labelled").json()["import_id"]
        labels = [{"name": "Biển số", "shape": "rectangle", "color": "#22194D"}, {"name": "Face", "shape": "any", "color": "#2563eb"}]
        res = self.client.post(reverse("import-confirm", args=[iid]), {"labels": labels}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        body = self.client.get(reverse("dataset-detail", args=[res.json()["dataset"]["id"]])).json()
        self.assertEqual(body["labels"][0], {"name": "Biển số", "shape": "rectangle", "color": "#22194d"})
        # no labels sent -> default ocr + face
        iid2 = self.validate(self.good_zip(), name="Default").json()["import_id"]
        ds2 = self.client.post(reverse("import-confirm", args=[iid2])).json()["dataset"]["id"]
        names = [lbl["name"] for lbl in self.client.get(reverse("dataset-detail", args=[ds2])).json()["labels"]]
        self.assertEqual(names, ["ocr", "face"])

    def test_invalid_labels_are_rejected_before_anything_is_created(self):
        iid = self.validate(self.good_zip(), name="Bad labels").json()["import_id"]
        for labels, needle in (([{"name": " "}], "Please specify a name"), ([], "ít nhất"),
                               ([{"name": "a"}, {"name": "A"}], "trùng"),
                               ([{"name": "a", "color": "red"}], "#rrggbb"),
                               ([{"name": "a", "shape": "polygon"}], "hình dạng")):
            res = self.client.post(reverse("import-confirm", args=[iid]), {"labels": labels}, format="json")
            self.assertEqual(res.status_code, 400, labels)
            self.assertIn(needle, res.json()["error"]["message"])
        self.assertIsNone(ds_named("Bad labels"))
