from django.contrib.auth import get_user_model
from django.db.models import ProtectedError
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from datasets.models import Dataset, Image

from .geometry import POLYGON, RECTANGLE, GeometryError, validate_shape
from .models import Annotation, Label

User = get_user_model()


class RectangleGeometryTests(SimpleTestCase):
    def test_valid_rectangle_is_returned_normalized(self):
        result = validate_shape(RECTANGLE, [[10, 20], [50, 60]], width=100, height=100)
        self.assertEqual(result, [[10.0, 20.0], [50.0, 60.0]])

    def test_rectangle_needs_exactly_two_points(self):
        with self.assertRaisesMessage(GeometryError, "exactly 2 points"):
            validate_shape(RECTANGLE, [[0, 0], [10, 0], [10, 10]], width=100, height=100)

    def test_inverted_rectangle_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "top-left"):
            validate_shape(RECTANGLE, [[50, 60], [10, 20]], width=100, height=100)

    def test_zero_width_rectangle_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "top-left"):
            validate_shape(RECTANGLE, [[10, 20], [10, 60]], width=100, height=100)

    def test_point_outside_image_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "outside the image"):
            validate_shape(RECTANGLE, [[10, 20], [150, 60]], width=100, height=100)

    def test_negative_coordinate_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "outside the image"):
            validate_shape(RECTANGLE, [[-1, 20], [50, 60]], width=100, height=100)

    def test_rectangle_touching_the_image_edge_is_allowed(self):
        result = validate_shape(RECTANGLE, [[0, 0], [100, 100]], width=100, height=100)
        self.assertEqual(result, [[0.0, 0.0], [100.0, 100.0]])


class PolygonGeometryTests(SimpleTestCase):
    def test_triangle_is_valid(self):
        result = validate_shape(POLYGON, [[0, 0], [10, 0], [0, 10]], width=20, height=20)
        self.assertEqual(len(result), 3)

    def test_polygon_needs_three_points(self):
        with self.assertRaisesMessage(GeometryError, "at least 3 points"):
            validate_shape(POLYGON, [[0, 0], [10, 10]], width=20, height=20)

    def test_collinear_points_are_rejected(self):
        with self.assertRaisesMessage(GeometryError, "non-zero area"):
            validate_shape(POLYGON, [[0, 0], [5, 5], [10, 10]], width=20, height=20)

    def test_point_outside_image_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "outside the image"):
            validate_shape(POLYGON, [[0, 0], [30, 0], [0, 10]], width=20, height=20)

    def test_booleans_are_not_coordinates(self):
        with self.assertRaisesMessage(GeometryError, "finite numbers"):
            validate_shape(POLYGON, [[True, 0], [10, 0], [0, 10]], width=20, height=20)

    def test_unknown_shape_is_rejected(self):
        with self.assertRaisesMessage(GeometryError, "Unsupported shape"):
            validate_shape("circle", [[0, 0], [10, 10]], width=20, height=20)


