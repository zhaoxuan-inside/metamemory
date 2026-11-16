"""真实 API、并发授权与安装配置的发行验收。"""

import base64
import hashlib
import json
import secrets
import sys
import threading
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import test_mcp_sdk
from common import HttpIntegrationCase, IntegrationCase
from postgres_support import PostgresBackend

from api.oauth import OAuthError, exchange_token, issue_authorization_code
from metamemory_client.cli import export_config


class OAuthConcurrency:
    def test_code_can_be_consumed_only_once_concurrently(self):
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        code = issue_authorization_code(
            self.composition,
            "metamemory-integration",
            challenge,
            "http://127.0.0.1/callback",
            {"tenant_id": "t1", "domain_id": "d1", "actor": "alice"},
        )["code"]
        gate, results = threading.Barrier(4), []

        def exchange():
            gate.wait(timeout=5)
            try:
                results.append(
                    exchange_token(
                        self.composition,
                        "authorization_code",
                        code,
                        verifier,
                        "metamemory-integration",
                        "http://127.0.0.1/callback",
                    )
                )
            except OAuthError:
                results.append(None)

        threads = [threading.Thread(target=exchange) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(results), 4)
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.composition["keys"].count(), 1)


class TestSQLiteRelease(OAuthConcurrency, IntegrationCase):
    def test_export_uses_virtualenv_executable_and_no_inline_credentials(self):
        path = Path(self._tmp.name) / "client.json"
        path.write_text("{}")
        codex = tomllib.loads(export_config("codex", str(path)))["mcp_servers"]["metamemory"]
        self.assertEqual(codex["command"], sys.executable)
        self.assertEqual(codex["env"], {"MM_CLIENT_CONFIG": str(path)})
        for tool in ("cursor", "claude-code"):
            config = export_config(tool, str(path))
            self.assertEqual(config["mcpServers"]["metamemory"]["command"], sys.executable)
        hooks = export_config("claude-code", str(path), True)["settings"]["hooks"]
        self.assertEqual(set(hooks), {"Stop", "UserPromptSubmit"})


class TestKeyLifecycle(HttpIntegrationCase):
    def test_issuance_listing_revocation_and_domain_scoped_audit(self):
        status, issued = self.request("/v1/keys", {"actor": "release-agent", "role": "agent"})
        self.assertEqual(status, 200)
        key = issued["key"]
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + key})[0], 200)
        _, listing = self.request("/v1/keys")
        key_id = next(row["key_id"] for row in listing["keys"] if row["actor"] == "release-agent")
        self.assertNotIn(key, json.dumps(listing))
        foreign = self.composition["keys"].create("t1", "another-domain", "admin")
        self.composition["audit"].append(
            "foreign", "private-domain-action", "private-domain-object", tenant_id="t1", domain_id="another-domain"
        )
        _, audit = self.request("/v1/audit")
        self.assertNotIn("private-domain-object", json.dumps(audit))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(
            self.base + "/v1/keys/" + key_id, method="DELETE", headers={"Authorization": "Bearer " + foreign}
        )
        with self.assertRaises(urllib.error.HTTPError) as denied:
            opener.open(request, timeout=5)
        self.assertEqual(denied.exception.code, 404)
        request.add_header("Authorization", "Bearer " + self.api_key)
        with opener.open(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + key})[0], 401)
        self.assertEqual(self.request("/v1/keys", {"role": "invalid"})[0], 400)


class TestPostgresMcp(PostgresBackend, test_mcp_sdk.TestMcpSdk):
    """与 SQLite 使用相同的官方 SDK HTTP/stdio 真实验收。"""


class TestPostgresOAuth(OAuthConcurrency, PostgresBackend, IntegrationCase):
    """PostgreSQL 原生事务阻止授权码的并发重放。"""
