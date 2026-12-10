from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class AuthenticationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@example.com",
            password="StrongPassword123!",
            first_name="Test",
            last_name="User",
        )

    def test_registration(self):
        response = self.client.post(
            "/api/auth/registration/",
            {
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "StrongPassword123!",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
            format="json",
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_201_CREATED, status.HTTP_200_OK, status.HTTP_204_NO_CONTENT),
        )
        self.assertTrue(User.objects.filter(email="newuser@example.com").exists())

    def test_login_success(self):
        response = self.client.post(
            "/api/auth/login/",
            {"email": "testuser@example.com", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_login_invalid_password(self):
        response = self.client.post(
            "/api/auth/login/",
            {"email": "testuser@example.com", "password": "WrongPassword!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post("/api/auth/logout/", format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_auth_user_detail(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/auth/user/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], self.user.email)

    def test_password_change(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            "/api/auth/password/change/",
            {
                "new_password1": "NewStrongPassword456!",
                "new_password2": "NewStrongPassword456!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewStrongPassword456!"))

    def test_password_reset_request(self):
        response = self.client.post(
            "/api/auth/password/reset/",
            {"email": "testuser@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class UserSelfTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="selfuser",
            email="selfuser@example.com",
            password="StrongPassword123!",
            first_name="Self",
            last_name="User",
        )
        self.url = reverse("user_self")

    def test_user_self_unauthenticated(self):
        response = self.client.get(self.url)
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_user_self_get(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], self.user.email)
        self.assertEqual(response.data["first_name"], "Self")
        self.assertEqual(response.data["last_name"], "User")
        self.assertIn("groups", response.data)
        self.assertIn("email_verified", response.data)

    def test_user_self_patch(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            self.url,
            {"first_name": "Updated", "last_name": "Name"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Updated")
        self.assertEqual(self.user.last_name, "Name")
