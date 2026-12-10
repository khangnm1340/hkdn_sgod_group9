import io
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from annotations.models import Annotation
from datasets import repo
from datasets.models import Task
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
        self.owner = User.objects.create_user(username="owner", email="owner@example.com", password="Pass-12345")
        self.other = User.objects.create_user(username="other", email="other@example.com", password="Pass-12345")
        objects.reset()
        self.addCleanup(objects.reset)
        self.client.force_authenticate(self.owner)

    def create_task(self, name="MVP task", **extra):
        response = self.client.post("/api/v1/tasks/", {
            "name": name,
            "description": "MVP flow",
            **extra,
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
            "task_id": task["id"],
            "quantity": 1,
        }, format="json")
        self.assertEqual(job_response.status_code, 201, job_response.data)

        annotation_response = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {
                "kind": "ocr",
                "shape_type": "rectangle",
                "points": [[10, 12], [90, 50]],
                "text_value": "STOP",
            },
            format="json",
        )
        self.assertEqual(annotation_response.status_code, 201, annotation_response.data)
        self.assertEqual(annotation_response.data["image_id"], image["id"])
        self.assertNotIn("media_id", annotation_response.data)
        self.assertEqual(annotation_response.data["attributes"], {})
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
        exported = self.client.get(f"/api/v1/tasks/{task['id']}/export/?include_images=false")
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

        # An existing task cannot receive more images, even via dataset import.
        with override_settings(REQUESTS_SYNC=True):
            rejected = self.client.post(
                f"/api/v1/tasks/{task['id']}/dataset/import/?format=auto",
                {"file": png_upload("extra.png")},
                format="multipart",
            )
            self.assertEqual(rejected.status_code, 409, rejected.data)
            self.assertEqual(rejected.data["error"]["code"], "task_has_images")
            self.assertNotIn("rq_id", rejected.data)
            rejected_zip = self.client.post(
                f"/api/v1/tasks/{task['id']}/dataset/import/?format=auto",
                {"file": SimpleUploadedFile("again.zip", archive.getvalue(), content_type="application/zip")},
                format="multipart",
            )
        self.assertEqual(rejected_zip.status_code, 409, rejected_zip.data)
        self.assertEqual(rejected_zip.data["error"]["code"], "task_has_images")
        self.assertNotIn("rq_id", rejected_zip.data)
        task_state = self.client.get(f"/api/v1/tasks/{task['id']}/")
        self.assertEqual(task_state.status_code, 200, task_state.data)
        self.assertEqual(task_state.data["image_count"], 1)

        # Single-image import still works as the initial load of another task.
        single_task = self.create_task("Single image import task")
        with override_settings(REQUESTS_SYNC=True):
            image_response = self.client.post(
                f"/api/v1/tasks/{single_task['id']}/dataset/import/?format=auto",
                {"file": png_upload("single.png")},
                format="multipart",
            )
        self.assertEqual(image_response.status_code, 202, image_response.data)
        image_state = self.client.get(f"/api/v1/requests/{image_response.data['rq_id']}/")
        self.assertEqual(image_state.status_code, 200, image_state.data)
        self.assertEqual(image_state.data["status"], "finished", image_state.data)
        single_state = self.client.get(f"/api/v1/tasks/{single_task['id']}/")
        self.assertEqual(single_state.status_code, 200, single_state.data)
        self.assertEqual(single_state.data["image_count"], 1)

    def test_local_upload_is_allowed_only_when_task_is_empty(self):
        task = self.create_task("Initial upload only")
        url = f"/api/v1/tasks/{task['id']}/images/"
        initial = self.client.post(url, {"files": [png_upload("a.png"), png_upload("b.png")]},
                                   format="multipart")
        self.assertEqual(initial.status_code, 201, initial.data)
        self.assertEqual([m["ordinal"] for m in initial.data["images"]], [0, 1])
        image_ids = [m["id"] for m in initial.data["images"]]
        for names in (("c.png",), ("d.png", "e.png")):
            with self.subTest(names=names):
                rejected = self.client.post(url, {"files": [png_upload(n) for n in names]},
                                            format="multipart")
                self.assertEqual(rejected.status_code, 409, rejected.data)
                self.assertEqual(rejected.data["error"]["code"], "task_has_images")
        self.assertEqual([m["_id"] for m in repo.image_list(task["id"])], image_ids)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(url, {"files": [png_upload()]}, format="multipart").status_code, 404)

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

    def test_non_owner_cannot_access_task_images(self):
        task = self.create_task("Permissions task")
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload()]},
            format="multipart",
        )
        image = uploaded.data["images"][0]
        job = self.client.post("/api/v1/jobs/", {
            "task_id": task["id"], "quantity": 1,
        }, format="json")
        self.assertEqual(job.status_code, 201, job.data)

        self.client.force_authenticate(self.other)
        hidden = self.client.post(
            f"/api/v1/images/{image['id']}/annotations/",
            {"kind": "face", "points": [[10, 10], [30, 30]]},
            format="json",
        )
        self.assertEqual(hidden.status_code, 404, hidden.data)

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
                image_doc, _task = repo.image_for(self.owner.id, image["id"])
                image_path = Path(storage_dir) / image_doc["storage"]["path"]
                self.assertTrue(image_path.is_file())

                job = self.client.post("/api/v1/jobs/", {
                    "task_id": task["id"], "quantity": 1,
                }, format="json")
                self.assertEqual(job.status_code, 201, job.data)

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

    def test_edit_annotation_without_label_or_version_and_delete(self):
        task = self.create_task()
        url = f"/api/v1/tasks/{task['id']}/images/"
        image = self.client.post(url, {"files": [png_upload()]}, format="multipart").data["images"][0]
        listing = f"/api/v1/images/{image['id']}/annotations/"
        created = self.client.post(listing, {
            "kind": "face", "points": [[10, 10], [40, 40]],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"/api/v1/annotations/{created.data['id']}/"
        for field in ("label", "version", "updated_by"):
            self.assertNotIn(field, created.data)
        update = self.client.patch(detail, {
            "kind": "ocr", "points": [[10, 10], [60, 60]], "transcription": " gán nhãn ",
        }, format="json")
        self.assertEqual(update.status_code, 200, update.data)
        self.assertEqual(update.data["bbox"], [10, 10, 50, 50])
        self.assertEqual(update.data["transcription"], " gán nhãn ")
        update = self.client.patch(detail, {"transcription": "Nội dung mới"}, format="json")
        self.assertEqual(update.data["transcription"], "Nội dung mới")
        update = self.client.patch(detail, {"kind": "face"}, format="json")
        self.assertEqual(update.status_code, 200, update.data)
        self.assertIsNone(update.data["transcription"])
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_navigation_is_job_scoped_and_owner_only(self):
        task = self.create_task()
        images = f"/api/v1/tasks/{task['id']}/images/"
        uploaded = self.client.post(images, {"files": [png_upload(f"{n}.png") for n in range(3)]},
                                    format="multipart")
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        image_ids = [m["id"] for m in uploaded.data["images"]]

        job = self.client.post("/api/v1/jobs/", {
            "task_id": task["id"], "quantity": 2,
        }, format="json")
        self.assertEqual(job.status_code, 201, job.data)
        other_job = self.client.post("/api/v1/jobs/", {
            "task_id": task["id"], "quantity": 1,
        }, format="json")
        self.assertEqual(other_job.status_code, 201, other_job.data)
        job_images = f"/api/v1/jobs/{job.data['id']}/images/"
        other_images = f"/api/v1/jobs/{other_job.data['id']}/images/"

        # Navigation is zero-based and scoped to a job, not the entire task.
        first = self.client.get(job_images + "0/")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["image"]["id"], image_ids[0])
        self.assertEqual(first.data["total_images"], 2)
        self.assertIsNone(first.data["previous_ordinal"])
        self.assertEqual(first.data["next_ordinal"], 1)
        last = self.client.get(job_images + "1/")
        self.assertEqual(last.status_code, 200, last.data)
        self.assertEqual(last.data["image"]["id"], image_ids[1])
        self.assertEqual(last.data["previous_ordinal"], 0)
        self.assertIsNone(last.data["next_ordinal"])
        self.assertEqual(self.client.get(job_images + "2/").status_code, 404)

        # The second job starts at ordinal 0 even though its image is third in the task.
        other_first = self.client.get(other_images + "0/")
        self.assertEqual(other_first.status_code, 200, other_first.data)
        self.assertEqual(other_first.data["image"]["id"], image_ids[2])
        self.assertEqual(other_first.data["total_images"], 1)
        self.assertIsNone(other_first.data["previous_ordinal"])
        self.assertIsNone(other_first.data["next_ordinal"])

        # No image-list API is needed to navigate the job.
        self.assertEqual([m["ordinal"] for m in uploaded.data["images"]], [0, 1, 2])
        self.assertEqual(self.client.get(images).status_code, 405)
        self.assertEqual(self.client.get(job_images).status_code, 404)
        self.assertEqual(self.client.get(other_images).status_code, 404)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(images).status_code, 405)
        self.assertEqual(self.client.get(job_images + "0/").status_code, 404)
        self.assertEqual(self.client.get(job_images + "1/").status_code, 404)
        self.assertEqual(self.client.get(other_images + "0/").status_code, 404)
        export = self.client.post(f"/api/v1/tasks/{task['id']}/dataset/export/")
        self.assertEqual(export.status_code, 404)


    # Dynamic attributes: definitions belong to Task; values belong to Annotation.
    @staticmethod
    def attribute_definitions():
        return {
            "ocr": [
                {"name": "language", "input_type": "select", "values": ["vi", "en"], "default_value": "vi"},
                {"name": "quality", "input_type": "radio", "values": ["clear", "blurred"], "default_value": "clear"},
                {"name": "note", "input_type": "text", "default_value": ""},
            ],
            "face": [
                {"name": "wearing_mask", "input_type": "checkbox", "default_value": False},
                {"name": "difficulty", "input_type": "number", "default_value": 1},
            ],
        }

    def attribute_flow(self):
        task = self.create_task("Dynamic attributes", attributes=self.attribute_definitions())
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/", {"files": [png_upload()]}, format="multipart"
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        image = uploaded.data["images"][0]
        job = self.client.post("/api/v1/jobs/", {"task_id": task["id"], "quantity": 1}, format="json")
        self.assertEqual(job.status_code, 201, job.data)
        return task, image, job.data, f"/api/v1/images/{image['id']}/annotations/"

    @staticmethod
    def ocr_payload(**extra):
        return {"kind": "ocr", "shape_type": "rectangle", "points": [[10, 12], [90, 50]],
                "transcription": "HELLO", **extra}

    def test_task_attribute_definitions_are_dynamic_and_persisted(self):
        definitions = self.attribute_definitions()
        task = self.create_task(attributes=definitions)
        self.assertEqual(task["attributes"], definitions)
        self.assertEqual(Task.objects.get(pk=task["id"]).attributes, definitions)
        response = self.client.get(f"/api/v1/tasks/{task['id']}/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["attributes"], definitions)
        other = self.create_task("Another task", attributes={"ocr": [
            {"name": "custom_note", "input_type": "text", "default_value": ""},
        ]})
        self.assertNotEqual(other["attributes"], definitions)
        self.assertEqual(self.create_task("No attributes")["attributes"], {})

    def test_invalid_attribute_definitions_are_rejected(self):
        spec = self.attribute_definitions()["ocr"][0]
        invalid = [
            {"unknown": [spec]},
            {"ocr": [spec, spec]},
            {"ocr": [{**spec, "default_value": "jp"}]},
            {"ocr": [{**spec, "values": []}]},
            {"ocr": [{"name": "x", "input_type": "unknown", "default_value": ""}]},
            {"face": [{"name": "mask", "input_type": "checkbox", "default_value": "false"}]},
        ]
        before = Task.objects.count()
        for definitions in invalid:
            with self.subTest(definitions=definitions):
                response = self.client.post("/api/v1/tasks/", {"name": "Invalid", "attributes": definitions}, format="json")
                self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Task.objects.count(), before)

    def test_rectangle_and_polygon_attributes_use_defaults_and_independent_values(self):
        _, _, _, url = self.attribute_flow()
        first = self.client.post(url, self.ocr_payload(), format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["attributes"], {"language": "vi", "quality": "clear", "note": ""})
        second = self.client.post(url, self.ocr_payload(shape_type="polygon", points=[[10, 10], [80, 10], [60, 60]],
                                  attributes={"language": "en"}), format="json")
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(second.data["attributes"], {"language": "en", "quality": "clear", "note": ""})
        self.assertEqual(Annotation.objects.get(pk=first.data["id"]).attributes["language"], "vi")
        self.assertEqual(Annotation.objects.get(pk=second.data["id"]).attributes["language"], "en")

    def test_patch_attribute_resize_and_edit_ocr_preserve_other_values(self):
        _, _, _, url = self.attribute_flow()
        created = self.client.post(url, self.ocr_payload(attributes={"language": "en", "note": "sign"}), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"/api/v1/annotations/{created.data['id']}/"
        expected = {"language": "en", "quality": "blurred", "note": "sign"}
        for payload in ({"attributes": {"quality": "blurred"}}, {"points": [[20, 20], [100, 80]]}, {"transcription": "HELLO WORLD"}):
            result = self.client.patch(detail, payload, format="json")
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.data["attributes"], expected)
        saved = Annotation.objects.get(pk=created.data["id"])
        self.assertEqual(saved.attributes, expected)
        self.assertEqual(saved.transcription, "HELLO WORLD")
        self.assertEqual(saved.points, [[20, 20], [100, 80]])

    def test_change_kind_resets_attributes_to_new_kind_defaults(self):
        _, _, _, url = self.attribute_flow()
        created = self.client.post(url, self.ocr_payload(attributes={"language": "en"}), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"/api/v1/annotations/{created.data['id']}/"
        face = self.client.patch(detail, {"kind": "face"}, format="json")
        self.assertEqual(face.status_code, 200, face.data)
        self.assertEqual(face.data["attributes"], {"wearing_mask": False, "difficulty": 1})
        self.assertIsNone(face.data["transcription"])
        self.assertEqual(face.data["points"], created.data["points"])
        ocr = self.client.patch(detail, {"kind": "ocr", "transcription": "NEW", "attributes": {"quality": "blurred"}}, format="json")
        self.assertEqual(ocr.status_code, 200, ocr.data)
        self.assertEqual(ocr.data["attributes"], {"language": "vi", "quality": "blurred", "note": ""})

    def test_invalid_attribute_values_do_not_change_database(self):
        _, image, _, url = self.attribute_flow()
        for values in ({"language": "jp"}, {"language": 1}, {"wearing_mask": True}, {"unknown": "x"}, {"note": False}):
            with self.subTest(values=values):
                result = self.client.post(url, self.ocr_payload(attributes=values), format="json")
                self.assertEqual(result.status_code, 400, result.data)
        self.assertFalse(Annotation.objects.filter(image_id=image["id"]).exists())
        for values in ({"wearing_mask": "true"}, {"difficulty": True}, {"difficulty": "2"}):
            result = self.client.post(url, {"kind": "face", "points": [[10, 10], [40, 40]], "attributes": values}, format="json")
            self.assertEqual(result.status_code, 400, result.data)
        created = self.client.post(url, self.ocr_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"/api/v1/annotations/{created.data['id']}/"
        bad = self.client.patch(detail, {"attributes": {"language": "jp"}}, format="json")
        self.assertEqual(bad.status_code, 400, bad.data)
        self.assertEqual(Annotation.objects.get(pk=created.data["id"]).attributes, created.data["attributes"])

    def test_save_annotations_and_navigation_return_attributes(self):
        task, image, job, url = self.attribute_flow()
        saved = self.client.put(url, {"annotations": [
            self.ocr_payload(attributes={"language": "en"}),
            {"kind": "face", "points": [[10, 10], [40, 40]], "attributes": {"wearing_mask": True, "difficulty": 2.5}},
        ]}, format="json")
        self.assertEqual(saved.status_code, 200, saved.data)
        expected = {"ocr": {"language": "en", "quality": "clear", "note": ""},
                    "face": {"wearing_mask": True, "difficulty": 2.5}}
        nav = self.client.get(f"/api/v1/jobs/{job['id']}/images/0/")
        self.assertEqual(nav.status_code, 200, nav.data)
        self.assertEqual({a["kind"]: a["attributes"] for a in nav.data["annotations"]}, expected)
        invalid = self.client.put(url, {"annotations": [self.ocr_payload(), self.ocr_payload(attributes={"language": "jp"})]}, format="json")
        self.assertEqual(invalid.status_code, 400, invalid.data)
        self.assertEqual({a.kind: a.attributes for a in Annotation.objects.filter(image_id=image["id"])}, expected)
        exported = self.client.get(f"/api/v1/tasks/{task['id']}/export/?include_images=false")
        self.assertEqual(exported.status_code, 200)
        doc = json.loads(exported.content)
        self.assertEqual(doc["attributes"], task["attributes"])
        self.assertEqual({a["kind"]: a["attributes"] for a in doc["annotations"]}, expected)

    def test_non_owner_cannot_read_edit_or_delete_attributes(self):
        task, image, job, url = self.attribute_flow()
        created = self.client.post(url, self.ocr_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        detail = f"/api/v1/annotations/{created.data['id']}/"
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/tasks/{task['id']}/").status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.patch(detail, {"attributes": {"language": "en"}}, format="json").status_code, 404)
        self.assertEqual(self.client.put(url, {"annotations": []}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/jobs/{job['id']}/images/0/").status_code, 404)
        self.assertEqual(Annotation.objects.get(pk=created.data["id"]).attributes, created.data["attributes"])

    def test_reopen_job_restores_position_and_saved_annotation(self):
        task = self.create_task("Resume annotation", attributes=self.attribute_definitions())
        uploaded = self.client.post(
            f"/api/v1/tasks/{task['id']}/images/",
            {"files": [png_upload("first.png"), png_upload("second.png")]},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        image_id = uploaded.data["images"][1]["id"]
        job = self.client.post("/api/v1/jobs/", {"task_id": task["id"], "quantity": 2}, format="json")
        self.assertEqual(job.status_code, 201, job.data)
        job_url = f"/api/v1/jobs/{job.data['id']}/"
        initial = self.client.get(job_url)
        self.assertEqual(initial.status_code, 200, initial.data)
        self.assertEqual(initial.data["resume_ordinal"], 0)
        self.assertEqual(self.client.get(job_url + "images/1/").status_code, 200)
        position = self.client.patch(job_url, {"last_image_id": image_id}, format="json")
        self.assertEqual(position.status_code, 200, position.data)
        created = self.client.post(
            f"/api/v1/images/{image_id}/annotations/",
            self.ocr_payload(attributes={"language": "en"}), format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)

        # Reopen from a new client, with no frontend state carried over.
        from rest_framework.test import APIClient
        reopened = APIClient()
        reopened.force_authenticate(self.owner)
        detail = reopened.get(job_url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["last_image_id"], image_id)
        self.assertEqual(detail.data["resume_ordinal"], 1)
        nav = reopened.get(job_url + f"images/{detail.data['resume_ordinal']}/")
        self.assertEqual(nav.status_code, 200, nav.data)
        self.assertEqual(nav.data["image"]["id"], image_id)
        self.assertEqual(len(nav.data["annotations"]), 1)
        restored = nav.data["annotations"][0]
        self.assertEqual(restored["id"], created.data["id"])
        self.assertEqual(restored["transcription"], "HELLO")
        self.assertEqual(restored["attributes"], created.data["attributes"])
