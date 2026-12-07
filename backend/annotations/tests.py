import io
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from datasets import repo
from datasets.constants import Role
from imports.services import annotation_snapshot_key
from store import objects

User = get_user_model()


def png_upload(name="sample.png"):
    image = Image.new("RGB", (200, 120), "white")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile(name, stream.getvalue(), content_type="image/png")


@override_settings(STORAGE_BACKEND="memory")
class TaskJobAnnotationFlowTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", password="Pass-12345")
        self.worker = User.objects.create_user(email="worker@example.com", password="Pass-12345")
        self.client.force_authenticate(self.owner)

    def create_task(self, name="MVP task"):
        response = self.client.post("/api/v1/tasks/", {
            "name": name,
            "description": "MVP flow",
            "labels": [
                {"name": "ocr", "shape": "rectangle", "color": "#d97706"},
                {"name": "face", "shape": "rectangle", "color": "#2563eb"},
            ],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_create_task_upload_job_and_save_annotation(self):
        task = self.create_task()

        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload()]},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        image = uploaded.data["images"][0]
        self.assertEqual((image["width"], image["height"], image["ordinal"]), (200, 120, 0))

        job_response = self.client.post("/api/v1/jobs/", {
            "dataset": task["id"],
            "assignee": self.worker.id,
            "stage": "worker",
            "status": "in_progress",
            "quantity": 1,
        }, format="json")
        self.assertEqual(job_response.status_code, 201, job_response.data)

        self.client.force_authenticate(self.worker)
        annotation_response = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {
                "kind": "ocr",
                "label": "ocr",
                "shape_type": "rectangle",
                "points": [[10, 12], [90, 50]],
                "text_value": "STOP",
            },
            format="json",
        )
        self.assertEqual(annotation_response.status_code, 201, annotation_response.data)
        self.assertEqual(annotation_response.data["text_value"], "STOP")
        self.assertEqual(annotation_response.data["points"], [[10.0, 12.0], [90.0, 50.0]])

        read_back = self.client.get(f"/api/v1/images/{image['id']}/annotations/")
        self.assertEqual(read_back.status_code, 200, read_back.data)
        self.assertEqual(read_back.data["image"]["id"], image["id"])
        self.assertTrue(read_back.data["image"]["can_edit"])
        self.assertEqual(len(read_back.data["annotations"]), 1)
        self.assertEqual(read_back.data["annotations"][0]["text_value"], "STOP")

        updated = self.client.patch(
            f"/api/v1/annotations/{annotation_response.data['id']}/",
            {"text_value": "STOP HERE"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["text_value"], "STOP HERE")

        self.client.force_authenticate(self.owner)
        exported = self.client.get(f"/api/v1/datasets/{task['id']}/export/?include_images=false")
        self.assertEqual(exported.status_code, 200, exported.content)
        self.assertIn(b"STOP HERE", exported.content)

    def test_task_import_accepts_zip_or_one_image(self):
        import zipfile

        from django.core.files.uploadedfile import SimpleUploadedFile

        task = self.create_task("Import task")
        image = png_upload().read()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("images/sign.png", image)
        archive_upload = SimpleUploadedFile("dataset.zip", archive.getvalue(), content_type="application/zip")

        with override_settings(REQUESTS_SYNC=True):
            zip_response = self.client.post(
                f"/api/v1/tasks/{task['id']}/dataset/import/?format=auto",
                {"file": archive_upload},
                format="multipart",
            )
        self.assertEqual(zip_response.status_code, 202, zip_response.data)
        zip_state = self.client.get(f"/api/v1/requests/{zip_response.data['rq_id']}/")
        self.assertEqual(zip_state.status_code, 200, zip_state.data)
        self.assertEqual(zip_state.data["status"], "finished", zip_state.data)

        single_image = png_upload("single.png")
        with override_settings(REQUESTS_SYNC=True):
            image_response = self.client.post(
                f"/api/v1/tasks/{task['id']}/dataset/import/?format=auto",
                {"file": single_image},
                format="multipart",
            )
        self.assertEqual(image_response.status_code, 202, image_response.data)
        image_state = self.client.get(f"/api/v1/requests/{image_response.data['rq_id']}/")
        self.assertEqual(image_state.status_code, 200, image_state.data)
        self.assertEqual(image_state.data["status"], "finished", image_state.data)
        task_state = self.client.get(f"/api/v1/tasks/{task['id']}/")
        self.assertEqual(task_state.status_code, 200, task_state.data)
        self.assertEqual(task_state.data["image_count"], 2)

    def test_invalid_annotation_geometry_is_rejected(self):
        task = self.create_task("Geometry task")
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload()]},
            format="multipart",
        )
        image = uploaded.data["images"][0]
        response = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {"kind": "face", "shape_type": "rectangle", "points": [[50, 50], [20, 20]]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_polygon_annotation_is_saved_with_points(self):
        task = self.create_task("Polygon task")
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload()]},
            format="multipart",
        )
        image = uploaded.data["images"][0]
        response = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {"kind": "face", "shape_type": "polygon", "points": [[10, 10], [80, 10], [60, 60]]},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["shape_type"], "polygon")
        self.assertEqual(len(response.data["points"]), 3)

    def test_non_assignee_member_cannot_annotate_and_nonmember_cannot_read(self):
        task = self.create_task("Permissions task")
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload()]},
            format="multipart",
        )
        image = uploaded.data["images"][0]
        job = self.client.post("/api/v1/jobs/", {
            "dataset": task["id"], "assignee": self.worker.id, "quantity": 1,
        }, format="json")
        self.assertEqual(job.status_code, 201, job.data)

        annotator = User.objects.create_user(email="other-annotator@example.com", password="Pass-12345")
        repo.add_member(task["id"], annotator.id, Role.ANNOTATOR, self.owner.id)
        self.client.force_authenticate(annotator)
        forbidden = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {"kind": "face", "points": [[10, 10], [30, 30]]},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.data)

        outsider = User.objects.create_user(email="outsider@example.com", password="Pass-12345")
        self.client.force_authenticate(outsider)
        hidden = self.client.get(f"/api/v1/images/{image['id']}/annotations/")
        self.assertEqual(hidden.status_code, 404)

    def test_task_job_annotation_flow_uses_local_storage(self):
        with tempfile.TemporaryDirectory() as storage_dir, override_settings(
            STORAGE_BACKEND="local", STORAGE_DIR=storage_dir
        ):
            objects.reset()
            try:
                task = self.create_task("Local storage flow")
                uploaded = self.client.post(
                    f"/api/v1/tasks/{task['id']}/images/",
                    {"files": [png_upload()]},
                    format="multipart",
                )
                self.assertEqual(uploaded.status_code, 201, uploaded.data)
                image = uploaded.data["images"][0]
                media, _dataset = repo.media_for(self.owner.id, image["id"])
                image_path = Path(storage_dir) / media["storage"]["path"]
                self.assertTrue(image_path.is_file())

                job = self.client.post("/api/v1/jobs/", {
                    "dataset": task["id"], "assignee": self.worker.id, "quantity": 1,
                }, format="json")
                self.assertEqual(job.status_code, 201, job.data)
                self.client.force_authenticate(self.worker)
                annotation = self.client.post(
                    f"/api/v1/images/{image['id']}/annotations/",
                    {"kind": "ocr", "points": [[10, 10], [80, 40]], "text_value": "CVAT"},
                    format="json",
                )
                self.assertEqual(annotation.status_code, 201, annotation.data)
                self.assertTrue(
                    (Path(storage_dir) / annotation_snapshot_key(task["id"], image["id"])).is_file()
                )

                file_response = self.client.get(f"/api/v1/images/{image['id']}/file/")
                self.assertEqual(file_response.status_code, 200)
                self.assertEqual(file_response.content, image_path.read_bytes())
            finally:
                objects.reset()
