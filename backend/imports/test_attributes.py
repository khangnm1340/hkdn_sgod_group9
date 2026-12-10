"""Integration tests for dynamic attributes across dataset/annotation import and export."""

import copy
import io
import json
import zipfile
from urllib.parse import quote
from xml.etree import ElementTree as ET

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient

from accounts.models import User
from datasets import repo
from store import objects

from . import rq


LABEL_SPACE = "Label Space 1.0"
COCO = "COCO 1.0"
CVAT = "CVAT 1.1"
VOC = "Pascal VOC 1.1"

DEFINITIONS = {
    "ocr": [
        {"name": "language", "input_type": "select", "values": ["vi", "en"], "default_value": "vi"},
        {"name": "quality", "input_type": "radio", "values": ["clear", "blurred"], "default_value": "clear"},
        {"name": "note", "input_type": "text", "default_value": ""},
        {"name": "transcription", "input_type": "text", "default_value": ""},
    ],
    "face": [
        {"name": "wearing_mask", "input_type": "checkbox", "default_value": False},
        {"name": "difficulty", "input_type": "number", "default_value": 1},
    ],
}
OCR_VALUES = {"language": "en", "quality": "blurred", "note": "  Bi\u1ec3n & <s\u1ed1>  ",
              "transcription": "custom metadata, not OCR text"}
FACE_VALUES = {"wearing_mask": True, "difficulty": 2.75}
OCR_TEXT = "HELLO & <WORLD>"
_MISSING = object()


