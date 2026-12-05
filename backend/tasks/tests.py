
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from annotations.models import Annotation
from datasets.models import Dataset, Image

from .models import Task, Job


User = get_user_model()


class TaskJobIntegrationTests(APITestCase):

    def setUp(self):

        # Create users
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="Owner-pass-123",
        )

        self.worker = User.objects.create_user(
            email="worker@example.com",
            password="Worker-pass-123",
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

    def create_job(self, images):

        return self.client.post(
            f"/api/v1/tasks/{self.task.id}/jobs/",
            {
                "image_ids": [
                    str(image.id)
                    for image in images
                ],
                "assignee_id": str(self.worker.id),
            },
            format="json",
        )

    def create_annotation(self, image):

        return self.client.post(
            f"/api/v1/images/{image.id}/annotations/",
            {
                "kind": "ocr",
                "shape": "rectangle",
                "points": [[10, 10], [50, 40]],
                "transcription": "HELLO",
            },
            format="json",
        )

    # ==========================================
    # CREATE TASK
    # ==========================================

    def test_create_task(self):

        response = self.client.post(
            "/api/v1/tasks/",
            {
                "dataset_id": str(self.dataset.id),
                "name": "New Task",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

        self.assertTrue(
            Task.objects.filter(
                pk=response.data["id"],
                dataset=self.dataset,
                owner=self.owner,
            ).exists()
        )

    # ==========================================
    # CREATE JOB
    # ==========================================

    def test_split_task_into_two_jobs(self):

        first = self.create_job(self.images[:3])
        second = self.create_job(self.images[3:])

        self.assertEqual(
            first.status_code, 201, first.data
        )

        self.assertEqual(
            second.status_code, 201, second.data
        )

        first_job = Job.objects.get(
            pk=first.data["id"]
        )

        second_job = Job.objects.get(
            pk=second.data["id"]
        )

        self.assertEqual(first_job.images.count(), 3)
        self.assertEqual(second_job.images.count(), 2)

        self.assertEqual(
            Job.objects.filter(
                task=self.task
            ).count(),
            2,
        )

        self.assertEqual(
            set(first_job.images.values_list("pk", flat=True)),
            {image.pk for image in self.images[:3]},
        )

        self.assertEqual(
            set(second_job.images.values_list("pk", flat=True)),
            {image.pk for image in self.images[3:]},
        )

    def test_image_cannot_belong_to_two_jobs(self):

        first = self.create_job(self.images[:3])
        second = self.create_job(self.images[2:])

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)

        self.assertEqual(
            Job.objects.filter(
                task=self.task
            ).count(),
            1,
        )

        self.assertEqual(
            Image.objects.filter(
                task=self.task,
                job__isnull=True,
            ).count(),
            2,
        )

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

    # ==========================================
    # JOB NAVIGATION
    # ==========================================

    def test_job_navigation_stays_inside_job(self):

        created = self.create_job([
            self.images[0],
            self.images[2],
        ])

        self.assertEqual(created.status_code, 201)

        job_id = created.data["id"]

        self.client.force_login(self.worker)

        response = self.client.get(
            f"/api/v1/jobs/{job_id}/images/0/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["next_ordinal"], 2
        )

        self.assertEqual(
            response.data["total_images"], 2
        )

        self.assertIsNone(
            response.data["previous_ordinal"]
        )

        outside = self.client.get(
            f"/api/v1/jobs/{job_id}/images/1/"
        )

        self.assertEqual(outside.status_code, 404)

    # ==========================================
    # INTEGRATION WITH ANNOTATION
    # ==========================================

    def test_assignee_can_create_annotation(self):

        created = self.create_job([
            self.images[0],
            self.images[1],
        ])

        self.assertEqual(created.status_code, 201)

        job_id = created.data["id"]

        self.client.force_login(self.worker)

        response = self.create_annotation(
            self.images[0]
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

        annotation_id = response.data["id"]

        # Verify annotation is saved
        self.assertTrue(
            Annotation.objects.filter(
                pk=annotation_id,
                image=self.images[0],
                created_by=self.worker,
                transcription="HELLO",
            ).exists()
        )

        # Navigate to next image
        next_frame = self.client.get(
            f"/api/v1/jobs/{job_id}/images/1/"
        )

        self.assertEqual(next_frame.status_code, 200)

        self.assertEqual(
            len(next_frame.data["annotations"]), 0
        )

        # Return to previous image
        previous_frame = self.client.get(
            f"/api/v1/jobs/{job_id}/images/0/"
        )

        self.assertEqual(
            previous_frame.status_code, 200
        )

        annotations = previous_frame.data["annotations"]

        self.assertEqual(len(annotations), 1)

        self.assertEqual(
            str(annotations[0]["id"]),
            str(annotation_id),
        )

        self.assertEqual(
            annotations[0]["transcription"],
            "HELLO",
        )

    def test_assignee_cannot_annotate_other_images(self):

        created = self.create_job([
            self.images[0]
        ])

        self.assertEqual(created.status_code, 201)

        self.client.force_login(self.worker)

        response = self.create_annotation(
            self.images[1]
        )

        self.assertEqual(response.status_code, 404)

        self.assertFalse(
            Annotation.objects.filter(
                image=self.images[1]
            ).exists()
        )

    def test_owner_cannot_edit_assigned_image(self):

        created = self.create_job([
            self.images[0]
        ])

        self.assertEqual(created.status_code, 201)

        response = self.create_annotation(
            self.images[0]
        )

        self.assertEqual(response.status_code, 404)

        self.assertFalse(
            Annotation.objects.filter(
                image=self.images[0]
            ).exists()
        )
