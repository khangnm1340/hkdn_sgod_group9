"""Automated Django integration tests for Face AI (ai_service) <-> Backend contract.

Verifies that Label Space 1.0 JSON payloads produced by ``ai_service`` import cleanly
into Jobs, Tasks, and the Image Editor API, and that schema/geometry regressions
(such as ``transcription`` on face boxes or out-of-bounds boxes) are caught.
"""

import io
import json
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from annotations.models import Annotation
from store import objects

User = get_user_model()


def _make_png_bytes(width: int = 320, height: int = 240) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _ai_face_result(file_name: str, width: int, height: int, boxes: list[tuple[float, float, float, float, float]]) -> dict:
    """Build a Label Space 1.0 JSON payload matching ``ai_service/face_service.py`` output."""
    annotations = []
    for idx, (x1, y1, x2, y2, conf) in enumerate(boxes, start=1):
        bw = round(x2 - x1, 3)
        bh = round(y2 - y1, 3)
        annotations.append({
            "id": f"annotation-{idx:03d}",
            "image_file_name": file_name,
            "kind": "face",
            "shape_type": "rectangle",
            "points": [[x1, y1], [x2, y2]],
            "bbox": [x1, y1, bw, bh],
            "confidence": conf,
        })
    return {
        "format": "annotation-platform",
        "version": 1,
        "images": [{"file_name": file_name, "width": width, "height": height}],
        "annotations": annotations,
    }


