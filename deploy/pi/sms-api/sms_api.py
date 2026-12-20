#!/usr/bin/env python3
"""Optional authenticated SMS notification API for gsm-sip-bridge.

The bridge's own web UI API requires a password login session. This small
service holds that session and exposes one narrow endpoint for notifications:

    POST /sms  (also aliased as /send)
    Authorization: Bearer <SMS_API_KEY>   (or X-API-Key: <SMS_API_KEY>)
    Content-Type: application/json
    {"to": "<10-digit-mobile>", "text": "message"}

`to` may be omitted when SMS_API_DEFAULT_TO is configured. If
SMS_API_COUNTRY_CODE is set, a bare 10-digit recipient is normalized to
`+<country code><number>` (e.g. +91XXXXXXXXXX).

No external Python dependencies; talks to the bridge's existing
`POST /api/lines/<line>/sms` endpoint on its web UI port.
"""

from __future__ import annotations

import hmac
import http.client
import json
import logging
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = logging.getLogger("sms-api")
MAX_BODY_BYTES = 64 * 1024

API_KEY = os.environ.get("SMS_API_KEY", "")
BRIDGE_URL = os.environ.get("BRIDGE_WEBUI_URL", "http://127.0.0.1:8080").rstrip("/")
WEBUI_PASSWORD = os.environ.get("BRIDGE_WEBUI_PASSWORD") or os.environ.get(
    "WEBUI_PASSWORD", ""
)
LINE_ID = os.environ.get("BRIDGE_LINE_ID", "pcsc0")
DEFAULT_TO = os.environ.get("SMS_API_DEFAULT_TO", "").strip()
COUNTRY_CODE = os.environ.get("SMS_API_COUNTRY_CODE", "").strip()
HOST = os.environ.get("SMS_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("SMS_API_PORT", "8090"))
BRIDGE_TIMEOUT = float(os.environ.get("SMS_API_BRIDGE_TIMEOUT", "20"))


def normalize_recipient(value: str) -> str:
    value = value.strip()
    if (
        COUNTRY_CODE
        and value.isdigit()
        and len(value) == 10
    ):
        return f"+{COUNTRY_CODE}{value}"
    return value


class BridgeClient:
    """Holds a web UI session cookie and forwards SMS submissions."""

    def __init__(self, base_url: str, password: str, line_id: str) -> None:
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError(
                f"BRIDGE_WEBUI_URL must be an http(s) URL, got {base_url!r}"
            )
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.base_path = parsed.path.rstrip("/")
        self.password = password
        self.line_id = line_id
        self._cookie: str | None = None
        self._lock = threading.Lock()

    def _connection(self) -> http.client.HTTPConnection:
        cls = (
            http.client.HTTPSConnection
            if self.scheme == "https"
            else http.client.HTTPConnection
        )
        return cls(self.host, self.port, timeout=BRIDGE_TIMEOUT)

    def _login_locked(self, conn: http.client.HTTPConnection) -> None:
        body = json.dumps({"password": self.password}).encode("utf-8")
        conn.request(
            "POST",
            f"{self.base_path}/api/login",
            body=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        resp = conn.getresponse()
        resp.read()
        if resp.status != 204:
            raise RuntimeError(f"bridge login failed: HTTP {resp.status}")
        cookie = resp.getheader("Set-Cookie") or ""
        pair = cookie.split(";", 1)[0].strip()
        if not pair.startswith("gsb_session="):
            raise RuntimeError("bridge login returned no gsb_session cookie")
        self._cookie = pair

    def send_sms(self, recipient: str, text: str) -> tuple[int, bytes, str]:
        path = (
            f"{self.base_path}/api/lines/"
            f"{urllib.parse.quote(self.line_id, safe='')}/sms"
        )
        body = json.dumps({"to": recipient, "text": text}).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        with self._lock:
            for attempt in range(2):
                conn = self._connection()
                try:
                    if self._cookie is None:
                        self._login_locked(conn)
                    req_headers = dict(headers)
                    req_headers["Cookie"] = self._cookie or ""
                    conn.request("POST", path, body=body, headers=req_headers)
                    resp = conn.getresponse()
                    payload = resp.read()
                    if resp.status == 401 and attempt == 0:
                        self._cookie = None
                        continue
                    return (
                        resp.status,
                        payload,
                        resp.getheader("Content-Type") or "application/json",
                    )
                except (OSError, RuntimeError) as e:
                    return (
                        502,
                        json.dumps(
                            {"error": "bridge_unavailable", "detail": str(e)}
                        ).encode("utf-8"),
                        "application/json",
                    )
                finally:
                    conn.close()
        return (
            502,
            json.dumps({"error": "bridge_unavailable"}).encode("utf-8"),
            "application/json",
        )


CLIENT: BridgeClient


class Handler(BaseHTTPRequestHandler):
    server_version = "jodu-sms-api/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def _json_response(self, status: int, value: object) -> None:
        body = json.dumps(value).encode("utf-8")
        self._raw_response(status, body, "application/json")

    def _raw_response(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        provided = self.headers.get("X-API-Key", "").strip()
        if not provided:
            auth = self.headers.get("Authorization", "")
            if auth.lower().startswith("bearer "):
                provided = auth[7:].strip()
        if not provided or not hmac.compare_digest(provided, API_KEY):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Bearer realm="sms-api"')
            self.send_header("Content-Type", "application/json")
            body = json.dumps({"error": "unauthorized"}).encode("utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            self._json_response(200, {"status": "ok", "service": "sms-api"})
        else:
            self._json_response(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path not in ("/sms", "/send"):
            self._json_response(404, {"error": "not_found"})
            return
        if not self._authorized():
            return

        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._json_response(400, {"error": "invalid_content_length"})
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._json_response(413, {"error": "body_too_large"})
            return
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json_response(400, {"error": "invalid_json"})
            return
        if not isinstance(body, dict):
            self._json_response(400, {"error": "json_object_required"})
            return

        recipient = body.get("to")
        text = body.get("text", body.get("message"))
        if recipient is None:
            recipient = DEFAULT_TO
        if not isinstance(recipient, str) or not recipient.strip():
            self._json_response(
                400, {"error": "to_required", "detail": "provide 'to' or configure SMS_API_DEFAULT_TO"}
            )
            return
        if not isinstance(text, str) or not text:
            self._json_response(400, {"error": "text_required"})
            return
        if len(text) > 40_000:
            self._json_response(400, {"error": "text_too_long"})
            return

        status, payload, content_type = CLIENT.send_sms(
            normalize_recipient(recipient), text
        )
        try:
            result = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            result = {"bridge_status": status, "detail": payload.decode("utf-8", "replace")}
        if 200 <= status < 300:
            LOG.info("SMS accepted by bridge: %s", result)
        else:
            LOG.warning("bridge SMS submission failed: HTTP %s %s", status, result)
        self._json_response(status, result)


def main() -> int:
    global CLIENT
    if not API_KEY:
        print("SMS_API_KEY is required", file=sys.stderr)
        return 2
    if not WEBUI_PASSWORD:
        print(
            "WEBUI_PASSWORD (or BRIDGE_WEBUI_PASSWORD) is required",
            file=sys.stderr,
        )
        return 2
    try:
        CLIENT = BridgeClient(BRIDGE_URL, WEBUI_PASSWORD, LINE_ID)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    logging.basicConfig(
        level=os.environ.get("SMS_API_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    LOG.info(
        "SMS API listening on %s:%s (bridge=%s, line=%s)",
        HOST,
        PORT,
        BRIDGE_URL,
        LINE_ID,
    )
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
