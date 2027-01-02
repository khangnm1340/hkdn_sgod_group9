from __future__ import annotations

import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from datasets.repo import create_task, insert_image
from lambda_ai.models import LambdaRequest
from store.db import new_id, now
from store.objects import get_store

User = get_user_model()


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


class LambdaRequestsAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="m4_user", email="m4@example.com", password="pw")
        self.client.force_authenticate(self.user)
        self.task = create_task("M4 Task", "", self.user.id)
        store = get_store()
        for idx, name in enumerate(["img1.png", "img2.png"], start=1):
            img_id = new_id()
            key = f"raw-images/{self.task['_id']}/{img_id}.png"
            store.put(key, _png_bytes())
            insert_image(
                [
                    {
                        "_id": img_id,
                        "task_id": self.task["_id"],
                        "original_filename": name,
                        "width": 200,
                        "height": 100,
                        "order": idx,
                        "mime_type": "image/png",
                        "size_bytes": 100,
                        "sha256": "0" * 64,
                        "storage": {"path": key},
                        "uploaded_by": self.user.id,
                        "created_at": now(),
                    }
                ]
            )

    @override_settings(REQUESTS_SYNC=True)
    @patch("lambda_ai.runner.NuclioClient.invoke_function")
    def test_auto_annotation_request_processes_all_images_and_metrics(self, mock_invoke):
        mock_invoke.side_effect = [
            {
                "annotations": [
                    {
                        "kind": "ocr",
                        "shape": "rectangle",
                        "points": [[10, 10], [80, 40]],
                        "transcription": "Ảnh 1",
                        "confidence": 0.95,
                    }
                ],
                "metrics": {"inference_ms": 100.0, "ram_mb": 400.0, "vram_mb": 1000.0},
            },
            {
                "annotations": [
                    {
                        "kind": "ocr",
                        "shape": "rectangle",
                        "points": [[20, 20], [90, 50]],
                        "transcription": "Ảnh 2",
                        "confidence": 0.90,
                    }
                ],
                "metrics": {"inference_ms": 120.0, "ram_mb": 500.0, "vram_mb": 1200.0},
            },
        ]

        resp = self.client.post(
            "/api/lambda/requests",
            {"function_id": "paddleocr-vietocr", "task_id": self.task["_id"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 202)
        req_id = resp.data["id"]

        detail = self.client.get(f"/api/lambda/requests/{req_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["status"], "finished")
        self.assertEqual(detail.data["total_images"], 2)
        self.assertEqual(detail.data["processed_images"], 2)
        self.assertEqual(detail.data["progress"], 1.0)

        m = detail.data["metrics"]
        self.assertEqual(m["avg_ram_mb"], 450.0)
        self.assertEqual(m["total_ram_mb"], 900.0)
        self.assertEqual(m["avg_vram_mb"], 1100.0)
        self.assertEqual(m["total_vram_mb"], 2200.0)
        self.assertGreaterEqual(m["total_time_sec"], 0.0)

        self.assertEqual(len(detail.data["results"]), 2)
        self.assertEqual(detail.data["results"][0]["image_file_name"], "img1.png")
        self.assertEqual(detail.data["results"][1]["transcription"], "Ảnh 2")

        listed = self.client.get("/api/lambda/requests")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)

    def test_cancel_request_sets_cancelled_status(self):
        req = LambdaRequest.objects.create(
            function_id="paddleocr-vietocr",
            task_id=self.task["_id"],
            status=LambdaRequest.STATUS_STARTED,
        )
        resp = self.client.delete(f"/api/lambda/requests/{req.id}")
        self.assertEqual(resp.status_code, 204)
        req.refresh_from_db()
        self.assertEqual(req.status, LambdaRequest.STATUS_CANCELLED)
