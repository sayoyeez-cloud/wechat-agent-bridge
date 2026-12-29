from __future__ import annotations

import base64
import json
import random
import urllib.error
import urllib.request
from typing import Any, Protocol

from .errors import TransportError

DEFAULT_BASE_URL = "https://ilinkai.weixin.qq.com"


class Transport(Protocol):
    """Anything that can carry one JSON request to the iLink API.

    Inject a fake in tests; the default implementation talks HTTPS.
    """

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        token: str | None = None,
        timeout: float = 40.0,
    ) -> dict[str, Any]:
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would keep the Authorization header across a redirect to
    # another host. The bot token must never leave the API origin,
    # so any redirect is treated as a transport failure.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpTransport:
    """Stdlib-only HTTPS transport for the iLink bot API."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL):
        self.base_url = base_url.rstrip("/")
        self._opener = urllib.request.build_opener(_NoRedirect())

    def request(self, method, path, body=None, *, token=None, timeout=40.0):
        url = f"{self.base_url}/{path.lstrip('/')}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        uin = str(random.randint(0, 0xFFFFFFFF))
        headers = {
            "Content-Type": "application/json",
            "AuthorizationType": "ilink_bot_token",
            "X-WECHAT-UIN": base64.b64encode(uin.encode()).decode(),
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportError(f"{method} {path} failed: {exc}") from exc
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise TransportError(f"{method} {path} returned non-JSON") from exc
        if not isinstance(payload, dict):
            raise TransportError(f"{method} {path} returned unexpected JSON")
        return payload
