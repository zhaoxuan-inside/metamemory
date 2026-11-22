#!/usr/bin/env python3
"""Same-origin static consumer UI and fixed authenticated API proxy."""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import re
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

CONSOLE_ROOT = Path(__file__).resolve().parent


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        del newurl  # Deliberately discard the destination; credentials must never follow redirects.


class ConsoleApp:
    def __init__(self, api_url: str = "http://127.0.0.1:8000") -> None:
        self.api_url = api_url.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect()
        )

    def request(self, path: str, headers, body=None, method="GET"):
        forwarded = {"Content-Type": "application/json"}
        for name in ("Authorization", "Cookie", "X-CSRF-Token", "Origin", "Host"):
            value = headers.get(name)
            if value:
                forwarded[name] = value
        request = urllib.request.Request(
            self.api_url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=forwarded,
            method=method,
        )
        try:
            response = self.opener.open(request, timeout=60)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            return (
                response.status,
                response.read(),
                response.headers.get("Content-Type", "application/json"),
                response.headers.get_all("Set-Cookie", []),
            )


def make_handler(app: ConsoleApp):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body: bytes, ctype="application/json", cookies=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def _local_auth(self, path):
            if not path.startswith("/api/auth/") and not self.headers.get("Cookie"):
                return True
            try:
                address = ipaddress.ip_address(self.client_address[0])
                address = getattr(address, "ipv4_mapped", None) or address
                if address.is_loopback:
                    return True
            except ValueError:
                pass
            self._send(403, b'{"error":"LOCAL_AUTH_ONLY"}')
            return False

        def do_GET(self):
            parsed = urlparse(self.path)
            static = {
                "/": ("static/index.html", "text/html; charset=utf-8"),
                "/index.html": ("static/index.html", "text/html; charset=utf-8"),
                "/social": ("static/social.html", "text/html; charset=utf-8"),
                "/social.html": ("static/social.html", "text/html; charset=utf-8"),
                "/social.js": ("static/social.js", "text/javascript; charset=utf-8"),
                "/ops": ("static/ops.html", "text/html; charset=utf-8"),
                "/ops.html": ("static/ops.html", "text/html; charset=utf-8"),
                "/ops.js": ("static/ops.js", "text/javascript; charset=utf-8"),
                "/documents": ("static/documents.html", "text/html; charset=utf-8"),
                "/documents.html": ("static/documents.html", "text/html; charset=utf-8"),
                "/org": ("static/org.html", "text/html; charset=utf-8"),
                "/org.html": ("static/org.html", "text/html; charset=utf-8"),
                "/network": ("static/network.html", "text/html; charset=utf-8"),
                "/network.html": ("static/network.html", "text/html; charset=utf-8"),
                "/app.css": ("static/app.css", "text/css; charset=utf-8"),
                "/app.js": ("static/app.js", "text/javascript; charset=utf-8"),
                "/favicon.ico": ("static/icons/favicon.ico", "image/x-icon"),
                "/favicon.svg": ("static/icons/favicon.svg", "image/svg+xml"),
                "/apple-touch-icon.png": ("static/icons/apple-touch-icon.png", "image/png"),
                "/site.webmanifest": ("static/icons/site.webmanifest", "application/manifest+json"),
                "/icons/favicon.ico": ("static/icons/favicon.ico", "image/x-icon"),
                "/icons/favicon.svg": ("static/icons/favicon.svg", "image/svg+xml"),
                "/icons/apple-touch-icon.png": ("static/icons/apple-touch-icon.png", "image/png"),
                "/icons/favicon-32.png": ("static/icons/favicon-32.png", "image/png"),
                "/icons/icon-192.png": ("static/icons/icon-192.png", "image/png"),
                "/icons/icon-512.png": ("static/icons/icon-512.png", "image/png"),
                "/icons/maskable-512.png": ("static/icons/maskable-512.png", "image/png"),
                "/icons/site.webmanifest": ("static/icons/site.webmanifest", "application/manifest+json"),
                "/icons/brand-symbol.svg": ("static/icons/brand-symbol.svg", "image/svg+xml"),
                "/icons/brand-symbol-reversed.svg": ("static/icons/brand-symbol-reversed.svg", "image/svg+xml"),
            }
            if parsed.path in static:
                relative, ctype = static[parsed.path]
                return self._send(200, (CONSOLE_ROOT / relative).read_bytes(), ctype)
            if not self._local_auth(parsed.path):
                return
            if parsed.path in ("/api/auth/challenge", "/api/auth/session"):
                return self._proxy("/v1/" + parsed.path.removeprefix("/api/"))
            if parsed.path in (
                "/api/identity",
                "/api/relationships",
                "/api/social/intents",
                "/api/keys",
            ):
                query = {
                    k: v[0]
                    for k, v in parse_qs(parsed.query).items()
                    if k in ("limit", "after")
                }
                target = "/v1/" + parsed.path.removeprefix("/api/")
                if query and parsed.path not in ("/api/identity", "/api/keys"):
                    target += "?" + urlencode(query)
                return self._proxy(target)
            if parsed.path == "/api/opportunities/followups":
                query = {
                    k: v[0]
                    for k, v in parse_qs(parsed.query).items()
                    if k in ("state", "after", "limit")
                }
                return self._proxy("/v1/opportunities/followups?" + urlencode(query))
            if re.fullmatch(
                r"/api/opportunities/followups/mem_[a-f0-9]{32}", parsed.path
            ):
                return self._proxy(
                    "/v1/opportunities/followups/" + parsed.path.rsplit("/", 1)[-1]
                )
            if parsed.path == "/api/opportunities/settings":
                query = parse_qs(parsed.query)
                if set(query) != {"profile_id"} or len(query["profile_id"]) != 1:
                    return self._send(400, b'{"error":"INVALID_PROFILE"}')
                return self._proxy(
                    "/v1/opportunities/settings?"
                    + urlencode({"profile_id": query["profile_id"][0]})
                )
            if parsed.path != "/api/opportunities/discover" and re.fullmatch(
                r"/api/opportunities/[A-Za-z0-9_-]{1,128}", parsed.path
            ):
                return self._proxy(
                    "/v1/opportunities/" + parsed.path.rsplit("/", 1)[-1]
                )
            if parsed.path == "/api/state":
                return self._proxy("/v1/console/state")
            if parsed.path == "/api/metrics":
                return self._proxy("/v1/metrics")
            if re.fullmatch(r"/api/ops/(overview|queues|cells|metering|audit)", parsed.path) or (
                parsed.path == "/api/audit/verify"
            ):
                query = {
                    k: v[0] for k, v in parse_qs(parsed.query).items() if k in ("limit",)
                }
                target = "/v1/" + parsed.path.removeprefix("/api/")
                if query:
                    target += "?" + urlencode(query)
                return self._proxy(target)
            if re.fullmatch(r"/api/tasks/tsk_[a-f0-9]{32}", parsed.path):
                return self._proxy("/v1/tasks/" + parsed.path.rsplit("/", 1)[-1])
            if parsed.path == "/api/search":
                params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                return self._proxy(
                    "/v1/search",
                    {
                        "query": params.get("q", ""),
                        "intent": params.get("intent", "fact"),
                        "purpose": params.get("purpose"),
                        "scope": params.get("scope", "self"),
                    },
                    method="POST",
                )
            return self._send(404, b'{"error":"NOT_FOUND"}')

        def _body(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if self.headers.get("Transfer-Encoding") or not 0 <= length <= 1_048_576:
                    self._send(413, b'{"error":"BODY_TOO_LARGE"}')
                    return None
                if length == 0:
                    return {}  # 空 body 合法（query 参数型接口，如 /api/search）
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise TypeError("body must be object")
                return body
            except (ValueError, TypeError, UnicodeDecodeError):
                self._send(400, b'{"error":"INVALID_JSON"}')
                return None

        def do_POST(self):
            if not self._local_auth(urlparse(self.path).path):
                return
            body = self._body()
            if body is None:
                return
            if (
                self.path
                in (
                    "/api/auth/register",
                    "/api/auth/login",
                    "/api/auth/logout",
                    "/api/auth/logout-all",
                    "/api/auth/password",
                    "/api/protocol",
                    "/api/ops/ingest",
                    "/api/opportunities/settings",
                    "/api/opportunities/discover",
                    "/api/opportunities/followups",
                    "/api/relationships",
                    "/api/intents",
                    "/api/context",
                    "/api/keys",
                    "/api/search",
                    "/api/ops/ingest",
                )
                or re.fullmatch(
                    r"/api/relationships/rel_[a-f0-9]{40}/(?:respond|shares|shares/[A-Za-z0-9_-]{1,128}/withdraw)",
                    self.path,
                )
                or re.fullmatch(r"/api/tasks/tsk_[a-f0-9]{32}/cancel", self.path)
            ):
                return self._proxy(
                    "/v1/" + self.path.removeprefix("/api/"), body, method="POST"
                )
            if self.path in ("/api/memories", "/api/add"):
                from datetime import UTC, datetime
                from uuid import uuid4

                payload = {
                    "content": body.get("content", ""),
                    "memory_layer": body.get("memory_layer", "sensitive"),
                    "source_uri": body.get("source_uri") or "console://" + uuid4().hex,
                    "actor": "console",
                    "occurred_at": datetime.now(UTC).isoformat(),
                }
                return self._proxy("/v1/memories", payload, method="POST")
            if self.path == "/api/pipelines":
                return self._proxy("/v1/tasks", body, method="POST")
            if self.path == "/api/manage" and body.get("action") in (
                "correct",
                "visibility",
                "authz",
                "forget",
            ):
                return self._proxy(
                    "/v1/manage/" + body["action"],
                    body.get("payload", {}),
                    method="POST",
                )
            if self.path == "/api/config":
                return self._send(
                    409,
                    '{"error":"RESTART_REQUIRED","reason":"通过部署配置修改并重启 API 和 Worker"}'.encode(),
                )
            return self._send(404, b'{"error":"NOT_FOUND"}')

        def do_DELETE(self):
            if not self._local_auth(urlparse(self.path).path):
                return
            if re.fullmatch(r"/api/keys/[a-f0-9]{64}", self.path):
                return self._proxy(
                    "/v1/keys/" + self.path.rsplit("/", 1)[-1], method="DELETE"
                )
            return self._send(404, b'{"error":"NOT_FOUND"}')

        def _proxy(self, target, body=None, method="GET"):
            if any(
                len(self.headers.get_all(name, [])) > 1
                for name in (
                    "Host",
                    "Origin",
                    "Cookie",
                    "Authorization",
                    "X-CSRF-Token",
                )
            ):
                return self._send(400, b'{"error":"AMBIGUOUS_HEADERS"}')
            try:
                code, data, ctype, cookies = app.request(
                    target, self.headers, body, method=method
                )
            except (urllib.error.URLError, TimeoutError, OSError):
                return self._send(502, b'{"error":"API_UNAVAILABLE"}')
            # Deliberately do not forward Location or follow upstream redirects with credentials.
            return self._send(code, data, ctype, cookies)

        def log_message(self, format, *args):
            logging.getLogger(__name__).info(format, *args)

    return Handler


def serve(host="127.0.0.1", port=8100, api_url="http://127.0.0.1:8000"):
    return ThreadingHTTPServer((host, port), make_handler(ConsoleApp(api_url)))


def main():
    parser = argparse.ArgumentParser(description="MetaMemory API 控制台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    with serve(args.host, args.port, args.api_url) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
