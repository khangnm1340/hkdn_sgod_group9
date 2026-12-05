
from .geometry import POLYGON, RECTANGLE
from .models import Annotation
from .tests import AnnotationApiTestCase


class OCRIntegrationTests(AnnotationApiTestCase):

    def create_box(self, kind="ocr", **extra):

        payload = {
            "kind": kind,
            "shape": RECTANGLE,
            "points": [[10, 10], [50, 40]],
        }

        payload.update(extra)

        return self.client.post(
            f"/api/v1/images/{self.image.id}/annotations/",
            payload,
            format="json",
        )

    def patch_box(self, created, **extra):

        self.assertEqual(created.status_code, 201)

        return self.client.patch(
            f"/api/v1/annotations/{created.data['id']}/",
            extra,
            format="json",
        )

    def test_create_ocr_empty(self):

        r = self.create_box()

        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["transcription"], "")

    def test_create_polygon_and_save(self):

        r = self.create_box(
            shape=POLYGON,
            points=[
                [10, 10],
                [60, 10],
                [30, 40],
            ],
            transcription="Hello",
        )

        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["shape"], POLYGON)

        annotation = Annotation.objects.get(
            pk=r.data["id"]
        )

        self.assertEqual(
            annotation.transcription,
            "Hello",
        )

    def test_face_rejects_text(self):

        for text in ("Hello", ""):

            r = self.create_box(
                kind="face",
                transcription=text,
            )

            self.assertEqual(r.status_code, 400)

        self.assertEqual(
            Annotation.objects.count(),
            0,
        )

    def test_face_accepts_null(self):

        r = self.create_box(
            kind="face",
            transcription=None,
        )

        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["kind"], "face")
        self.assertIsNone(r.data["transcription"])

    def test_edit_ocr_and_preserve_whitespace(self):

        r = self.patch_box(
            self.create_box(),
            transcription=" Hello ",
        )

        self.assertEqual(r.status_code, 200)

        self.assertEqual(
            r.data["transcription"],
            " Hello ",
        )

        self.assertEqual(
            Annotation.objects.get(
                pk=r.data["id"]
            ).transcription,
            " Hello ",
        )

    def test_edit_face_rejected(self):

        r = self.patch_box(
            self.create_box(kind="face"),
            transcription="No",
        )

        self.assertEqual(r.status_code, 400)

    def test_resize_keeps_text(self):

        r = self.patch_box(
            self.create_box(transcription="Keep"),
            points=[[20, 20], [80, 70]],
        )

        self.assertEqual(r.status_code, 200)

        self.assertEqual(
            r.data["transcription"],
            "Keep",
        )

        self.assertEqual(r.data["kind"], "ocr")

    def test_ocr_to_face(self):

        created = self.create_box(
            kind="ocr",
            transcription="Old",
        )

        r = self.patch_box(
            created,
            kind="face",
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["kind"], "face")
        self.assertIsNone(r.data["transcription"])

        # Annotation ID must remain unchanged
        self.assertEqual(
            r.data["id"],
            created.data["id"],
        )

        # Geometry must remain unchanged
        self.assertEqual(
            r.data["points"],
            created.data["points"],
        )

        self.assertEqual(
            r.data["shape"],
            created.data["shape"],
        )

        # Verify database
        annotation = Annotation.objects.get(
            pk=created.data["id"]
        )

        self.assertEqual(annotation.kind, "face")
        self.assertIsNone(annotation.transcription)

    def test_face_to_ocr(self):

        created = self.create_box(kind="face")

        r = self.patch_box(
            created,
            kind="ocr",
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["transcription"], "")

        self.assertEqual(
            r.data["id"],
            created.data["id"],
        )

        annotation = Annotation.objects.get(
            pk=created.data["id"]
        )

        self.assertEqual(annotation.kind, "ocr")
        self.assertEqual(annotation.transcription, "")

    def test_ocr_to_ocr(self):

        r = self.patch_box(
            self.create_box(transcription="Keep"),
            kind="ocr",
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["transcription"], "Keep")

    def test_update_all(self):

        created = self.create_box(kind="face")

        r = self.patch_box(
            created,
            kind="ocr",
            points=[[20, 20], [90, 70]],
            transcription="New",
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["transcription"], "New")

        self.assertEqual(
            r.data["id"],
            created.data["id"],
        )

        self.assertEqual(
            r.data["points"],
            [[20.0, 20.0], [90.0, 70.0]],
        )

        annotation = Annotation.objects.get(
            pk=created.data["id"]
        )

        self.assertEqual(annotation.kind, "ocr")
        self.assertEqual(annotation.transcription, "New")

        self.assertEqual(
            annotation.points,
            [[20.0, 20.0], [90.0, 70.0]],
        )

    def test_null_ocr_rejected(self):

        self.assertEqual(
            self.create_box(
                transcription=None,
            ).status_code,
            400,
        )

        self.assertEqual(
            self.patch_box(
                self.create_box(),
                transcription=None,
            ).status_code,
            400,
        )

    def test_last_transcription_write_wins(self):

        created = self.create_box(
            transcription="Original",
        )

        first = self.patch_box(
            created,
            transcription="First edit",
        )

        self.assertEqual(first.status_code, 200)

        r = self.patch_box(
            created,
            transcription="Changed",
        )

        self.assertEqual(r.status_code, 200)

        self.assertEqual(
            r.data["transcription"],
            "Changed",
        )

        self.assertEqual(
            Annotation.objects.get(
                pk=created.data["id"]
            ).transcription,
            "Changed",
        )

    def test_delete_selected(self):

        first = self.create_box()
        second = self.create_box()

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)

        r = self.client.delete(
            f"/api/v1/annotations/{first.data['id']}/"
        )

        self.assertEqual(r.status_code, 204)

        self.assertFalse(
            Annotation.objects.filter(
                pk=first.data["id"]
            ).exists()
        )

        self.assertTrue(
            Annotation.objects.filter(
                pk=second.data["id"]
            ).exists()
        )

    def test_non_owner_cannot_edit(self):

        created = self.create_box()

        self.client.force_login(self.stranger)

        self.assertEqual(
            self.patch_box(
                created,
                transcription="No",
            ).status_code,
            404,
        )

    def test_create_annotation_kind(self):

        for kind in ("ocr", "face"):

            with self.subTest(kind=kind):

                r = self.create_box(kind=kind)

                self.assertEqual(r.status_code, 201)
                self.assertEqual(r.data["kind"], kind)

                self.assertNotIn("label", r.data)
                self.assertNotIn("label_id", r.data)
                self.assertNotIn("name", r.data)
                self.assertNotIn("version", r.data)
                self.assertNotIn("updated_by", r.data)

    def test_ocr_kind_accepts_text(self):

        r = self.create_box(
            kind="ocr",
            transcription="Hello",
        )

        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["kind"], "ocr")
        self.assertEqual(r.data["transcription"], "Hello")

    def test_face_kind_rejects_text(self):

        r = self.create_box(
            kind="face",
            transcription="Hello",
        )

        self.assertEqual(r.status_code, 400)

    def test_invalid_kind_rejected(self):

        r = self.create_box(kind="object")

        self.assertEqual(r.status_code, 400)

    def test_saved_annotation_can_be_retrieved(self):

        created = self.create_box(
            kind="ocr",
            transcription="Saved text",
        )

        self.assertEqual(created.status_code, 201)

        r = self.client.get(
            f"/api/v1/annotations/{created.data['id']}/"
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["kind"], "ocr")

        self.assertEqual(
            r.data["transcription"],
            "Saved text",
        )

        self.assertEqual(
            r.data["id"],
            created.data["id"],
        )
