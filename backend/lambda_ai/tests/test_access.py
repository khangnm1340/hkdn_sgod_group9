"""AI endpoints need a login and the same rights as manual annotation."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from annotations.models import Annotation
from datasets import repo
from datasets.models import Job, JobStage
from functions.models import NativeFunction
from lambda_ai.models import LambdaRequest
from organizations.models import Membership, Organization, Role
from store.db import new_id, now
from store.objects import get_store

INVOKE = "lambda_ai.client.NuclioClient.invoke_function"
MODEL = "/api/lambda/functions/paddleocr-vietocr/invoke"
RESULT = {"annotations": [{"kind": "ocr", "shape": "rectangle", "points": [[10, 10], [80, 40]],
                           "transcription": "AI", "confidence": 0.95}], "metrics": {}}


class AIAccessTests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner, self.worker, self.outsider = (
            users.create_user(username=name, email=f"{name}@example.com") for name in ("owner", "worker", "outsider"))

    def make_task(self, organization=None):
        task = repo.create_task("Task", "", self.owner.id, organization_id=organization and organization.pk)
        image_id = new_id()
        key = f"raw-images/{task['_id']}/{image_id}.png"
        get_store().put(key, b"image")
        repo.insert_image([{
            "_id": image_id, "task_id": task["_id"], "original_filename": "a.png", "width": 200, "height": 100,
            "order": 1, "mime_type": "image/png", "size_bytes": 5, "sha256": "0" * 64, "storage": {"path": key},
            "uploaded_by": self.owner.id, "created_at": now(),
        }])
        repo.insert_annotations([repo.new_annotation_doc(
            task["_id"], image_id, 1, "ocr", 1, 1, 20, 20, "manual", self.owner.id, "manual")])
        return task["_id"], image_id

    def texts(self, image_id):
        return list(Annotation.objects.filter(image_id=image_id).values_list("transcription", flat=True))

    def post(self, url, data, expected):
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response

    def test_anonymous_users_are_refused_everywhere(self):
        task_id, image_id = self.make_task()
        run = LambdaRequest.objects.create(function_id="paddleocr-vietocr", task_id=task_id)
        with patch(INVOKE, return_value=RESULT) as invoke:
            for url in ("/api/lambda/functions", "/api/lambda/functions/paddleocr-vietocr",
                        "/api/lambda/requests", f"/api/lambda/requests/{run.id}"):
                self.assertEqual(self.client.get(url).status_code, 403, url)
            self.assertEqual(self.client.delete(f"/api/lambda/requests/{run.id}").status_code, 403)
            self.post(MODEL, {"image_id": image_id, "save_to_db": True}, 403)
            self.post("/api/lambda/functions/paddleocr-vietocr", {"image_id": image_id}, 403)
            self.post("/api/lambda/requests", {"function_id": "paddleocr-vietocr", "task_id": task_id}, 403)
        invoke.assert_not_called()
        self.assertEqual(self.texts(image_id), ["manual"])

    def test_other_users_cannot_use_a_task_or_see_its_runs(self):
        task_id, image_id = self.make_task()
        run = LambdaRequest.objects.create(function_id="paddleocr-vietocr", task_id=task_id)
        native = NativeFunction.objects.create(owner=self.outsider, name="x", url="https://model.example")
        self.client.force_authenticate(self.outsider)
        with patch("functions.views.urllib.request.urlopen") as urlopen:
            self.post(f"/api/functions/{native.id}/invoke", {"image_id": image_id, "save_to_db": True}, 404)
        urlopen.assert_not_called()
        with patch(INVOKE, return_value=RESULT) as invoke:
            self.post(MODEL, {"image_id": image_id}, 404)
            self.post("/api/lambda/requests", {"function_id": "paddleocr-vietocr", "task_id": task_id}, 404)
        invoke.assert_not_called()
        self.assertEqual(self.client.get("/api/lambda/requests").data, [])
        self.assertEqual(self.client.get(f"/api/lambda/requests/{run.id}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/lambda/requests/{run.id}").status_code, 404)
        self.assertEqual(self.texts(image_id), ["manual"])

    def test_owner_can_run_and_save(self):
        task_id, image_id = self.make_task()
        self.client.force_authenticate(self.owner)
        with patch(INVOKE, return_value=RESULT):
            self.post(MODEL, {"image_id": image_id}, 200)
            self.assertEqual(self.texts(image_id), ["manual"])
            self.post(MODEL, {"image_id": image_id, "save_to_db": True}, 200)
            self.assertEqual(self.texts(image_id), ["AI"])
            run = self.post("/api/lambda/requests", {"function_id": "paddleocr-vietocr", "task_id": task_id}, 202)
        self.assertEqual(self.client.get(f"/api/lambda/requests/{run.data['id']}").data["status"], "finished")

    def test_organization_rules(self):
        organization = Organization.objects.create(name="Org")
        Membership.objects.create(organization=organization, user=self.owner, role=Role.OWNER)
        Membership.objects.create(organization=organization, user=self.worker, role=Role.WORKER)
        task_id, image_id = self.make_task(organization)
        job = Job.objects.create(task_id=task_id, seq=1, assignee=self.worker, quantity=1, created_by=self.owner,
                                 created_at=now(), updated_at=now())
        repo.Image.objects.filter(pk=image_id).update(job=job)
        run = {"function_id": "paddleocr-vietocr", "task_id": task_id}
        save = {"image_id": image_id, "save_to_db": True}
        with patch(INVOKE, return_value=RESULT) as invoke:
            self.client.force_authenticate(self.worker)
            self.post("/api/lambda/requests", run, 404)  # only managers run a whole task
            self.post(MODEL, save, 200)
            Job.objects.filter(pk=job.pk).update(stage=JobStage.VALIDATION)
            invoke.reset_mock()
            self.post(MODEL, save, 403)
            self.client.force_authenticate(self.owner)
            self.post("/api/lambda/requests", run, 409)  # locked for QC
            invoke.assert_not_called()
            self.assertFalse(LambdaRequest.objects.exists())
            Job.objects.filter(pk=job.pk).update(stage=JobStage.ANNOTATION)
            self.post("/api/lambda/requests", run, 202)
            self.assertEqual(LambdaRequest.objects.get().status, "finished")
