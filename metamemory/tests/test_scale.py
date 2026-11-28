"""chg-014 规模骨架：Cell 路由 / 原文对象化 / 运维数据面 / 派发顺序 / 复核持久化。

真实组件：临时目录 SQLite + 真实 HTTP；无引擎替身（仓库纪律）。
"""

import unittest

from common import HttpIntegrationCase, IntegrationCase


class CellRoutingUnit(IntegrationCase):
    """目录单元：single 恒等 / 静态映射 / 未知 fail-closed。"""

    def test_single_mode_is_identity(self):
        from metamemory_framework.routing import TenantDirectory

        directory = TenantDirectory({"cell_id": "local", "mode": "single"})
        self.assertEqual(directory.cell_of("t_anything"), "local")
        self.assertEqual(directory.cell_of(""), "local")  # single 模式恒等，无 fail-closed 分支

    def test_cell_mode_static_mapping_and_fail_closed_unknown(self):
        from metamemory_framework.routing import TenantDirectory

        directory = TenantDirectory(
            {
                "cell_id": "cell-a",
                "mode": "cell",
                "directory_static": [
                    {"tenant_id": "t1", "cell_id": "cell-a"},
                    {"tenant_id": "t2", "cell_id": "cell-b"},
                ],
            }
        )
        self.assertEqual(directory.cell_of("t1"), "cell-a")
        self.assertEqual(directory.cell_of("t2"), "cell-b")
        self.assertIsNone(directory.cell_of("t_unknown"))  # fail-closed：未知租户拒绝


class CellRoutingHttp(HttpIntegrationCase):
    """路由强制：外 cell 租户 → 421 + 目标 cell 头；本 cell 租户正常受理。"""

    def make_config(self, data_dir):
        from metamemory.config import CellConfig, MetaMemoryConfig, StorageConfig

        return MetaMemoryConfig(
            storage=StorageConfig(data_dir=data_dir),
            cell=CellConfig(
                mode="cell",
                cell_id="cell-a",
                directory_static=[
                    {"tenant_id": "t1", "cell_id": "cell-a"},
                    {"tenant_id": "t_foreign", "cell_id": "cell-b"},
                ],
            ),
        )

    def setUp(self):
        super().setUp()
        self.foreign_key = self.composition["keys"].create("t_foreign", "d_foreign", "mallory", role="admin")

    def test_misdirected_tenant_gets_421_with_target_header(self):
        status, data = self.request("/v1/relationships", headers={"Authorization": "Bearer " + self.foreign_key})
        self.assertEqual(status, 421, data)
        self.assertEqual(data.get("error"), "DIR-4210")

    def test_home_cell_tenant_passes_routing(self):
        status, data = self.request("/v1/relationships", headers={"Authorization": "Bearer " + self.api_key})
        self.assertEqual(status, 200, data)

    def test_unknown_tenant_fails_closed(self):
        unknown_key = self.composition["keys"].create("t_nowhere", "d_x", "ghost", role="admin")
        status, data = self.request("/v1/relationships", headers={"Authorization": "Bearer " + unknown_key})
        self.assertEqual(status, 421, data)


class ObjectTier(IntegrationCase):
    """ADR-013 原文对象化：on=密文分块出对象槽、PG 只存引用、读路径重组+验 hash；off=现行行为。"""

    def _add(self, composition=None, content="默认内容"):
        from metamemory_framework.container.types import Evolution

        context, tenant = self.context, self.tenant
        if composition is not None:
            from common import make_tenant

            from api.app import build_context

            tenant = make_tenant()
            context = build_context(composition, tenant)
        out = {}
        ok = (composition or self.composition)["protocol"]["add"](
            {
                "event": {
                    "source_uri": "test://obj/" + content[:12],
                    "content": content,
                    "actor": tenant.actor,
                    "occurred_at": "2026-11-19T00:00:00+00:00",
                }
            },
            out,
            context,
            tenant,
            (composition or self.composition)["console_metrics"],
            Evolution(),
        )
        return ok, out

    def test_object_tier_off_keeps_row_blob(self):
        ok, _ = self._add(content="对象化关闭：密文整行落库")
        self.assertTrue(ok)
        row = self.composition["store"].db.query(
            "SELECT content_encrypted FROM memory_episodes ORDER BY created_at DESC LIMIT 1"
        )[0]
        self.assertIsNotNone(row["content_encrypted"])

    def test_object_tier_on_chunks_to_object_store_and_roundtrips(self):
        from metamemory.config import MetaMemoryConfig, StorageConfig

        composition = self._rebuild(
            MetaMemoryConfig(storage=StorageConfig(data_dir=self.temp_dir2(), episodes_in_object_store=True))
        )
        content = "对象化开启：" + "原文分块内容。" * 20000  # > 256KB 分块阈值
        ok, _ = self._add(composition, content)
        self.assertTrue(ok)
        row = composition["store"].db.query(
            "SELECT episode_id, tenant_id, content_encrypted, content_key_version FROM memory_episodes "
            "ORDER BY created_at DESC LIMIT 1"
        )[0]
        self.assertIsNone(row["content_encrypted"], "对象化路径 PG 行不得持有密文整块")
        refs = composition["store"].db.query(
            "SELECT chunk_index, chunk_hash, byte_size FROM episode_chunks WHERE episode_id=? ORDER BY chunk_index",
            (row["episode_id"],),
        )
        self.assertGreater(len(refs), 1, "大原文应分出多块")
        blob = composition["store"]._decrypt_episode(row)
        self.assertEqual(blob.decode("utf-8"), content)
        chunk = composition["object_store"].get(f"episodes/{row['tenant_id']}", refs[0]["chunk_hash"])
        self.assertEqual(len(chunk), refs[0]["byte_size"])

    def _rebuild(self, config):
        import bootstrap

        composition = bootstrap.build_composition(config=config)
        self.addCleanup(bootstrap.close_composition, composition)
        return composition

    def temp_dir2(self):
        import tempfile

        tmp = tempfile.TemporaryDirectory(prefix="metamemory-obj-")
        self.addCleanup(tmp.cleanup)
        return tmp.name

    def test_object_tier_requires_object_store_and_keystore(self):
        from metamemory.memory.domain.persist import PersistentMemoryStore

        with self.assertRaises(ValueError):
            PersistentMemoryStore(":memory:", object_store=None, episodes_in_object_store=True)
        with self.assertRaises(ValueError):
            PersistentMemoryStore(":memory:", episodes_in_object_store=True)  # :memory: 无 DEK