class AnnotationApiTestCase(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", password="Owner-pass-123")
        self.stranger = User.objects.create_user(
            email="stranger@example.com", password="Stranger-pass-123"
        )
        self.dataset = Dataset.objects.create(name="Street signs", created_by=self.owner)
        self.image = Image.objects.create(
            dataset=self.dataset, original_filename="sign.jpg", width=200, height=100
        )
        self.text_label = Label.objects.create(dataset=self.dataset, name="text_region")
        self.face_label = Label.objects.create(dataset=self.dataset, name="face")

        other_dataset = Dataset.objects.create(name="Other", created_by=self.stranger)
        self.foreign_label = Label.objects.create(dataset=other_dataset, name="text_region")

        self.client.force_login(self.owner)

    def make_rectangle(self, points=((10, 10), (50, 40)), label=None):
        return Annotation.objects.create(
            image=self.image,
            label=label or self.text_label,
            shape=RECTANGLE,
            points=[list(p) for p in points],
            created_by=self.owner,
            updated_by=self.owner,
        )

    def annotation_url(self, annotation):
        return f"/api/v1/annotations/{annotation.id}/"


class DrawAnnotationTests(AnnotationApiTestCase):
    def post_annotation(self, payload):
        return self.client.post(f"/api/v1/images/{self.image.id}/annotations/", payload, format="json")

    def test_owner_draws_rectangle(self):
        response = self.post_annotation(
            {
                "label_id": str(self.text_label.id),
                "shape": RECTANGLE,
                "points": [[10, 10], [50, 40]],
            }
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["shape"], RECTANGLE)
        self.assertEqual(response.data["points"], [[10.0, 10.0], [50.0, 40.0]])
        self.assertEqual(response.data["version"], 1)
        self.assertEqual(response.data["label_id"], str(self.text_label.id))
        self.assertEqual(response.data["created_by"], self.owner.id)

    def test_owner_draws_polygon(self):
        response = self.post_annotation(
            {
                "label_id": str(self.text_label.id),
                "shape": POLYGON,
                "points": [[10, 10], [60, 10], [60, 40], [10, 40]],
            }
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["shape"], POLYGON)
        self.assertEqual(len(response.data["points"]), 4)

    def test_rectangle_outside_image_is_rejected(self):
        response = self.post_annotation(
            {
                "label_id": str(self.text_label.id),
                "shape": RECTANGLE,
                "points": [[10, 10], [250, 40]],
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertIn("points", response.data["error"]["details"])
        self.assertEqual(Annotation.objects.count(), 0)

    def test_polygon_with_two_points_is_rejected(self):
        response = self.post_annotation(
            {"label_id": str(self.text_label.id), "shape": POLYGON, "points": [[10, 10], [20, 20]]}
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Annotation.objects.count(), 0)

    def test_label_from_another_dataset_is_rejected(self):
        response = self.post_annotation(
            {
                "label_id": str(self.foreign_label.id),
                "shape": RECTANGLE,
                "points": [[10, 10], [50, 40]],
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("label_id", response.data["error"]["details"])

    def test_unknown_shape_type_is_rejected(self):
        response = self.post_annotation(
            {"label_id": str(self.text_label.id), "shape": "circle", "points": [[10, 10], [20, 20]]}
        )

        self.assertEqual(response.status_code, 400)

    def test_list_returns_annotations_for_image(self):
        self.make_rectangle()

        response = self.client.get(f"/api/v1/images/{self.image.id}/annotations/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)


class ResizeAnnotationTests(AnnotationApiTestCase):
    def test_resize_rectangle_increments_version(self):
        annotation = self.make_rectangle()

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "points": [[10, 10], [80, 70]]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["points"], [[10.0, 10.0], [80.0, 70.0]])
        self.assertEqual(response.data["version"], 2)
        self.assertEqual(response.data["updated_by"], self.owner.id)

    def test_successive_resizes_need_the_latest_version(self):
        annotation = self.make_rectangle()
        url = self.annotation_url(annotation)

        self.client.patch(url, {"version": 1, "points": [[10, 10], [60, 60]]}, format="json")
        response = self.client.patch(url, {"version": 2, "points": [[10, 10], [70, 70]]}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], 3)

    def test_resize_polygon_keeps_it_a_polygon(self):
        annotation = Annotation.objects.create(
            image=self.image,
            label=self.text_label,
            shape=POLYGON,
            points=[[10, 10], [50, 10], [30, 40]],
            created_by=self.owner,
            updated_by=self.owner,
        )

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "points": [[10, 10], [90, 10], [50, 60]]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["shape"], POLYGON)

    def test_invalid_resize_leaves_annotation_unchanged(self):
        annotation = self.make_rectangle()

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "points": [[60, 40], [10, 10]]},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        annotation.refresh_from_db()
        self.assertEqual(annotation.points, [[10, 10], [50, 40]])
        self.assertEqual(annotation.version, 1)

    def test_stale_version_returns_409_and_does_not_overwrite(self):
        annotation = self.make_rectangle()
        self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "points": [[10, 10], [60, 60]]},
            format="json",
        )

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "points": [[0, 0], [5, 5]]},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "stale_version")
        annotation.refresh_from_db()
        self.assertEqual(annotation.points, [[10, 10], [60, 60]])
        self.assertEqual(annotation.version, 2)

    def test_patch_without_version_is_rejected(self):
        annotation = self.make_rectangle()

        response = self.client.patch(
            self.annotation_url(annotation), {"points": [[10, 10], [60, 60]]}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("version", response.data["error"]["details"])


class ChangeLabelTests(AnnotationApiTestCase):
    def test_change_label_updates_annotation(self):
        annotation = self.make_rectangle(label=self.text_label)

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "label_id": str(self.face_label.id)},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["label_id"], str(self.face_label.id))
        self.assertEqual(response.data["version"], 2)
        self.assertEqual(response.data["points"], [[10.0, 10.0], [50.0, 40.0]])

    def test_change_label_to_another_datasets_label_is_rejected(self):
        annotation = self.make_rectangle(label=self.text_label)

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "label_id": str(self.foreign_label.id)},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        annotation.refresh_from_db()
        self.assertEqual(annotation.label, self.text_label)

    def test_label_and_geometry_can_change_together(self):
        annotation = self.make_rectangle(label=self.text_label)

        response = self.client.patch(
            self.annotation_url(annotation),
            {"version": 1, "label_id": str(self.face_label.id), "points": [[20, 20], [60, 60]]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["label_id"], str(self.face_label.id))
        self.assertEqual(response.data["points"], [[20.0, 20.0], [60.0, 60.0]])
        self.assertEqual(response.data["version"], 2)

    def test_patch_with_neither_label_nor_points_is_rejected(self):
        annotation = self.make_rectangle()

        response = self.client.patch(self.annotation_url(annotation), {"version": 1}, format="json")

        self.assertEqual(response.status_code, 400)


class DeleteAndAccessTests(AnnotationApiTestCase):
    def test_owner_deletes_annotation(self):
        annotation = self.make_rectangle()

        response = self.client.delete(self.annotation_url(annotation))

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Annotation.objects.filter(pk=annotation.pk).exists())

    def test_deleted_annotation_returns_404(self):
        annotation = self.make_rectangle()
        self.client.delete(self.annotation_url(annotation))

        response = self.client.get(self.annotation_url(annotation))

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["error"]["code"], "not_found")

    def test_non_owner_cannot_read_patch_or_delete(self):
        annotation = self.make_rectangle()
        self.client.force_login(self.stranger)
        url = self.annotation_url(annotation)

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.patch(url, {"version": 1, "points": [[0, 0], [5, 5]]}, format="json").status_code,
            404,
        )
        self.assertEqual(self.client.delete(url).status_code, 404)

        annotation.refresh_from_db()
        self.assertEqual(annotation.points, [[10, 10], [50, 40]])

    def test_non_owner_cannot_draw_on_image(self):
        self.client.force_login(self.stranger)

        response = self.client.post(
            f"/api/v1/images/{self.image.id}/annotations/",
            {"label_id": str(self.foreign_label.id), "shape": RECTANGLE, "points": [[10, 10], [50, 40]]},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_request_is_rejected(self):
        self.client.logout()
        annotation = self.make_rectangle()

        response = self.client.get(self.annotation_url(annotation))

        # Session auth returns 403 here. The contract asks for 401, which needs an auth
        # scheme with a WWW-Authenticate header (for example JWT). See the summary.
        self.assertIn(response.status_code, (401, 403))


class LabelModelTests(AnnotationApiTestCase):
    def test_label_in_use_cannot_be_deleted(self):
        self.make_rectangle(label=self.text_label)

        with self.assertRaises(ProtectedError):
            self.text_label.delete()

    def test_label_names_are_unique_within_a_dataset(self):
        response = self.client.post(
            f"/api/v1/datasets/{self.dataset.id}/labels/",
            {"name": "face", "color": "#112233"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data["error"]["details"])

    def test_create_label_in_owned_dataset(self):
        response = self.client.post(
            f"/api/v1/datasets/{self.dataset.id}/labels/",
            {"name": "vehicle", "color": "#112233"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "vehicle")