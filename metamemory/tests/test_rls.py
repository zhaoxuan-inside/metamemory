"""chg-011 R4 PG 行级安全验收（ADR-012 数据主权硬边界）——仅真实 PostgreSQL 可跑。

验收面：跨租户读=0 行；跨租户写=WITH CHECK 违反；未设租户上下文=拒绝（fail-closed）。
CI 环境（有 registry）执行；本沙箱无 Docker registry 访问时明确跳过。
"""

import unittest

import psycopg
from common import HttpIntegrationCase
from postgres_support import PostgresBackend


class RlsScenarios:  # 纯 mixin：RLS 仅 PG 档可验，SQLite 收集即跳过
    def test_cross_tenant_read_is_empty_and_write_violates(self):
        from metamemory_framework.security.context import make_tenant, set_tenant

        status, data = self.request(
            "/v1/memories",
            {"content": "RLS 隔离验收原文", "memory_layer": "factual", "source_uri": "rls://1",
             "actor": "alice", "occurred_at": "2026-11-19T00:00:00+08:00"},
        )
        self.assertEqual(status, 202, data)
        db = self.composition["db"]
        set_tenant(make_tenant("t1", "d1", "alice"))  # t1/d1/alice
        own = db.query("SELECT COUNT(*) AS c FROM memory_episodes WHERE tenant_id=?", ("t1",))
        self.assertEqual(own[0]["c"], 1)
        # 切到 t2 上下文：t1 数据不可见（RLS 策谓词）
        set_tenant(make_tenant("t2", "d2", "bob"))
        foreign = db.query("SELECT COUNT(*) AS c FROM memory_episodes WHERE tenant_id=?", ("t1",))
        self.assertEqual(foreign[0]["c"], 0, "RLS 应使跨租户读返回 0 行")
        # t2 上下文写 t1 行 → WITH CHECK 违反
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            db.execute(
                "INSERT INTO memory_episodes(episode_id,tenant_id,domain_id,source_uri,content,actor,"
                "occurred_at,topics,content_hash,content_encrypted,content_key_version,created_at) "
                "VALUES('ep_rls_probe','t1','d1','rls://x','x','bob','2026-11-19','','x',NULL,1,'now')"
            )
        # 无租户上下文 → 策谓词为假 → 读 0 行（fail-closed）
        set_tenant(None)
        anonymous = db.query("SELECT COUNT(*) AS c FROM memory_episodes WHERE tenant_id=?", ("t1",))
        self.assertEqual(anonymous[0]["c"], 0)


class TestRls(PostgresBackend, RlsScenarios, HttpIntegrationCase):
    """真实 Docker PG；RLS 策略由 postgres_rls.sql init 应用。"""


if __name__ == "__main__":
    unittest.main()