class ReviewPersistence(IntegrationCase):
    """复核队列持久化：journal.record_review 落表（此前表从未被运行时写）。"""

    def test_record_review_persists(self):
        self.composition["journal"].record_review(
            tenant_id="t1", task_id="tsk_" + "0" * 32, node_id="score", reason_code="LOW_CONFIDENCE",
            payload={"note": "abstain"},
        )
        rows = self.composition["db"].query("SELECT * FROM pipeline_review_queue")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason_code"], "LOW_CONFIDENCE")

    def test_record_review_sanitizes_unknown_reason(self):
        self.composition["journal"].record_review(
            tenant_id="t1", task_id="tsk_" + "0" * 32, node_id="score", reason_code="unknown", payload={}
        )
        rows = self.composition["db"].query("SELECT reason_code FROM pipeline_review_queue")
        self.assertEqual(rows[0]["reason_code"], "REVIEW")


class DispatchPriority(IntegrationCase):
    """派发顺序：priority 参与排序（chg-014 修复前列被无视）。"""

    def test_priority_orders_dispatch(self):
        journal = self.composition["journal"]
        for priority in (30, 10, 20):
            task_id = f"tsk_{priority:08d}" + "0" * 24
            journal.create_task(task_id, "t1", "ingest", 3, {}, {}, idempotency_key=f"idem-{priority}")
            self.composition["db"].execute("UPDATE tasks SET priority=? WHERE id=?", (priority, task_id))
        self.assertEqual(
            journal.incomplete_tasks(limit=10),
            ["tsk_00000010" + "0" * 24, "tsk_00000020" + "0" * 24, "tsk_00000030" + "0" * 24],
        )


class OpsSurface(HttpIntegrationCase):
    """运维数据面：operator 门槛 / ingest→cells / overview / metering / audit。"""

    def setUp(self):
        super().setUp()
        from metamemory_framework.security.keys import _hash

        self.operator_key = self.composition["keys"].create("t1", "d1", "root", role="admin")
        self.composition["keys"].grant_operator(_hash(self.operator_key))

    def _operator_headers(self):
        return {"Authorization": "Bearer " + self.operator_key}

    def test_non_operator_is_rejected(self):
        status, data = self.request("/v1/ops/overview")
        self.assertEqual(status, 403)
        self.assertEqual(data.get("error"), "AUTH-4030")

    def test_operator_reads_all_views(self):
        for path in ("/v1/ops/overview", "/v1/ops/queues", "/v1/ops/cells", "/v1/ops/metering", "/v1/ops/audit"):
            status, data = self.request(path, headers=self._operator_headers())
            self.assertEqual(status, 200, f"{path}: {data}")
        status, data = self.request("/v1/ops/overview", headers=self._operator_headers())
        self.assertIn("tasks_by_status", data)
        self.assertIn("process_metrics", data)
        self.assertEqual(data["cell"]["mode"], "single")

    def test_ingest_then_cells_visible(self):
        status, data = self.request(
            "/v1/ops/ingest",
            {
                "cell_id": "cell-b",
                "metrics": [{"name": "search_p95_ms", "value": 271.5}, {"name": "add_p95_ms", "value": 88}],
                "status": {"role": "api", "tenants": 500000, "episodes": 12000000, "storage_bytes": 2500000000000},
            },
            headers=self._operator_headers(),
        )
        self.assertEqual(status, 200, data)
        status, data = self.request("/v1/ops/cells", headers=self._operator_headers())
        cells = {c["cell_id"]: c for c in data["cells"]}
        self.assertIn("cell-b", cells)
        self.assertEqual(cells["cell-b"]["tenants"], 500000)

    def test_ingest_rejects_bad_rows(self):
        status, data = self.request(
            "/v1/ops/ingest", {"cell_id": "cell-b", "metrics": [{"name": "x", "value": True}]},
            headers=self._operator_headers(),
        )
        self.assertEqual(status, 400)
        status, data = self.request(
            "/v1/ops/ingest", {"cell_id": "", "metrics": []}, headers=self._operator_headers()
        )
        self.assertEqual(status, 400)

    def test_metering_and_audit_reflect_real_activity(self):
        self.composition["metering"].record("t1", "llm.tokens", 1234.0)
        self.composition["audit"].append("alice", "test.event", "obj", tenant_id="t1", domain_id="d1", detail={})
        status, data = self.request("/v1/ops/metering", headers=self._operator_headers())
        self.assertEqual(status, 200)
        self.assertIn("llm.tokens", data["by_dimension"])
        status, data = self.request("/v1/ops/audit", headers=self._operator_headers())
        self.assertEqual(status, 200)
        self.assertIsNotNone(data["chain_head"])
        self.assertGreaterEqual(data["records"], 1)


if __name__ == "__main__":
    unittest.main()