@override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True)
class FaceAIContractTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="ai_owner",
            email="ai-owner@example.com",
            password="Pass-12345",
        )
        self.other = User.objects.create_user(
            username="ai_other",
            email="ai-other@example.com",
            password="Pass-12345",
        )
        objects.reset()
        self.addCleanup(objects.reset)
        self.client.force_authenticate(self.owner)

    def _create_task_with_job(self, file_name: str = "portrait.png", width: int = 320, height: int = 240):
        task_res = self.client.post(
            "/api/v1/tasks/",
            {"name": "Face AI Task", "description": "Face detection test"},
            format="json",
        )
        self.assertEqual(task_res.status_code, 201, task_res.data)
        task = task_res.data

        img_file = SimpleUploadedFile(file_name, _make_png_bytes(width, height), content_type="image/png")
        upload_res = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [img_file]},
            format="multipart",
        )
        self.assertEqual(upload_res.status_code, 201, upload_res.data)
        image = upload_res.data["images"][0]

        job_res = self.client.post(
            "/api/v1/jobs/",
            {"task_id": task["id"], "quantity": 1},
            format="json",
        )
        self.assertEqual(job_res.status_code, 201, job_res.data)
        return task, job_res.data, image

    def test_face_ai_result_imports_into_job_merge_and_replace(self):
        _task, job, image = self._create_task_with_job("portrait.png", 320, 240)
        payload = _ai_face_result(
            "portrait.png",
            320,
            240,
            [(20.125, 30.5, 120.75, 150.25, 0.942), (180.0, 40.0, 290.5, 190.0, 0.875)],
        )
        raw_json = json.dumps(payload).encode("utf-8")

        # 1. Merge import saves both detected faces
        res = self.client.post(
            f"/api/v1/jobs/{job['id']}/annotations/import/",
            {
                "file": SimpleUploadedFile("annotations.json", raw_json, content_type="application/json"),
                "mode": "merge",
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "imported")
        self.assertEqual(res.data["added"], 2)
        self.assertEqual(res.data["errors"], [])

        saved = list(Annotation.objects.filter(image_id=image["id"]).order_by("n"))
        self.assertEqual(len(saved), 2)
        self.assertTrue(all(a.kind == "face" and a.transcription is None for a in saved))

        # 2. Re-importing identical AI output skips duplicates cleanly
        res_dup = self.client.post(
            f"/api/v1/jobs/{job['id']}/annotations/import/",
            {
                "file": SimpleUploadedFile("annotations.json", raw_json, content_type="application/json"),
                "mode": "merge",
            },
            format="multipart",
        )
        self.assertEqual(res_dup.status_code, 200, res_dup.data)
        self.assertEqual(res_dup.data["added"], 0)
        self.assertEqual(res_dup.data["skipped_duplicates"], 2)

        # 3. Replace mode swaps old boxes with new AI detection
        replaced_payload = _ai_face_result("portrait.png", 320, 240, [(50.0, 50.0, 200.0, 200.0, 0.99)])
        res_rep = self.client.post(
            f"/api/v1/jobs/{job['id']}/annotations/import/",
            {
                "file": SimpleUploadedFile(
                    "annotations.json",
                    json.dumps(replaced_payload).encode("utf-8"),
                    content_type="application/json",
                ),
                "mode": "replace",
            },
            format="multipart",
        )
        self.assertEqual(res_rep.status_code, 200, res_rep.data)
        self.assertEqual(res_rep.data["deleted"], 2)
        self.assertEqual(res_rep.data["added"], 1)
        self.assertEqual(Annotation.objects.filter(image_id=image["id"]).count(), 1)

    def test_face_ai_annotations_save_via_editor_put_endpoint(self):
        _task, _job, image = self._create_task_with_job("editor_face.png", 320, 240)
        payload = _ai_face_result("editor_face.png", 320, 240, [(10.5, 15.25, 160.5, 215.75, 0.91)])

        put_res = self.client.put(
            f"/api/v1/images/{image['id']}/annotations/",
            {"annotations": payload["annotations"]},
            format="json",
        )
        self.assertEqual(put_res.status_code, 200, put_res.data)
        self.assertEqual(len(put_res.data["annotations"]), 1)
        ann = put_res.data["annotations"][0]
        self.assertEqual(ann["kind"], "face")
        self.assertEqual(ann["shape_type"], "rectangle")
        self.assertEqual(ann["points"], [[10.5, 15.25], [160.5, 215.75]])
        self.assertIsNone(ann["transcription"])

        get_res = self.client.get(f"/api/v1/images/{image['id']}/annotations/")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(len(get_res.data["annotations"]), 1)

    def test_face_ai_result_imports_inside_task_dataset_zip(self):
        task_res = self.client.post(
            "/api/v1/tasks/",
            {"name": "ZIP Face AI Task", "description": "Label Space 1.0 ZIP"},
            format="json",
        )
        self.assertEqual(task_res.status_code, 201, task_res.data)
        task = task_res.data

        doc = _ai_face_result("images/face01.png", 320, 240, [(0.0, 0.0, 320.0, 240.0, 0.88)])
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("images/face01.png", _make_png_bytes(320, 240))
            zf.writestr("annotations.json", json.dumps(doc))

        res = self.client.post(
            f"/api/v1/tasks/{task['id']}/dataset/import/?format=auto",
            {"file": SimpleUploadedFile("face_ai.zip", zip_buf.getvalue(), content_type="application/zip")},
            format="multipart",
        )
        self.assertEqual(res.status_code, 202, res.data)
        req_res = self.client.get(f"/api/v1/requests/{res.data['rq_id']}/")
        self.assertEqual(req_res.status_code, 200)
        self.assertEqual(req_res.data["status"], "finished", req_res.data)
        self.assertEqual(Annotation.objects.filter(task_id=task["id"], kind="face").count(), 1)

    def test_face_annotation_with_transcription_key_is_rejected(self):
        """Regression guard: face boxes must omit 'transcription' (even if None)."""
        _task, job, _image = self._create_task_with_job("bad_face.png", 320, 240)
        payload = _ai_face_result("bad_face.png", 320, 240, [(10.0, 10.0, 100.0, 100.0, 0.9)])
        payload["annotations"][0]["transcription"] = None

        res = self.client.post(
            f"/api/v1/jobs/{job['id']}/annotations/import/",
            {
                "file": SimpleUploadedFile(
                    "annotations.json",
                    json.dumps(payload).encode("utf-8"),
                    content_type="application/json",
                ),
                "mode": "merge",
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "failed")
        self.assertEqual(res.data["errors"][0]["code"], "unexpected_transcription")

    def test_out_of_bounds_face_box_is_rejected(self):
        """Regression guard: unclamped coordinates exceeding image bounds must fail validation."""
        _task, _job, image = self._create_task_with_job("bounds.png", 320, 240)
        bad_payload = _ai_face_result("bounds.png", 320, 240, [(-1.0, 10.0, 325.0, 200.0, 0.9)])

        put_res = self.client.put(
            f"/api/v1/images/{image['id']}/annotations/",
            {"annotations": bad_payload["annotations"]},
            format="json",
        )
        self.assertEqual(put_res.status_code, 400, put_res.data)
        self.assertEqual(put_res.data["error"]["details"][0]["code"], "bbox_out_of_bounds")

    def test_unrelated_user_cannot_import_face_ai_annotations_into_job(self):
        _task, job, _image = self._create_task_with_job("private.png", 320, 240)
        payload = _ai_face_result("private.png", 320, 240, [(10.0, 10.0, 100.0, 100.0, 0.9)])

        self.client.force_authenticate(self.other)
        res = self.client.post(
            f"/api/v1/jobs/{job['id']}/annotations/import/",
            {
                "file": SimpleUploadedFile(
                    "annotations.json",
                    json.dumps(payload).encode("utf-8"),
                    content_type="application/json",
                ),
                "mode": "merge",
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 404)
