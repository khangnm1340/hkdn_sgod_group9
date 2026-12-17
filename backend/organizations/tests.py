import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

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
        self.send("get", f"/jobs/{job['id']}/export/", expected=403)
        self.send("post", f"/jobs/{job['id']}/dataset/export/", expected=403)
        self.send("post", "/tasks/", {"name": "Forbidden", "organization_id": self.org}, 403)
        self.send("post", f"/jobs/{job['id']}/assign/", {"assignee_id": self.worker.id}, 403)
        self.as_user(self.outsider)
        self.send("get", f"/tasks/{task['id']}/", expected=404)
        self.send("get", f"/jobs/{job['id']}/", expected=404)
        self.as_user(self.owner)
        self.send("delete", self.org_url + f"members/{self.worker.id}/", expected=409)
        self.send("delete", self.org_url, expected=409)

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
        move("return_to_annotation", assignee=self.worker)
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
