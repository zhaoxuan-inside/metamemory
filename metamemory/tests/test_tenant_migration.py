"""租户迁移工具（chg-019）：export → import 幂等回放 + switch 目录切流。

双组合（源 cell / 目标 cell）逐表行数与内容一致性；目录行为 upsert 语义。
"""

import json  # noqa: F401  (保持与其它测试一致的导入面)
import tempfile
import unittest

from common import HttpIntegrationCase  # 先引导 sys.path（common 自带仓库路径注入）；真实 HTTP 写入面

import bootstrap
from metamemory.tools.tenant_migration import _tenant_tables_sqlite, export_tenant, import_tenant, switch_directory
from metamemory_framework.security.context import make_tenant, set_tenant


class SecondCell:
    """目标 cell 组合的临时生命周期（独立数据目录）。"""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="metamemory-migrate-dst-")

    def __enter__(self):
        cfg = self._cfg()
        self.composition = bootstrap.build_composition(config=cfg)
        return self.composition

    def __exit__(self, *exc):
        bootstrap.close_composition(self.composition)
        self._tmp.cleanup()

    def _cfg(self):
        from metamemory.config import MetaMemoryConfig, StorageConfig

        return MetaMemoryConfig(storage=StorageConfig(data_dir=self._tmp.name))


class TestTenantMigration(HttpIntegrationCase):
    def seed(self):
        """写入两租户数据：t1 经真实 HTTP 面；干扰租户经进程内协议直写。"""
        import time as _time

        from api.app import build_context
        from metamemory_framework.container.types import Evolution

        occurred = _time.strftime("%Y-%m-%dT%H:%M:%S+00:00", _time.gmtime())
        task_ids = []
        for i in range(3):
            status, out = self.request(
                "/v1/memories",
                {
                    "content": f"迁移源租户记忆条目 {i}，内容足够长以构成有效 episode。",
                    "memory_layer": "factual",
                    "source_uri": "migrate://" + str(i),
                    "actor": "alice",
                    "occurred_at": occurred,
                },
            )
            self.assertEqual(status, 202, out)
            if out.get("task_id"):
                task_ids.append(out["task_id"])
        # entries 由 NLP 管道产出：处理任务（nlp 模式同步失败即跳过，episodes 已在）
        for tid in task_ids:
            self.composition["worker"]._process_task(tid)
        other = make_tenant("t_other", "d_other", "other-actor")
        set_tenant(other)
        output = {}
        ok = self.composition["protocol"]["add"](
            {
                "event": {
                    "content": "干扰租户条目：不应随主租户搬迁。",
                    "actor": "other-actor",
                    "occurred_at": occurred,
                    "source_uri": "migrate://other",
                }
            },
            output,
            build_context(self.composition, other),
            other,
            self.composition["console_metrics"],
            Evolution(),
        )
        assert ok, output
        set_tenant(make_tenant("t1", "d1", "alice"))

    def table_counts(self, composition, tenant_id):
        set_tenant(make_tenant(tenant_id, tenant_id, "migration"))
        counts = {}
        for table in _tenant_tables_sqlite(composition["db"]):
            rows = composition["db"].query(f"SELECT COUNT(*) AS n FROM {table} WHERE tenant_id=?", (tenant_id,))
            counts[table] = rows[0]["n"]
        return counts

    def test_export_import_roundtrip_is_complete_and_idempotent(self):
        self.seed()
        src = self.composition
        with tempfile.TemporaryDirectory(prefix="mm-mig-") as tmp:
            export_path = tmp + "/tenant.jsonl"
            counts = export_tenant(src["db"], "t1", export_path)
            self.assertGreater(counts.get("memory_episodes", 0), 0, "至少导出 episodes")
            self.assertGreater(counts.get("memory_entries", 0), 0, "至少导出 entries")
            with SecondCell() as dst:
                imported = import_tenant(dst["db"], export_path, "t1")
                self.assertEqual(imported.get("memory_episodes", 0), counts["memory_episodes"])
                self.assertEqual(imported.get("memory_entries", 0), counts["memory_entries"])
                # 一致性：逐表行数相等
                self.assertEqual(
                    self.table_counts(src, "t1"),
                    self.table_counts(dst, "t1"),
                )
                # 幂等：重放冲突全部跳过
                replay = import_tenant(dst["db"], export_path, "t1")
                self.assertEqual(replay.get("memory_entries", 0), 0)
                # 干扰租户不受影响（所有域表 0 行）
                other_counts = self.table_counts(dst, "t_other")
                self.assertEqual(sum(other_counts.values()), 0, other_counts)
                # 目标 cell 直读召回 smoke（RLS 语义下自租户可读）
                set_tenant(make_tenant("t1", "d1", "alice"))
                self.assertGreater(len(dst["store"].episodes), 0)

    def test_switch_directory_upsert_and_rollback_path(self):
        with tempfile.TemporaryDirectory(prefix="mm-dir-") as tmp:
            dsn = tmp + "/directory.sqlite"
            switch_directory(dsn, "t_mig", "cell-a")
            switch_directory(dsn, "t_mig2", "cell-a")
            switch_directory(dsn, "t_mig", "cell-b")  # 切流（回滚=切回）
            import sqlite3

            with sqlite3.connect(dsn) as conn:
                rows = dict(conn.execute("SELECT tenant_id,cell_id FROM tenant_directory").fetchall())
            self.assertEqual(rows, {"t_mig": "cell-b", "t_mig2": "cell-a"})


if __name__ == "__main__":
    unittest.main()