def png_bytes():
    out = io.BytesIO()
    PILImage.new("RGB", (100, 80), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def ocr(values=_MISSING, *, filename="images/a.png"):
    item = {"image_file_name": filename, "kind": "ocr", "bbox": [10, 10, 30, 20],
            "transcription": OCR_TEXT}
    if values is not _MISSING:
        item["attributes"] = copy.deepcopy(values)
    return item


def face(values=_MISSING):
    item = {"image_file_name": "images/a.png", "kind": "face", "bbox": [50, 10, 20, 30]}
    if values is not _MISSING:
        item["attributes"] = copy.deepcopy(values)
    return item


def document(items, definitions=_MISSING):
    doc = {"format": "annotation-platform", "version": 1,
           "images": [{"file_name": "images/a.png", "width": 100, "height": 80}],
           "annotations": items}
    if definitions is not _MISSING:
        doc["attributes"] = copy.deepcopy(definitions)
    return doc


def archive(items, definitions=_MISSING):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("images/a.png", png_bytes())
        zf.writestr("annotations.json", json.dumps(document(items, definitions), ensure_ascii=False))
    return out.getvalue()


@override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True, EXPORT_REUSE=False)
class AttributeImportExportTests(TestCase):
    def setUp(self):
        objects.reset()
        self.addCleanup(objects.reset)
        boot_checked = rq._boot_checked
        self.addCleanup(setattr, rq, "_boot_checked", boot_checked)
        self.user = User.objects.create_user(username="attribute-owner", email="attribute-owner@example.com", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def task(self, name="Attributes", definitions=DEFINITIONS):
        body = {"name": name, "attributes": copy.deepcopy(definitions)}
        response = self.client.post(reverse("task-list"), body, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["attributes"], definitions)
        return response.json()["id"]

    def request_status(self, request_id):
        response = self.client.get(reverse("request-detail", args=[request_id]))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def upload(self, task_id, content, fmt=LABEL_SPACE):
        url = reverse("task-dataset-import", args=[task_id]) + "?format=" + quote(fmt)
        response = self.client.post(url, {"file": SimpleUploadedFile("data.zip", content, "application/zip")},
                                    format="multipart")
        self.assertEqual(response.status_code, 202, response.content)
        return self.request_status(response.json()["rq_id"])

    def download(self, url):
        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            200,
            response.content if not response.streaming else ""
        )

        if response.streaming:
            return b"".join(response.streaming_content)

        return response.content

    def export(self, task_id, fmt=LABEL_SPACE, *, job_id=None, save_images=True):
        if job_id is None:
            url = reverse("task-dataset-export", args=[task_id])
        else:
            url = reverse("job-dataset-export", args=[job_id])
        url += "?format=" + quote(fmt) + "&save_images=" + ("true" if save_images else "false")
        response = self.client.post(url)
        self.assertIn(response.status_code, (200, 202), response.content)
        status = self.request_status(response.json()["rq_id"])
        self.assertEqual(status["status"], "finished", status)
        self.assertTrue(status["result_url"], status)
        return self.download(status["result_url"])

    def annotations(self, task_id):
        return repo.annotations_for([image["_id"] for image in repo.image_list(task_id)])

    def assert_values(self, task_id):
        rows = self.annotations(task_id)
        self.assertEqual(len(rows), 2, rows)
        by_kind = {row["kind"]: row for row in rows}
        self.assertEqual(by_kind["ocr"]["attributes"], OCR_VALUES)
        self.assertEqual(by_kind["ocr"]["transcription"], OCR_TEXT)
        self.assertEqual(by_kind["face"]["attributes"], FACE_VALUES)
        self.assertIs(by_kind["face"]["attributes"]["wearing_mask"], True)
        self.assertIsInstance(by_kind["face"]["attributes"]["difficulty"], float)
        self.assertIsNone(by_kind["face"]["transcription"])
        self.assertEqual(by_kind["ocr"]["points"], [[10, 10], [40, 30]])
        self.assertEqual(by_kind["face"]["points"], [[50, 10], [70, 40]])

    def seed(self, task_id):
        status = self.upload(task_id, archive([ocr(OCR_VALUES), face(FACE_VALUES)], DEFINITIONS))
        self.assertEqual(status["status"], "finished", status)
        self.assert_values(task_id)

    def assert_failed(self, status, code):
        self.assertEqual(status["status"], "failed", status)
        self.assertIsNotNone(status["report"], status)
        self.assertIn(code, [item["code"] for item in status["report"]["errors"]], status)

    def import_annotations(self, task_id, items, mode="merge", *, job_id=None):
        url = (reverse("task-detail", args=[task_id]) + "annotations/import/"
               if job_id is None else reverse("job-annotations-import", args=[job_id]))
        raw = json.dumps(document(items), ensure_ascii=False).encode("utf-8")
        response = self.client.post(url, {"file": SimpleUploadedFile("annotations.json", raw, "application/json"),
                                          "mode": mode}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_import_valid_attributes(self):
        self.seed(self.task())

    def test_invalid_values_do_not_write_images_or_annotations(self):
        invalid = [
            ocr({"language": "jp"}), ocr({"quality": 123}),
            ocr({"unknown": "value"}), ocr({"wearing_mask": True}),
            face({"wearing_mask": "true"}), face({"difficulty": True}),
            face({"difficulty": "2.75"}), ocr(["en"]),
        ]
        for item in invalid:
            with self.subTest(item=item):
                task_id = self.task()
                status = self.upload(task_id, archive([item]))
                self.assert_failed(status, "invalid_attributes")
                self.assertEqual(repo.count_images(task_id), 0)
                self.assertEqual(self.annotations(task_id), [])

    def test_missing_attributes_use_defaults(self):
        task_id = self.task()
        status = self.upload(task_id, archive([ocr({"language": "en"}), face()]))
        self.assertEqual(status["status"], "finished", status)
        rows = {row["kind"]: row for row in self.annotations(task_id)}
        self.assertEqual(rows["ocr"]["attributes"], {"language": "en", "quality": "clear",
                                                      "note": "", "transcription": ""})
        self.assertEqual(rows["face"]["attributes"], {"wearing_mask": False, "difficulty": 1})
        self.assertIs(rows["face"]["attributes"]["wearing_mask"], False)

    def test_incompatible_definitions_do_not_change_target_task(self):
        task_id = self.task()
        changed = copy.deepcopy(DEFINITIONS)
        changed["ocr"][0]["values"].append("jp")
        status = self.upload(task_id, archive([ocr(OCR_VALUES)], changed))
        self.assert_failed(status, "attribute_definition_conflict")
        self.assertEqual(repo.get_task(task_id)["attributes"], DEFINITIONS)
        self.assertEqual(repo.count_images(task_id), 0)

    def test_extra_target_definitions_use_defaults(self):
        target = copy.deepcopy(DEFINITIONS)
        target["ocr"].append({"name": "reviewed", "input_type": "checkbox", "default_value": False})
        task_id = self.task(definitions=target)
        status = self.upload(task_id, archive([ocr(OCR_VALUES)], DEFINITIONS))
        self.assertEqual(status["status"], "finished", status)
        self.assertEqual(self.annotations(task_id)[0]["attributes"], {**OCR_VALUES, "reviewed": False})

    def roundtrip(self, fmt):
        task_id = self.task("Source")
        self.seed(task_id)
        payload = self.export(task_id, fmt)
        # Verify the actual wire data, not just the source and destination rows.
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            if fmt == LABEL_SPACE:
                doc = json.loads(zf.read("annotations.json"))
                self.assertEqual(doc["attributes"], DEFINITIONS)
                self.assertEqual({a["kind"]: a["attributes"] for a in doc["annotations"]},
                                 {"ocr": OCR_VALUES, "face": FACE_VALUES})
            elif fmt == COCO:
                doc = json.loads(zf.read("annotations/instances_default.json"))
                self.assertEqual(doc["attribute_definitions"], DEFINITIONS)
                names = {c["id"]: c["name"] for c in doc["categories"]}
                by_kind = {names[a["category_id"]]: a for a in doc["annotations"]}
                self.assertEqual(by_kind["ocr"]["attributes"]["transcription"], OCR_TEXT)
                self.assertEqual(by_kind["ocr"]["label_space_attributes"], OCR_VALUES)
                self.assertEqual(by_kind["face"]["label_space_attributes"], FACE_VALUES)
            else:
                names = (["annotations.xml"] if fmt == CVAT else
                         [n for n in zf.namelist() if n.startswith("Annotations/") and n.endswith(".xml")])
                self.assertEqual(len(names), 1)
                root = ET.fromstring(zf.read(names[0]))
                definitions = root.find(".//label_space_attribute_definitions")
                self.assertIsNotNone(definitions)
                self.assertEqual(json.loads(definitions.text), DEFINITIONS)
        target_id = self.task("Destination")
        status = self.upload(target_id, payload, fmt)
        self.assertEqual(status["status"], "finished", status)
        self.assertEqual(repo.count_images(target_id), 1)
        self.assertEqual(repo.get_task(target_id)["attributes"], DEFINITIONS)
        self.assert_values(target_id)

    def test_label_space_roundtrip(self):
        self.roundtrip(LABEL_SPACE)

    def test_coco_roundtrip(self):
        self.roundtrip(COCO)

    def test_cvat_roundtrip(self):
        self.roundtrip(CVAT)

    def test_voc_roundtrip(self):
        # VOC uses rectangles; polygon geometry is not asserted here.
        self.roundtrip(VOC)

    def test_merge_skips_equal_attributes_but_keeps_different_values(self):
        task_id = self.task()
        self.seed(task_id)
        same = dict(reversed(list(OCR_VALUES.items())))
        changed = {**OCR_VALUES, "quality": "clear"}
        report = self.import_annotations(task_id, [ocr(same), ocr(changed)])
        self.assertEqual(report["status"], "imported", report)
        self.assertEqual((report["added"], report["skipped_duplicates"]), (1, 1), report)
        rows = self.annotations(task_id)
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["attributes"]["quality"] for r in rows if r["kind"] == "ocr"},
                         {"clear", "blurred"})

    def test_invalid_replace_preserves_existing_annotations(self):
        task_id = self.task()
        self.seed(task_id)
        before = self.annotations(task_id)
        report = self.import_annotations(task_id, [ocr({"language": "vi"}), face({"difficulty": "bad"})],
                                         mode="replace")
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("invalid_attributes", [e["code"] for e in report["errors"]])
        self.assertEqual((report["added"], report["deleted"]), (0, 0))
        self.assertEqual(self.annotations(task_id), before)

    def test_second_archive_preserves_existing_images_and_annotations(self):
        task_id = self.task()
        self.seed(task_id)
        before = self.annotations(task_id)
        images = repo.image_list(task_id)
        definitions = repo.get_task(task_id)["attributes"]
        from .models import BackgroundRequest

        request_count = BackgroundRequest.objects.filter(task_id=task_id).count()
        url = reverse("task-dataset-import", args=[task_id]) + "?format=" + quote(LABEL_SPACE)
        for items in ([ocr(OCR_VALUES), face(FACE_VALUES)],
                      [ocr({"language": "vi"}), face({"difficulty": "bad"})]):
            with self.subTest(items=items):
                response = self.client.post(
                    url,
                    {"file": SimpleUploadedFile("data.zip", archive(items), "application/zip")},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(response.json()["error"]["code"], "task_has_images")
                self.assertEqual(repo.image_list(task_id), images)
                self.assertEqual(self.annotations(task_id), before)
                self.assertEqual(repo.get_task(task_id)["attributes"], definitions)
                self.assertEqual(BackgroundRequest.objects.filter(task_id=task_id).count(), request_count)

    def test_job_export_and_annotation_merge_preserve_attributes(self):
        task_id = self.task()
        self.seed(task_id)
        response = self.client.post(reverse("job-list"), {"task_id": task_id, "quantity": 1}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        job_id = response.json()["id"]
        payload = self.export(task_id, CVAT, job_id=job_id, save_images=False)
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            self.assertEqual(zf.namelist(), ["annotations.xml"])
        response = self.client.post(reverse("job-annotations-import", args=[job_id]),
                                    {"file": SimpleUploadedFile("annotations.zip", payload, "application/zip"),
                                     "mode": "merge"}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        report = response.json()
        self.assertEqual(report["status"], "imported", report)
        self.assertEqual((report["added"], report["skipped_duplicates"]), (0, 2), report)
        self.assert_values(task_id)
