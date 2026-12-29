"""HTTP client for communicating with Nuclio gateway and local fallback functions."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings


class NuclioError(Exception):
    """Base error for Nuclio communication."""


class NuclioConnectionError(NuclioError):
    """Raised when Nuclio gateway or function is unreachable."""


class NuclioTimeoutError(NuclioError):
    """Raised when Nuclio inference times out."""


class NuclioClient:
    """Thin HTTP client for Nuclio Dashboard/Gateway with local fallback."""

    def __init__(
        self,
        host: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self.host = (host or getattr(settings, "NUCLIO_HOST", "http://127.0.0.1:8070")).rstrip("/")
        self.timeout = int(timeout or getattr(settings, "NUCLIO_FUNCTION_TIMEOUT", 60))
        self.auth_token = str(getattr(settings, "NUCLIO_AUTH_TOKEN", "") or "")

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"User-Agent": "LabelSpace-Backend/1.0"}
        headers.update(extra or {})
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    def _use_direct_function_ports(self) -> bool:
        """Local dashboard invoke is broken, so this machine still calls function ports."""
        return self.host in {"http://127.0.0.1:8070", "http://localhost:8070"}

    def _local_functions(self) -> list[dict[str, Any]]:
        local_map = getattr(settings, "NUCLIO_LOCAL_FUNCTIONS", {}) or {}
        return [dict(v) for v in local_map.values()]

    def list_functions(self) -> list[dict[str, Any]]:
        """List deployed Nuclio functions; fallback to NUCLIO_LOCAL_FUNCTIONS if offline."""
        url = f"{self.host}/api/functions"
        req = urllib.request.Request(url, headers=self._headers(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict):
                    items = []
                    for fn_id, meta in data.items():
                        spec = meta.get("spec", {}) if isinstance(meta, dict) else {}
                        ann = (meta.get("metadata", {}) or {}).get("annotations", {}) if isinstance(meta, dict) else {}
                        status = meta.get("status", {}) or {}
                        http_port = status.get("httpPort")
                        item: dict[str, Any] = {
                            "id": fn_id,
                            "name": ann.get("name", fn_id),
                            "kind": ann.get("type", "ocr"),
                            "framework": ann.get("framework", ""),
                            "description": spec.get("description", ""),
                            "labels": [],
                            "status": status.get("state", "ready"),
                        }
                        if http_port and self._use_direct_function_ports():
                            item["url"] = f"http://127.0.0.1:{http_port}"
                        items.append(item)
                    if items:
                        return items
        except Exception:
            pass
        return self._local_functions()

    def get_function(self, func_id: str) -> dict[str, Any] | None:
        for fn in self.list_functions():
            if fn.get("id") == func_id:
                return fn
        return None

    def invoke_function(
        self,
        func_id: str,
        image_bytes: bytes,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a Nuclio function with base64-encoded image bytes."""
        fn = self.get_function(func_id)
        direct_url = (fn or {}).get("url") if self._use_direct_function_ports() else None
        target_url = direct_url or f"{self.host}/api/function_invocations"

        body_dict = {"image": base64.b64encode(image_bytes).decode("ascii")}
        if payload:
            body_dict.update(payload)

        data = json.dumps(body_dict).encode("utf-8")
        headers = self._headers({
            "Content-Type": "application/json",
            "x-nuclio-function-name": func_id,
        })
        req = urllib.request.Request(target_url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except TimeoutError as exc:
            raise NuclioTimeoutError(f"Nuclio function '{func_id}' timed out after {self.timeout}s") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise NuclioTimeoutError(f"Nuclio function '{func_id}' timed out") from exc
            raise NuclioConnectionError(f"Cannot reach Nuclio function '{func_id}': {exc.reason}") from exc
        except Exception as exc:
            raise NuclioConnectionError(f"Nuclio invocation failed for '{func_id}': {exc}") from exc
