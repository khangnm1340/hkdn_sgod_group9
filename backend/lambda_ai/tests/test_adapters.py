from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase

from datasets.repo import annotations_for, create_task, get_image, insert_image
from store.db import new_id, now
from lambda_ai.adapters import (
    clamp_points,
    compute_bbox,
    normalize_to_sample_json,
    save_auto_annotations,
)

User = get_user_model()


class AdapterUnitTests(TestCase):
    def test_compute_bbox_and_clamp_points(self):
        pts = [[-1.5, 10.0], [202.0, 55.25]]
        clamped = clamp_points(pts, width=200, height=100)
        self.assertEqual(clamped, [[0.0, 10.0], [200.0, 55.25]])
        self.assertEqual(compute_bbox(clamped), [0.0, 10.0, 200.0, 45.25])

    def test_normalize_ocr_and_face_and_polygon(self):
        raw = [
            {
                "kind": "ocr",
                "shape": "rectangle",
                "points": [[77.76, 59.86], [168.15, 190.85]],
                "transcription": "HÓA ĐƠN",
                "confidence": 0.939,
            },
            {
                "kind": "face",
                "shape": "rectangle",
                "points": [[-1.0, 10.0], [50.0, 60.0]],
                "transcription": "should be cleared",
                "confidence": 1.2,
            },
            {
                "kind": "ocr",
                "shape": "polygon",
                "points": [[10, 10], [80, 10], [80, 40], [10, 40]],
                "transcription": "Tiếng Việt",
                "confidence": -0.5,
            },
        ]

        out = normalize_to_sample_json(raw, "lfw_002.jpg", width=200, height=200)
        self.assertEqual(len(out), 3)

        self.assertEqual(out[0]["id"], "annotation-001")
        self.assertEqual(out[0]["image_file_name"], "lfw_002.jpg")
        self.assertEqual(out[0]["kind"], "ocr")
        self.assertEqual(out[0]["bbox"], [77.76, 59.86, 90.39, 130.99])
        self.assertEqual(out[0]["transcription"], "HÓA ĐƠN")
        self.assertEqual(out[0]["confidence"], 0.939)

        self.assertEqual(out[1]["kind"], "face")
        self.assertIsNone(out[1]["transcription"])
        self.assertEqual(out[1]["points"][0], [0.0, 10.0])
        self.assertEqual(out[1]["confidence"], 1.0)

        self.assertEqual(out[2]["shape"], "polygon")
        self.assertEqual(out[2]["confidence"], 0.0)

    def test_save_auto_annotations_persists_to_db(self):
        user = User.objects.create_user(username="demo_m2", email="demo_m2@example.com", password="pw")
        task = create_task("M2 Task", "", user.id)
        img_id = new_id()
        insert_image(
            [
                {
                    "_id": img_id,
                    "task_id": task["_id"],
                    "original_filename": "bill.jpg",
                    "width": 200,
                    "height": 200,
                    "order": 1,
                    "mime_type": "image/jpeg",
                    "size_bytes": 1234,
                    "sha256": "0" * 64,
                    "storage": {"path": f"raw-images/{task['_id']}/{img_id}.jpg"},
                    "uploaded_by": user.id,
                    "created_at": now(),
                }
            ]
        )
        image = get_image(img_id)

        normalized = normalize_to_sample_json(
            [
                {
                    "kind": "ocr",
                    "shape": "rectangle",
                    "points": [[10, 10], [100, 40]],
                    "transcription": "Cửa hàng A",
                    "confidence": 0.95,
                }
            ],
            "bill.jpg",
            width=200,
            height=200,
        )
        saved_count = save_auto_annotations(task["_id"], image, normalized, user.id, mode="replace")
        self.assertEqual(saved_count, 1)

        stored = annotations_for([image["_id"]])
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["transcription"], "Cửa hàng A")
        self.assertEqual(stored[0]["attributes"], {"confidence": 0.95})
