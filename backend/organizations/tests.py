import io
import json
import zipfile
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from datasets.ai_label import apply_prediction, run_task_predictions
from datasets.models import Image, Job, QCStatus

from .models import Invitation, Membership, Organization, Role


class OrganizationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username="owner", email="owner@example.com")
        self.supervisor = user_model.objects.create_user(username="supervisor", email="supervisor@example.com")
        self.worker = user_model.objects.create_user(username="worker", email="worker@example.com")
        self.old_worker = user_model.objects.create_user(username="previous", email="previous@example.com")
        self.validator = user_model.objects.create_user(username="validator", email="validator@example.com")
        self.outsider = user_model.objects.create_user(username="outsider", email="outsider@example.com")
        self.client = APIClient()
        self.as_user(self.owner)
        self.org = self.send("post", "/organizations/", {"name": "Label Space"}, 201)["id"]
        self.org_url = f"/organizations/{self.org}/"

    def as_user(self, user):
        self.client.force_authenticate(user)

    def send(self, method, path, data=None, expected=200):
        response = getattr(self.client, method)("/api/v1" + path, data=data, format="json")
        self.assertEqual(response.status_code, expected, response.content[:1500])
        return response.json() if response.content else None

    def members(self):
        for user, role in ((self.supervisor, Role.SUPERVISOR), (self.worker, Role.WORKER),
                           (self.old_worker, Role.WORKER), (self.validator, Role.WORKER)):
            Membership.objects.create(organization_id=self.org, user=user, role=role)

    def invite(self, email, role="worker", expected=201):
        return self.send("post", self.org_url + "invitations/", {"email": email, "role": role}, expected)

    def test_invitations_and_per_organization_roles(self):
        invite = self.invite("Worker@Example.com", "supervisor")
        self.invite(self.worker.email, expected=409)
        url = f"/invitations/{invite['id']}/respond/"
        self.as_user(self.outsider)
        self.send("post", url, {"decision": "accept"}, 404)
        self.as_user(self.worker)
        self.assertEqual(self.send("get", "/invitations/")[0]["id"], invite["id"])
        self.assertEqual(self.send("post", url, {"decision": "accept"})["status"], "accepted")
        other = self.send("post", "/organizations/", {"name": "Another org"}, 201)["id"]
        self.assertEqual(self.send("get", self.org_url)["my_role"], "supervisor")
        self.assertEqual(self.send("get", f"/organizations/{other}/")["my_role"], "owner")
        self.invite(self.validator.email, expected=403)
        self.as_user(self.owner)
        member_url = self.org_url + f"members/{self.worker.id}/"
        self.assertEqual(self.send("patch", member_url, {"role": "worker"})["role"], "worker")
        self.send("delete", self.org_url + f"members/{self.owner.id}/", expected=409)
        self.send("delete", member_url, expected=204)
        self.as_user(self.worker)
        self.send("get", self.org_url, expected=404)

    def test_expired_declined_and_revoked_invitations(self):
        self.invite("account-not-registered@example.com", expected=400)
        expired = self.invite(self.worker.email)
        Invitation.objects.filter(pk=expired["id"]).update(expires_at=timezone.now())
        pending = self.invite(self.worker.email)
        revoked = self.invite(self.validator.email)
        self.send("post", self.org_url + f"invitations/{revoked['id']}/revoke/")
        self.as_user(self.worker)
        self.send("post", f"/invitations/{expired['id']}/respond/", {"decision": "accept"}, 409)
        self.assertEqual(self.send("post", f"/invitations/{pending['id']}/respond/",
                                   {"decision": "decline"})["status"], "declined")
        self.as_user(self.validator)
        self.send("post", f"/invitations/{revoked['id']}/respond/", {"decision": "accept"}, 409)
        self.assertEqual(Organization.objects.get(pk=self.org).memberships.count(), 1)

    def test_organization_routes_work_with_the_existing_session_and_csrf(self):
        self.owner.set_password("organization-demo-test-password")
        self.owner.save(update_fields=["password"])
        browser = APIClient(enforce_csrf_checks=True)
        login = browser.post("/api/auth/login/", {
            "email": self.owner.email, "password": "organization-demo-test-password",
        }, format="json")
        self.assertEqual(login.status_code, 200, login.content)
        self.assertEqual(browser.get("/api/docs/").status_code, 200)
        response = browser.post(
            "/api/v1/organizations/", {"name": "Browser session"}, format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_job_annotation_import_obeys_scope_and_qc_lock(self):
        self.members()
        task = self.create_task(1)
        job = self.send("post", "/jobs/", {"task_id": task["id"], "quantity": 1,
                                          "assignee_id": self.worker.id}, 201)
        image = Job.objects.get(pk=job["id"]).images.get()
        url = f"/api/v1/jobs/{job['id']}/annotations/import/"

        def import_box(expected):
            doc = {"format": "annotation-platform", "version": 1, "annotations": [
                {"image_file_name": image.original_filename, "kind": "face", "bbox": [2, 3, 40, 30]},
            ]}
            file = SimpleUploadedFile("annotations.json", json.dumps(doc).encode(), content_type="application/json")
            response = self.client.post(url, {"file": file, "mode": "replace"}, format="multipart")
            self.assertEqual(response.status_code, expected, response.content)
            return response.json()

        self.as_user(self.supervisor)
        self.assertEqual(import_box(200)["added"], 1)
        self.as_user(self.worker)
        import_box(403)
        self.send("post", f"/jobs/{job['id']}/workflow/", {"action": "submit"})
        self.as_user(self.supervisor)
        import_box(409)
        self.send("post", f"/jobs/{job['id']}/workflow/",
                  {"action": "to_validation", "assignee_id": self.validator.id})
        self.as_user(self.validator)
        self.send("post", f"/jobs/{job['id']}/images/{image.id}/qc/", {"decision": "accepted"}, 201)
        self.as_user(self.supervisor)
        import_box(409)
        self.assertEqual(image.annotations.count(), 1)

    def create_task(self, quantity):
        task = self.send("post", "/tasks/", {"name": "Organization task", "organization_id": self.org}, 201)
        Image.objects.bulk_create([
            Image(task_id=task["id"], order=index, original_filename=f"{index}.png",
                  width=200, height=100, mime_type="image/png", size_bytes=50, sha256="0" * 64,
                  file_path=f"raw-images/{index}.png", uploaded_by=self.owner)
            for index in range(quantity)
        ])
        return task

    def test_task_and_job_access_is_scoped_to_role_and_assignment(self):
        self.members()
        self.as_user(self.supervisor)
        task = self.create_task(2)
        job = self.send("post", "/jobs/", {"task_id": task["id"], "quantity": 1,
                                          "assignee_id": self.worker.id}, 201)
        other_job = self.send("post", "/jobs/", {"task_id": task["id"], "quantity": 1,
                                                "assignee_id": self.old_worker.id}, 201)
        other_image = Job.objects.get(pk=other_job["id"]).images.get()
        self.as_user(self.worker)
        self.assertEqual([item["id"] for item in self.send("get", "/jobs/")], [job["id"]])
        self.send("get", f"/jobs/{other_job['id']}/", expected=404)
        self.send("get", f"/images/{other_image.id}/annotations/", expected=404)
        export = self.send("get", f"/jobs/{job['id']}/export/", {"include_images": "false"})
        self.assertEqual(len(export["images"]), 1)
        self.send("get", f"/jobs/{other_job['id']}/export/", expected=404)
        self.send("post", f"/jobs/{other_job['id']}/dataset/export/", expected=404)
        self.send("get", f"/tasks/{task['id']}/export/", expected=404)
        self.send("post", f"/tasks/{task['id']}/dataset/export/", expected=404)

        queued = self.send("post", f"/jobs/{job['id']}/dataset/export/", expected=202)
        result = self.send("get", f"/requests/{queued['rq_id']}/")
        self.assertEqual(result["status"], "finished", result)
        download = self.client.get(result["result_url"])
        self.assertEqual(download.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b"".join(download.streaming_content))) as archive:
            self.assertEqual(json.loads(archive.read("annotations.json"))["images"], export["images"])

        self.as_user(self.old_worker)
        self.assertEqual(self.client.get(result["result_url"]).status_code, 404)
        self.as_user(self.worker)
        self.send("post", "/tasks/", {"name": "Forbidden", "organization_id": self.org}, 403)
        self.send("post", f"/jobs/{job['id']}/assign/", {"assignee_id": self.worker.id}, 403)
        self.as_user(self.outsider)
        self.send("get", f"/tasks/{task['id']}/", expected=404)
        self.send("get", f"/jobs/{job['id']}/", expected=404)
        self.as_user(self.owner)
        self.send("delete", self.org_url + f"members/{self.worker.id}/", expected=409)
        self.send("delete", self.org_url, expected=409)
        self.as_user(self.supervisor)
        self.send("post", f"/jobs/{job['id']}/assign/", {"assignee_id": self.old_worker.id})
        self.as_user(self.worker)
        self.assertEqual(self.client.get(result["result_url"]).status_code, 404)

    def test_full_qc_90_accepted_and_10_reworked_on_the_same_job(self):
        self.members()
        task = self.create_task(100)
        job = self.send("post", "/jobs/", {"task_id": task["id"], "quantity": 100,
                                          "assignee_id": self.old_worker.id}, 201)
        job_url = f"/jobs/{job['id']}/"
        image_ids = list(Image.objects.filter(job_id=job["id"]).order_by("order").values_list("id", flat=True))

        def move(action, status=200, assignee=None):
            data = {"action": action}
            if assignee:
                data["assignee_id"] = assignee.id
            return self.send("post", job_url + "workflow/", data, status)

        def review(image_id, decision, status=201, comment="", annotation_id=None):
            body = {"decision": decision, "comment": comment}
            if annotation_id is not None:
                body["annotation_id"] = annotation_id
            return self.send("post", job_url + f"images/{image_id}/qc/", body, status)

        self.send("post", job_url + "assign/", {"assignee_id": self.outsider.id}, 400)
        self.send("post", job_url + "assign/", {"assignee_id": self.worker.id})
        self.as_user(self.worker)
        face = {"kind": "face", "shape_type": "rectangle", "points": [[1, 1], [40, 30]]}
        accepted_url = f"/images/{image_ids[0]}/annotations/"
        rejected_url = f"/images/{image_ids[-1]}/annotations/"
        saved = self.send("post", accepted_url, face, 201)
        bad = self.send("post", rejected_url, face, 201)
        move("submit")
        self.as_user(self.owner)
        move("to_validation", 409, self.worker)
        move("to_validation", 409, self.old_worker)
        move("to_validation", assignee=self.validator)
        self.send("delete", self.org_url + f"members/{self.worker.id}/", expected=409)
        self.as_user(self.validator)
        self.send("post", rejected_url, face, 403)
        review(image_ids[-1], "rejected", 400)
        for image_id in image_ids[:90]:
            review(image_id, "accepted")
        for image_id in image_ids[90:]:
            review(image_id, "rejected", comment="Correct the box size",
                   annotation_id=bad["id"] if image_id == image_ids[-1] else None)
        self.assertEqual(move("submit")["state"], "rejected")
        self.as_user(self.supervisor)
        move("to_acceptance", 409, self.supervisor)
        move("return_to_annotation", 400, self.old_worker)
        returned = move("return_to_annotation")
        self.assertEqual(returned["assignee_id"], self.worker.id)
        self.as_user(self.worker)
        self.assertEqual(len(self.send("get", job_url + "qc/",
                                       {"status": "rejected"})), 10)
        self.assertEqual(self.send("get", job_url + f"images/{image_ids[-1]}/qc/")[0]["comment"],
                         "Correct the box size")
        self.send("post", accepted_url, face, 403)
        self.send("put", accepted_url, {"annotations": []}, 403)
        self.send("patch", f"/annotations/{saved['id']}/", {"points": [[1, 1], [50, 40]]}, 403)
        self.send("delete", f"/annotations/{saved['id']}/", expected=403)
        self.send("patch", f"/annotations/{bad['id']}/", {"points": [[1, 1], [45, 35]]})
        move("start")
        move("submit", 409)
        for image_id in image_ids[90:]:
            review(image_id, "resubmitted")
        self.assertEqual(move("submit")["state"], "completed")
        self.as_user(self.supervisor)
        move("to_validation", assignee=self.validator)
        self.as_user(self.validator)
        review(image_ids[0], "accepted", 409)
        for image_id in image_ids[90:]:
            review(image_id, "accepted")
        move("submit")
        self.as_user(self.owner)
        move("to_acceptance", 400, self.worker)
        move("to_acceptance", assignee=self.supervisor)
        self.as_user(self.supervisor)
        finished = move("accept")
        self.assertEqual((finished["id"], finished["stage"], finished["state"], finished["status"]),
                         (job["id"], "acceptance", "completed", "completed"))
        self.assertEqual(finished["qc_progress"]["accepted"], 100)
        self.assertEqual(Image.objects.filter(job_id=job["id"], qc_status=QCStatus.ACCEPTED).count(), 100)
        self.assertEqual(self.send("get", accepted_url)["annotations"][0]["id"], saved["id"])
        self.assertEqual([e["status"] for e in self.send("get", job_url + f"images/{image_ids[-1]}/qc/")],
                         ["rejected", "resubmitted", "accepted"])
        history = self.send("get", job_url + "history/")
        self.assertEqual([row["assignee_id"] for row in history["assignments"]],
                         [self.old_worker.id, self.worker.id, self.validator.id,
                          self.worker.id, self.validator.id, self.supervisor.id])

    def test_split_all_images_into_ordered_manual_jobs(self):
        self.members()
        task = self.create_task(95)
        route = f"/tasks/{task['id']}/jobs/split/"
        self.as_user(self.supervisor)
        body = {"images_per_job": 10}
        self.send("post", route, {**body, "mode": "ai_label"}, 400)
        jobs = self.send("post", route, body, 201)["jobs"]
        self.assertEqual([job["seq"] for job in jobs], list(range(1, 11)))
        self.assertEqual([job["image_count"] for job in jobs], [10] * 9 + [5])
        self.assertEqual(list(Image.objects.filter(task_id=task["id"]).order_by("order").values_list(
            "job__seq", flat=True)), [index // 10 + 1 for index in range(95)])
        self.send("post", route, body, 409)
        self.send("get", f"/jobs/{jobs[0]['id']}/images/0/", {"prioritize_tag": "return"}, 400)

    def test_ai_labels_all_jobs_then_worker_finishes_without_qc(self):
        self.members()
        task = self.create_task(20)
        self.as_user(self.supervisor)
        split_url = f"/tasks/{task['id']}/jobs/split/"
        auto_url = f"/tasks/{task['id']}/auto-label/"
        self.send("post", auto_url, expected=409)
        jobs = self.send("post", split_url, {"images_per_job": 10}, 201)["jobs"]
        self.assertEqual([job["mode"] for job in jobs], ["manual", "manual"])
        with self.settings(AI_LABEL_PROVIDER=""):
            self.send("post", auto_url, expected=409)
        self.assertFalse(Job.objects.filter(task_id=task["id"], mode="ai_label").exists())
        with (
            self.settings(AI_LABEL_PROVIDER="test.provider"),
            patch("datasets.ai_label.enqueue_task_predictions") as enqueue,
            self.captureOnCommitCallbacks(execute=True),
        ):
            result = self.send("post", auto_url, expected=202)
            enqueue.assert_not_called()
        self.assertEqual(str(enqueue.call_args.args[0]), task["id"])
        enqueue.assert_called_once()
        self.assertEqual(result, {"task_id": task["id"], "job_count": 2, "pending": 20, "status": "queued"})
        activated = self.send("get", "/jobs/", {"task_id": task["id"]})
        self.assertCountEqual([job["id"] for job in activated], [job["id"] for job in jobs])
        self.assertTrue(all(job["mode"] == "ai_label" for job in activated))
        jobs = [next(item for item in activated if item["id"] == job["id"]) for job in jobs]
        job = jobs[0]
        self.assertEqual(job["ai_progress"], {"pending": 10, "correct": 0, "return": 0})
        self.assertNotIn("stage", job)
        base = f"/jobs/{job['id']}/"
        self.send("post", base + "assign/", {"assignee_id": self.worker.id})
        image_ids = list(Image.objects.filter(task_id=task["id"]).order_by("order").values_list("pk", flat=True))
        correct_image, empty_image = map(str, image_ids[:2])
        self.as_user(self.worker)
        self.send("post", auto_url, expected=404)
        self.send("post", base + "workflow/", {"action": "done"}, 409)
        face = {"kind": "face", "shape_type": "rectangle", "points": [[1, 1], [40, 30]]}
        self.send("post", f"/images/{correct_image}/annotations/", face, 403)

        low = {**face, "confidence": "0.8999"}
        high = {**face, "confidence": "0.90"}
        return_ids = set(image_ids[10:15])

        def predict(_image_bytes, *, image_id, job_id, task_id):
            if str(image_id) == empty_image:
                return []
            if image_id in return_ids:
                return [low] + [high] * 8  # 1/9 is above 10%.
            if str(image_id) == correct_image:
                return [low] + [high] * 9  # Exactly 10%.
            return [low] + [high] * 10  # 1/11 is below 10%.

        provider = Mock(side_effect=predict)
        with patch("datasets.ai_label.get_store") as storage:
            storage.return_value.get.return_value = b"test image"
            self.assertEqual(run_task_predictions(task["id"], provider), (20, 0))
            self.assertEqual(run_task_predictions(task["id"], provider), (0, 0))
        self.assertEqual(provider.call_count, 20)
        self.assertEqual(self.send("get", base)["ai_progress"], {"pending": 0, "correct": 9, "return": 1})
        self.as_user(self.supervisor)
        self.assertEqual(self.send("post", auto_url)["status"], "finished")
        self.assertEqual(self.send("get", f"/jobs/{jobs[1]['id']}/")["ai_progress"],
                         {"pending": 0, "correct": 5, "return": 5})
        self.assertEqual(apply_prediction(correct_image, []), "correct")
        self.as_user(self.worker)
        first = self.send("get", base + "images/0/", {"prioritize_tag": "return"})
        self.assertEqual(first["image"]["id"], empty_image)
        self.assertEqual(first["image"]["ai_tag"], "return")
        self.assertEqual(first["annotations"], [])
        next_image = self.send("get", base + "images/1/", {"prioritize_tag": "return"})
        self.assertEqual(next_image["image"]["id"], correct_image)
        self.assertEqual(len(next_image["annotations"]), 10)
        self.send("post", f"/images/{correct_image}/annotations/", face, 201)
        self.send("get", base + "qc/", expected=409)
        self.send("post", base + "workflow/", {"action": "submit"}, 409)
        self.send("post", base + "workflow/", {"action": "done"}, 409)
        self.send("post", f"/images/{empty_image}/annotations/", face, 201)
        finished = self.send("post", base + "workflow/", {"action": "done"})
        self.assertEqual((finished["state"], finished["status"], finished["can_edit"]),
                         ("completed", "completed", False))
        self.assertNotIn("stage", finished)
        self.send("post", f"/images/{empty_image}/annotations/", face, 403)

        self.as_user(self.supervisor)
        second = f"/jobs/{jobs[1]['id']}/"
        self.send("post", second + "assign/", {"assignee_id": self.validator.id})
        self.as_user(self.validator)
        self.send("post", second + "workflow/", {"action": "done", "empty_image_ids": [correct_image]}, 400)
        self.send("post", second + "workflow/", {
            "action": "done", "empty_image_ids": [str(image_id) for image_id in return_ids],
        })
        self.assertEqual(Image.objects.filter(job_id=jobs[1]["id"], ai_reviewed_empty=True).count(), 5)

    def test_auto_label_preserves_jobs_with_manual_work(self):
        self.members()
        task = self.create_task(4)
        self.as_user(self.supervisor)
        url = f"/tasks/{task['id']}/"
        jobs = self.send("post", url + "jobs/split/", {"images_per_job": 2}, 201)["jobs"]
        first_job_url = f"/jobs/{jobs[0]['id']}/"
        self.send("post", first_job_url + "assign/", {"assignee_id": self.worker.id})
        image_id = self.send("get", first_job_url + "images/0/")["image"]["id"]
        self.as_user(self.worker)
        face = {"kind": "face", "shape_type": "rectangle", "points": [[1, 1], [40, 30]]}
        self.send("post", f"/images/{image_id}/annotations/", face, 201)

        self.as_user(self.supervisor)
        with self.settings(AI_LABEL_PROVIDER="test.provider"):
            self.send("post", url + "auto-label/", expected=409)
        self.assertEqual(Job.objects.filter(task_id=task["id"], mode="manual").count(), 2)
        self.assertEqual(Image.objects.get(pk=image_id).annotations.count(), 1)
