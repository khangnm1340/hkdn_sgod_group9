from unittest.mock import patch

from django.test import SimpleTestCase

from datasets.nuclio_provider import functions_for_task, predict


class NuclioProviderTests(SimpleTestCase):
    def test_functions_follow_task_attribute_kinds(self):
        self.assertEqual(functions_for_task({"attributes": {"face": {}}}), ["yolov8n-face"])
        self.assertEqual(functions_for_task({"attributes": {"ocr": {}}}), ["paddleocr-vietocr"])
        self.assertEqual(
            functions_for_task({"attributes": {"ocr": {}, "face": {}}}),
            ["paddleocr-vietocr", "yolov8n-face"],
        )
        self.assertEqual(functions_for_task({"attributes": {}}), ["paddleocr-vietocr", "yolov8n-face"])

    @patch("datasets.nuclio_provider.repo.get_task", return_value={"attributes": {"ocr": {}}})
    @patch(
        "datasets.nuclio_provider.repo.get_image",
        return_value={"width": 100, "height": 40, "original_filename": "sign.jpg"},
    )
    @patch("datasets.nuclio_provider.NuclioClient")
    def test_predict_maps_ocr_annotations(self, client_cls, _get_image, _get_task):
        client_cls.return_value.invoke_function.return_value = {
            "annotations": [
                {
                    "kind": "ocr",
                    "shape": "rectangle",
                    "points": [[10, 5], [50, 25]],
                    "transcription": "STOP",
                    "confidence": 0.96,
                }
            ]
        }

        predictions = predict(b"image", image_id="img", job_id="job", task_id="task")

        client_cls.return_value.invoke_function.assert_called_once_with("paddleocr-vietocr", b"image")
        self.assertEqual(len(predictions), 1)
        self.assertEqual(predictions[0]["kind"], "ocr")
        self.assertEqual(predictions[0]["transcription"], "STOP")
        self.assertEqual(predictions[0]["confidence"], 0.96)
        self.assertEqual(predictions[0]["bbox"], [10.0, 5.0, 40.0, 20.0])
