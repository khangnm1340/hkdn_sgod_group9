
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from datasets.models import Dataset, Image

from .models import Task

User = get_user_model()


class TaskImageNavigationTests(APITestCase):

    def setUp(self):

        # Create users
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="Owner-pass-123",
        )

        # Create dataset
        self.dataset = Dataset.objects.create(
            name="OCR Dataset",
            created_by=self.owner,
        )

        # Create task
        self.task = Task.objects.create(
            dataset=self.dataset,
            owner=self.owner,
            name="Task 01",
            status=Task.Status.READY,
        )

        # Create 5 test images
        self.images = []

        for index in range(5):

            image = Image.objects.create(
                dataset=self.dataset,
                task=self.task,
                original_filename=f"image_{index}.jpg",
                width=200,
                height=100,
                ordinal=index,
            )

            self.images.append(image)

        self.client.force_login(self.owner)

    # ==========================================
    # NEXT / PREVIOUS IMAGE
    # ==========================================

    def test_next_previous_image(self):

        response = self.client.get(
            f"/api/v1/tasks/{self.task.id}/images/2/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["ordinal"], 2
        )

        self.assertEqual(
            response.data["previous_ordinal"], 1
        )

        self.assertEqual(
            response.data["next_ordinal"], 3
        )

    def test_first_image_has_no_previous(self):

        response = self.client.get(
            f"/api/v1/tasks/{self.task.id}/images/0/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertIsNone(
            response.data["previous_ordinal"]
        )

        self.assertEqual(
            response.data["next_ordinal"], 1
        )

    def test_last_image_has_no_next(self):

        response = self.client.get(
            f"/api/v1/tasks/{self.task.id}/images/4/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertIsNone(
            response.data["next_ordinal"]
        )

        self.assertEqual(
            response.data["previous_ordinal"], 3
        )

    # ==========================================
    # JUMP IMAGE
    # ==========================================

    def test_jump_to_image(self):

        response = self.client.get(
            f"/api/v1/tasks/{self.task.id}/images/3/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["ordinal"], 3
        )

        self.assertEqual(
            str(response.data["image"]["id"]),
            str(self.images[3].id),
        )

    def test_invalid_ordinal_returns_404(self):

        response = self.client.get(
            f"/api/v1/tasks/{self.task.id}/images/99/"
        )

        self.assertEqual(response.status_code, 404)


    def test_task_creation_endpoint_is_not_exposed(self):
        response = self.client.post("/api/v1/tasks/", {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_local_image_upload_endpoint_is_not_exposed(self):
        response = self.client.post(
            f"/api/v1/tasks/{self.task.id}/images/",
            {},
            format="multipart",
        )
        self.assertEqual(response.status_code, 404)
