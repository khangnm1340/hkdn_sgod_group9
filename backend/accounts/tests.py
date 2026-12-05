import re

from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import User

STRONG = "Label-Space-2026"


@override_settings(FRONTEND_URL="http://localhost:5173")  # the test runner already uses the locmem mailer
class AuthFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def register(self, **over):
        body = {"first_name": "Hieu", "last_name": "Nguyen", "email": "hieu@example.com", "password": STRONG}
        return self.client.post("/api/v1/auth/register/", {**body, **over}, format="json")

    def test_register_returns_tokens_and_logs_in(self):
        res = self.register()
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data["user"]["email"], "hieu@example.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        me = self.client.get("/api/v1/auth/me/")
        self.assertEqual(me.data["first_name"], "Hieu")

    def test_register_validation(self):
        self.assertEqual(self.register(first_name="").data["error"]["field"], "first_name")
        self.assertEqual(self.register(email="nope").data["error"]["field"], "email")
        self.assertEqual(self.register(password="123").data["error"]["field"], "password")
        self.register()
        res = self.register(email="HIEU@example.com")
        self.assertEqual(res.data["error"]["code"], "email_taken")

    def test_token_login_after_register(self):
        self.register()
        res = self.client.post("/api/v1/auth/token/", {"email": "hieu@example.com", "password": STRONG}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)

    def test_patch_me_changes_name_and_password(self):
        user = User.objects.create_user("a@example.com", STRONG, first_name="A")
        self.client.force_authenticate(user)
        res = self.client.patch("/api/v1/auth/me/", {"first_name": "Alex", "last_name": "N",
                                                     "password": "Another-Pass-77"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        user.refresh_from_db()
        self.assertEqual(user.first_name, "Alex")
        self.assertTrue(user.check_password("Another-Pass-77"))
        bad = self.client.patch("/api/v1/auth/me/", {"password": "short"}, format="json")
        self.assertEqual(bad.status_code, 400)
        blank = self.client.patch("/api/v1/auth/me/", {"first_name": "  "}, format="json")
        self.assertEqual(blank.status_code, 400)

    def test_password_reset_flow(self):
        User.objects.create_user("r@example.com", STRONG)
        unknown = self.client.post("/api/v1/auth/password-reset/", {"email": "x@example.com"}, format="json")
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        res = self.client.post("/api/v1/auth/password-reset/", {"email": "r@example.com"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        m = re.search(r"uid=([^&\s]+)&token=(\S+)", mail.outbox[0].body)
        uid, token = m.group(1), m.group(2)
        bad = self.client.post("/api/v1/auth/password-reset/confirm/",
                               {"uid": uid, "token": "wrong", "password": "Fresh-Pass-99"}, format="json")
        self.assertEqual(bad.data["error"]["code"], "invalid_token")
        ok = self.client.post("/api/v1/auth/password-reset/confirm/",
                              {"uid": uid, "token": token, "password": "Fresh-Pass-99"}, format="json")
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertTrue(User.objects.get(email="r@example.com").check_password("Fresh-Pass-99"))
        again = self.client.post("/api/v1/auth/password-reset/confirm/",
                                 {"uid": uid, "token": token, "password": "Other-Pass-11"}, format="json")
        self.assertEqual(again.status_code, 400)  # token is single-use (password hash changed)
