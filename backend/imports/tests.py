"""Import / export dataset: ZIP nhỏ tạo trong test, file ảnh ghi vào thư mục tạm."""

import io
import json
import shutil
import tempfile
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PILImage
from rest_framework.test import APIClient

from accounts.models import User
from annotations.models import Annotation
from datasets.models import Image
from tasks.models import Job, Task


def png(w=100, h=80):
    buf = io.BytesIO()
    PILImage.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data if isinstance(data, (bytes, str)) else json.dumps(data))
    return buf.getvalue()


def label_space(images: dict, annotations: list) -> bytes:
    files = {f"images/{n}": png(w, h) for n, (w, h) in images.items()}
    files["annotations.json"] = {
        "format": "annotation-platform", "version": 1,
        "images": [{"file_name": f"images/{n}", "width": w, "height": h} for n, (w, h) in images.items()],
        "annotations": annotations,
    }
    return make_zip(files)


GOOD = label_space(
    {"a.png": (100, 80), "b.png": (100, 80)},
    [
        {"image_file_name": "images/a.png", "kind": "ocr", "bbox": [10, 10, 30, 20], "transcription": "HELLO"},
        {"image_file_name": "images/b.png", "kind": "face", "bbox": [5, 5, 40, 40]},
    ],
)


class ImportExportTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.user = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.other = User.objects.create_user("other@example.com", "pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def upload(self, data=GOOD, name="ds.zip"):
        return SimpleUploadedFile(name, data, content_type="application/zip")

    def create(self, data=GOOD, fmt="auto", client=None, **extra):
        return (client or self.client).post(f"{reverse('task-from-dataset')}?format={fmt}",
                                            {"file": self.upload(data), **extra}, format="multipart")

    def export(self, task_id, fmt="Label Space 1.0", save_images="true", client=None):
        res = (client or self.client).get(reverse("task-dataset-export", args=[task_id]),
                                          {"format": fmt, "save_images": save_images})
        return res, (zipfile.ZipFile(io.BytesIO(b"".join(res.streaming_content))) if res.status_code == 200 else None)

    # ---------------------------------------------------------------- import

    def test_create_task_from_zip(self):
        res = self.create(name="Street signs")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["images"], body["annotations"], body["format"]), (2, 2, "Label Space 1.0"))
        task = Task.objects.get(pk=body["task_id"])
        self.assertEqual((task.name, task.owner, task.status), ("Street signs", self.user, Task.Status.READY))
        imgs = list(Image.objects.filter(task=task).order_by("ordinal"))
        self.assertEqual([(i.ordinal, i.original_filename, i.width) for i in imgs], [(0, "a.png", 100), (1, "b.png", 100)])
        ocr = Annotation.objects.get(image=imgs[0])
        self.assertEqual((ocr.kind, ocr.shape, ocr.points, ocr.transcription),
                         ("ocr", "rectangle", [[10.0, 10.0], [40.0, 30.0]], "HELLO"))
        self.assertEqual(Annotation.objects.get(image=imgs[1]).created_by, self.user)
        # the image file can be read back with the same key the image API uses
        from django.core.files.storage import default_storage
        with default_storage.open(imgs[0].relative_path, "rb") as fh:
            self.assertEqual(PILImage.open(fh).size, (100, 80))

    def test_import_into_existing_task_continues_ordinals(self):
        task_id = self.create().json()["task_id"]
        more = label_space({"c.png": (50, 50)}, [])
        res = self.client.post(reverse("task-dataset-import", args=[task_id]),
                               {"file": self.upload(more)}, format="multipart")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(list(Image.objects.filter(task_id=task_id).order_by("ordinal")
                              .values_list("ordinal", "original_filename")),
                         [(0, "a.png"), (1, "b.png"), (2, "c.png")])

    def test_invalid_zip_writes_nothing_and_reports(self):
        bad = label_space({"a.png": (100, 80)},
                          [{"image_file_name": "images/a.png", "kind": "ocr", "bbox": [90, 10, 30, 20],
                            "transcription": "OUT"}])  # box leaves the image
        res = self.create(bad)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["status"], "failed")
        self.assertGreater(res.json()["report"]["summary"]["errors_count"], 0)
        self.assertEqual((Task.objects.count(), Image.objects.count()), (0, 0))

    def test_not_a_zip(self):
        res = self.create(b"not a zip")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "invalid_archive")

    def test_unknown_format(self):
        self.assertEqual(self.create(fmt="Nope 9").status_code, 400)

    def test_only_owner_imports(self):
        task_id = self.create().json()["task_id"]
        other = APIClient()
        other.force_authenticate(self.other)
        res = other.post(reverse("task-dataset-import", args=[task_id]), {"file": self.upload()}, format="multipart")
        self.assertEqual(res.status_code, 404)

    def test_login_required(self):
        self.assertIn(self.create(client=APIClient()).status_code, (401, 403))

    # ---------------------------------------------------------------- export

    def test_export_label_space_round_trip(self):
        task_id = self.create().json()["task_id"]
        res, zf = self.export(task_id)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/zip")
        names = zf.namelist()
        self.assertIn("annotations.json", names)
        self.assertEqual(len([n for n in names if n.startswith("images/")]), 2)
        # the exported ZIP imports again as a new task with the same boxes
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as out:
            for n in names:
                out.writestr(n, zf.read(n))
        again = self.create(buf.getvalue()).json()
        self.assertEqual((again["images"], again["annotations"]), (2, 2))

    def test_export_every_format(self):
        task_id = self.create().json()["task_id"]
        expected = {"COCO 1.0": "annotations/instances_default.json", "CVAT 1.1": "annotations.xml",
                    "YOLO 1.1": "obj.names", "Pascal VOC 1.1": "Annotations/", "ICDAR Localization 1.0": "gt_",
                    "WiderFace 1.0": "wider_face_split/"}
        for fmt, marker in expected.items():
            with self.subTest(fmt=fmt):
                res, zf = self.export(task_id, fmt=fmt)
                self.assertEqual(res.status_code, 200)
                self.assertTrue(any(marker in n for n in zf.namelist()), zf.namelist())
                # and every export imports back with auto-detection
                again = self.create(self._rezip(zf)).json()
                self.assertGreaterEqual(again.get("images", 0), 2, again)

    def _rezip(self, zf):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as out:
            for n in zf.namelist():
                out.writestr(n, zf.read(n))
        return buf.getvalue()

    def test_export_without_images(self):
        task_id = self.create().json()["task_id"]
        _res, zf = self.export(task_id, save_images="false")
        self.assertEqual([n for n in zf.namelist() if n.startswith("images/")], [])

    def test_polygon_is_exported_as_its_bounding_box(self):
        task_id = self.create().json()["task_id"]
        img = Image.objects.get(task_id=task_id, ordinal=0)
        Annotation.objects.create(image=img, kind="ocr", shape="polygon", transcription="POLY",
                                  points=[[20, 20], [60, 25], [50, 70]], created_by=self.user)
        _res, zf = self.export(task_id)
        anns = json.loads(zf.read("annotations.json"))["annotations"]
        poly = next(a for a in anns if a.get("transcription") == "POLY")
        self.assertEqual(poly["bbox"], [20, 20, 40, 50])

    def test_assignee_can_export_outsider_cannot(self):
        task_id = self.create().json()["task_id"]
        Job.objects.create(task_id=task_id, assignee=self.other)
        other = APIClient()
        other.force_authenticate(self.other)
        self.assertEqual(self.export(task_id, client=other)[0].status_code, 200)
        stranger = User.objects.create_user("x@example.com", "pw-12345-x")
        c = APIClient()
        c.force_authenticate(stranger)
        self.assertEqual(self.export(task_id, client=c)[0].status_code, 404)

    def test_formats(self):
        body = self.client.get(reverse("import-formats")).json()
        self.assertEqual(len(body["exporters"]), 7)
        self.assertEqual(body["importers"][0]["name"], "auto")

    def test_schema_lists_import_export(self):
        res = self.client.get(reverse("schema"))
        self.assertEqual(res.status_code, 200)
        text = res.content.decode()
        self.assertIn("/api/v1/tasks/{task_id}/dataset/export/", text)
        self.assertIn("/api/v1/imports/", text)
