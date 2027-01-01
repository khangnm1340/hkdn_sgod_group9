"""Check the connection from this backend to the model machine. Never prints the token."""

import io
import json
import time
import urllib.error
import urllib.request

from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from datasets.nuclio_provider import FACE_FUNCTION, OCR_FUNCTION
from lambda_ai.client import NuclioClient, NuclioError


class Command(BaseCommand):
    help = "Check the model gateway: connection, token, deployed models (and one test image with --invoke)."

    def add_arguments(self, parser):
        parser.add_argument("--invoke", action="store_true", help="Also send a blank test image to each model.")

    def handle(self, *args, **options):
        client = NuclioClient()
        self.stdout.write(f"Host: {client.host} | token: {'set' if client.auth_token else 'MISSING'}"
                          f" | timeout: {client.timeout}s")
        functions = self._functions(client)
        self.stdout.write(self.style.SUCCESS("OK  connection and token"))

        failed = []
        for func_id in (OCR_FUNCTION, FACE_FUNCTION):
            state = ((functions.get(func_id) or {}).get("status") or {}).get("state", "not deployed")
            if state != "ready":
                failed.append(func_id)
                self.stdout.write(self.style.ERROR(f"ERR {func_id}: {state}"))
                continue
            self.stdout.write(self.style.SUCCESS(f"OK  {func_id}: ready"))
            if options["invoke"] and not self._invoke(client, func_id):
                failed.append(func_id)
        if failed:
            raise CommandError(f"Models with a problem: {', '.join(failed)}")

    def _functions(self, client):
        # list_functions() hides errors behind the built-in list, so ask the gateway directly.
        try:
            request = urllib.request.Request(f"{client.host}/api/functions", headers=client._headers())
            with urllib.request.urlopen(request, timeout=15) as response:
                functions = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            hint = {
                401: "NUCLIO_AUTH_TOKEN is wrong: compare it with the token on the model machine.",
                502: "The gateway runs, but Nuclio on the model machine does not answer.",
                530: "The Cloudflare Tunnel on the model machine is offline.",
            }.get(exc.code, str(exc.reason))
            raise CommandError(f"HTTP {exc.code}: {hint}") from exc
        except (OSError, ValueError) as exc:
            raise CommandError(f"Cannot use {client.host}: {exc}") from exc
        if not isinstance(functions, dict):
            raise CommandError("Unexpected answer from the gateway.")
        return functions

    def _invoke(self, client, func_id):
        buffer = io.BytesIO()
        Image.new("RGB", (320, 240), "white").save(buffer, format="JPEG")
        started = time.monotonic()
        try:
            result = client.invoke_function(func_id, buffer.getvalue())
        except NuclioError as exc:
            self.stdout.write(self.style.ERROR(f"ERR {exc}"))
            return False
        if not isinstance(result, dict) or "annotations" not in result:
            self.stdout.write(self.style.ERROR(f"ERR {func_id}: the answer has no 'annotations'"))
            return False
        self.stdout.write(self.style.SUCCESS(f"OK  {func_id}: test image in {time.monotonic() - started:.1f}s"))
        return True
