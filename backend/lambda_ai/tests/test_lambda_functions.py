from __future__ import annotations

import base64
import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from PIL import Image
from rest_framework.test import APITestCase

from lambda_ai.client import NuclioConnectionError, NuclioTimeoutError


def _png_base64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), color=(255, 255, 255)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class LambdaFunctionsAPITests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(username="ai-user", email="ai@example.com"))

    def test_list_functions_fallback_to_local(self):
        resp = self.client.get("/api/lambda/functions")
        self.assertEqual(resp.status_code, 200)
        ids = [item["id"] for item in resp.data]
        self.assertIn("paddleocr-vietocr", ids)

    def test_get_function_detail_and_404(self):
        resp = self.client.get("/api/lambda/functions/paddleocr-vietocr")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["id"], "paddleocr-vietocr")

        missing = self.client.get("/api/lambda/functions/non-existent")
        self.assertEqual(missing.status_code, 404)

    def test_invoke_with_image_id_not_found_returns_404(self):
        resp = self.client.post(
            "/api/lambda/functions/paddleocr-vietocr",
            {"image_id": "00000000-0000-0000-0000-000000000000"},
            format="json",
        )
        self.assertEqual(resp.status_code, 404)

    @patch("lambda_ai.views.NuclioClient.invoke_function")
    def test_invoke_with_base64_returns_sample_json(self, mock_invoke):
        mock_invoke.return_value = {
            "annotations": [
                {
                    "kind": "ocr",
                    "shape": "rectangle",
                    "points": [[10, 10], [100, 40]],
                    "transcription": "HÓA ĐƠN",
                    "confidence": 0.96,
                }
            ],
            "metrics": {"inference_ms": 120.5, "ram_mb": 310.2, "vram_mb": 0.0},
        }

        resp = self.client.post(
            "/api/lambda/functions/paddleocr-vietocr",
            {"image_base64": _png_base64(), "image_file_name": "test.png"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["function_id"], "paddleocr-vietocr")
        self.assertEqual(resp.data["image_file_name"], "test.png")
        self.assertEqual(len(resp.data["annotations"]), 1)
        ann = resp.data["annotations"][0]
        self.assertEqual(ann["id"], "annotation-001")
        self.assertEqual(ann["bbox"], [10.0, 10.0, 90.0, 30.0])
        self.assertEqual(ann["transcription"], "HÓA ĐƠN")
        self.assertEqual(resp.data["metrics"]["inference_ms"], 120.5)

    @patch("lambda_ai.views.NuclioClient.invoke_function", side_effect=NuclioConnectionError("offline"))
    def test_invoke_nuclio_connection_error_returns_502(self, _mock):
        resp = self.client.post(
            "/api/lambda/functions/paddleocr-vietocr",
            {"image_base64": _png_base64()},
            format="json",
        )
        self.assertEqual(resp.status_code, 502)

    @patch("lambda_ai.views.NuclioClient.invoke_function", side_effect=NuclioTimeoutError("timeout"))
    def test_invoke_nuclio_timeout_returns_504(self, _mock):
        resp = self.client.post(
            "/api/lambda/functions/paddleocr-vietocr",
            {"image_base64": _png_base64()},
            format="json",
        )
        self.assertEqual(resp.status_code, 504)
