import importlib.util
import unittest

from .geometry import rectangle_iou, annotation_iou
from .matching import evaluate_image
from .metrics import calculate_metrics
from .services import evaluate_job


def box(id, bounds=(0, 0, 100, 100), kind="face", text=None):
    return {"id": id, "kind": kind, "shape_type": "rectangle",
            "bbox": list(bounds), "transcription": text}


class GeometryTests(unittest.TestCase):
    def test_identical(self):
        self.assertEqual(rectangle_iou([0, 0, 100, 100], [0, 0, 100, 100]), 1)

    def test_disjoint_and_touching(self):
        for x in (100, 200):
            self.assertEqual(rectangle_iou([0, 0, 100, 100], [x, 0, 100, 100]), 0)

    def test_partial_overlap(self):
        self.assertAlmostEqual(rectangle_iou([100, 100, 100, 100],
                                             [110, 110, 100, 100]), 8100 / 11900)

    def test_containment(self):
        self.assertAlmostEqual(rectangle_iou([0, 0, 20, 20], [0, 0, 10, 10]), .25)

    def test_invalid_bbox(self):
        with self.assertRaises(ValueError):
            rectangle_iou([0, 0, 0, 10], [0, 0, 10, 10])

    @unittest.skipUnless(importlib.util.find_spec("shapely"), "Install Shapely for polygon tests")
    def test_polygon_and_rectangle(self):
        triangle = {"shape_type": "polygon", "points": [[0, 0], [10, 0], [0, 10]]}
        other = box("a", [0, 0, 10, 10])
        self.assertAlmostEqual(annotation_iou(triangle, other), .5)
        self.assertAlmostEqual(annotation_iou(triangle, triangle), 1)


class MatchingTests(unittest.TestCase):
    def test_one_to_one_duplicate(self):
        result = evaluate_image("i", [box("g")], [box("a"), box("b")])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 1, 0))
        self.assertEqual(result["conflicts"][0]["type"], "extra_annotation")

    def test_missing(self):
        result = evaluate_image("i", [box("g")], [])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (0, 0, 1))
        self.assertEqual(result["conflicts"][0]["type"], "missing_annotation")

    def test_wrong_kind(self):
        result = evaluate_image("i", [box("g")], [box("a", kind="ocr", text="A")])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (0, 1, 1))
        self.assertEqual(result["conflicts"][0]["type"], "mismatching_kind")

    def test_low_overlap(self):
        result = evaluate_image("i", [box("g")], [box("a", [60, 0, 100, 100])])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (0, 1, 1))
        self.assertEqual(result["conflicts"][0]["type"], "low_overlap")

    def test_ocr(self):
        result = evaluate_image("i", [box("g", kind="ocr", text="HELLO")],
                                [box("a", kind="ocr", text="HELO")])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 0, 0))
        self.assertEqual((result["ocr_correct"], result["ocr_total"]), (0, 1))
        self.assertEqual(result["conflicts"][0]["type"], "mismatching_transcription")

    def test_prefers_match_count_to_one_high_overlap(self):
        result = evaluate_image("i", [box("g1"), box("g2", [35, 0, 100, 100])],
                                [box("a1", [10, 0, 100, 100]), box("a2", [-20, 0, 100, 100])])
        self.assertEqual(result["tp"], 2)


class ReportingTests(unittest.TestCase):
    def test_metrics(self):
        results = calculate_metrics(45, 3, 5)
        self.assertAlmostEqual(results["precision"], 45 / 48)
        self.assertAlmostEqual(results["recall"], .9)
        self.assertAlmostEqual(results["accuracy"], 45 / 53)
        self.assertAlmostEqual(results["f1_score"], 90 / 98)

    def test_job(self):
        samples = [
            {"image_id": "i", "ground_truth_annotations": [box("g")], "annotations": [box("a")]},
            {"image_id": "j", "ground_truth_annotations": [box("g2")], "annotations": []},
            {"image_id": "k", "ground_truth_annotations": [], "annotations": []},
        ]
        result = evaluate_job("job", 25, samples)
        self.assertEqual(result["evaluated_images"], 3)
        self.assertAlmostEqual(result["coverage"], .12)
        self.assertAlmostEqual(result["metrics"]["recall"], .5)
        self.assertEqual(result["metrics"]["false_negative"], 1)

    def test_no_samples(self):
        result = evaluate_job("job", 25, [])
        self.assertEqual(result["status"], "not_evaluated")
        self.assertIsNone(result["metrics"]["accuracy"])
        self.assertEqual(result["coverage"], 0)

    def test_negative_image(self):
        sample = {"image_id": "i", "ground_truth_annotations": [], "annotations": []}
        result = evaluate_job("job", 25, [sample])
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["evaluated_images"], 1)
        self.assertIsNone(result["metrics"]["accuracy"])
