#!/usr/bin/env python3
"""Authenticated AI gateway for the model machine.

Azure backend calls this service. This process stays on the GPU/model machine
and forwards requests to local Nuclio function ports.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


HOST = os.environ.get("AI_GATEWAY_HOST", "0.0.0.0")
PORT = int(os.environ.get("AI_GATEWAY_PORT", "8090"))
NUCLIO_DASHBOARD = os.environ.get("NUCLIO_HOST", "http://127.0.0.1:8070").rstrip("/")
TIMEOUT = int(os.environ.get("NUCLIO_FUNCTION_TIMEOUT", "600"))
MAX_BODY = int(os.environ.get("AI_GATEWAY_MAX_BODY", str(64 * 1024 * 1024)))
TOKEN_CANDIDATES = [
    Path(os.environ["AI_GATEWAY_TOKEN_FILE"]) if os.environ.get("AI_GATEWAY_TOKEN_FILE") else None,
    Path(__file__).resolve().parent / "ai-gateway.token",
    Path(__file__).resolve().parent.parent / "ai-gateway.token",
]


def load_token() -> str:
    token = os.environ.get("AI_GATEWAY_TOKEN", "").strip()
    if token:
        return token
    for candidate in TOKEN_CANDIDATES:
        if candidate and candidate.exists():
            return candidate.read_text(encoding="utf-8").strip()
    raise SystemExit(
        "Missing AI gateway token. Set AI_GATEWAY_TOKEN or create deploy/models/ai-gateway.token"
    )


TOKEN = load_token()


def nuclio_json(path: str, timeout: int = 5) -> Any:
    req = urllib.request.Request(f"{NUCLIO_DASHBOARD}{path}", method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def function_port(func_id: str) -> int | None:
    data = nuclio_json("/api/functions")
    meta = data.get(func_id) if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        return None
    port = (meta.get("status") or {}).get("httpPort")
    return int(port) if port else None


class Handler(BaseHTTPRequestHandler):
    server_version = "LabelSpaceAIGateway/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"))

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {TOKEN}"

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] == "/health":
            self._json(200, {"ok": True, "service": "ai-gateway"})
            return
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        if self.path.split("?", 1)[0] != "/api/functions":
            self._json(404, {"error": "not_found"})
            return
        try:
            data = nuclio_json("/api/functions")
        except Exception as exc:
            self._json(502, {"error": f"nuclio_dashboard_unreachable: {exc}"})
            return
        self._send(200, json.dumps(data).encode("utf-8"))

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        if self.path.split("?", 1)[0] != "/api/function_invocations":
            self._json(404, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "invalid_body_size"})
            return
        body = self.rfile.read(length)
        func_id = (self.headers.get("x-nuclio-function-name") or "").strip()
        if not func_id:
            self._json(400, {"error": "missing_function_name"})
            return
        try:
            port = function_port(func_id)
        except Exception as exc:
            self._json(502, {"error": f"nuclio_dashboard_unreachable: {exc}"})
            return
        if not port:
            self._json(404, {"error": f"function_not_ready:{func_id}"})
            return

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}",
            data=body,
            headers={"Content-Type": self.headers.get("Content-Type", "application/json")},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                payload = resp.read()
                self._send(resp.status, payload, resp.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            payload = exc.read() or json.dumps({"error": str(exc)}).encode("utf-8")
            self._send(exc.code, payload, exc.headers.get("Content-Type", "application/json") if exc.headers else "application/json")
        except TimeoutError:
            self._json(504, {"error": f"function_timeout:{func_id}"})
        except Exception as exc:
            self._json(502, {"error": f"function_unreachable:{func_id}: {exc}"})


def main() -> None:
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"AI gateway listening on http://{HOST}:{PORT}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
