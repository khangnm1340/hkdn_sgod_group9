import io
import json
import urllib.error
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from lambda_ai.client import NuclioClient, NuclioConnectionError, NuclioTimeoutError

URLOPEN = "urllib.request.urlopen"


def _response(payload):
    return io.BytesIO(json.dumps(payload).encode())


def _http_error(code):
    return urllib.error.HTTPError("https://models.example", code, "error", {}, None)


@override_settings(NUCLIO_HOST="https://models.example", NUCLIO_AUTH_TOKEN=" secret\n")
class GatewayTests(SimpleTestCase):
    def test_remote_invoke_is_one_authenticated_call(self):
        with patch(URLOPEN, return_value=_response({"annotations": []})) as urlopen:
            NuclioClient().invoke_function("yolov8n-face", b"image")
        urlopen.assert_called_once()
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://models.example/api/function_invocations")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(request.get_header("X-nuclio-function-name"), "yolov8n-face")

    def test_http_errors_name_the_cause(self):
        with patch(URLOPEN, side_effect=_http_error(401)):
            with self.assertRaisesMessage(NuclioConnectionError, "rejected NUCLIO_AUTH_TOKEN"):
                NuclioClient().invoke_function("yolov8n-face", b"image")
        with patch(URLOPEN, side_effect=_http_error(524)), self.assertRaises(NuclioTimeoutError):
            NuclioClient().invoke_function("yolov8n-face", b"image")

    def test_check_command_reports_success_and_hides_token(self):
        ready = {"status": {"state": "ready"}}
        out = io.StringIO()
        with patch(URLOPEN, return_value=_response({"paddleocr-vietocr": ready, "yolov8n-face": ready})):
            call_command("check_ai_gateway", stdout=out)
        self.assertIn("yolov8n-face: ready", out.getvalue())
        self.assertNotIn("secret", out.getvalue())

    def test_check_command_fails_on_bad_token_or_missing_model(self):
        with patch(URLOPEN, side_effect=_http_error(401)), self.assertRaisesMessage(CommandError, "HTTP 401"):
            call_command("check_ai_gateway", stdout=io.StringIO())
        with patch(URLOPEN, return_value=_response({})), self.assertRaisesMessage(CommandError, "yolov8n-face"):
            call_command("check_ai_gateway", stdout=io.StringIO())
