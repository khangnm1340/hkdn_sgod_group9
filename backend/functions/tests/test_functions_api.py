from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

User = get_user_model()


class NativeFunctionsAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="native-owner",
            email="native-owner@example.com",
            password="StrongPassword123!",
        )
        self.client.force_authenticate(self.user)

    def test_create_requires_login(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post("/api/functions/", {"name": "Nope"}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_create_validation_error_400(self):
        resp = self.client.post("/api/functions/", {"name": ""}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_crud_and_preview_lifecycle(self):
        create_resp = self.client.post(
            "/api/functions/",
            {
                "name": "VietOCR Custom",
                "provider": "nuclio",
                "url": "http://127.0.0.1:8070",
                "kind": "ocr",
                "description": "Vietnamese OCR model",
                "labels": [{"name": "text", "type": "rectangle"}],
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, 201)
        fn_id = create_resp.data["id"]

        list_resp = self.client.get("/api/functions/")
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.data), 1)
        self.assertEqual(list_resp.data[0]["id"], fn_id)

        detail_resp = self.client.get(f"/api/functions/{fn_id}")
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["name"], "VietOCR Custom")

        preview_resp = self.client.get(f"/api/functions/{fn_id}/preview")
        self.assertEqual(preview_resp.status_code, 200)
        self.assertEqual(preview_resp["Content-Type"], "image/png")

        del_resp = self.client.delete(f"/api/functions/{fn_id}")
        self.assertEqual(del_resp.status_code, 204)

        after_del = self.client.get(f"/api/functions/{fn_id}")
        self.assertEqual(after_del.status_code, 404)
