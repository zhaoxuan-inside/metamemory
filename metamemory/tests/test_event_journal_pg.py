"""事件正本 PG 变体（M2，测试机/CI 真实 PostgreSQL）：触发器捕获 + jsonb_populate_record 回放。

PG 特有关注点：memory_entries.embedding 是 vector 列（to_jsonb → 文本 →
populate_record 按列类型回铸）+ RLS 活性下的租户上下文写路径。
无 Docker/DSN 环境显式跳过（对齐既有 PG 套件守卫）。
"""

import unittest

import common  # noqa: F401  独立运行的路径引导
from postgres_support import PostgresBackend

from metamemory.memory.domain.event_journal import (
    compare_plane,
    drop_event_capture,
    read_events,
    replay_events,
    snapshot_plane,
)


class TestEventJournalPg(PostgresBackend, common.IntegrationCase):
    def test_capture_rebuild_vector_and_rls_on_real_pg(self):
        # 工作负载：真实 nlp 管道（第一套生产组合，RLS 活性）
        _, fp = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        ok, done = self.call(self.composition["engine"].run_flow, {"task_id": fp["task_id"]})
        self.assertTrue(ok, done)
        entries = list(self.composition["store"].entries.values())
        self.assertTrue(entries, "工作负载应产出条目")
        # PG 特有：语义向量（vector 列进事件行镜像 → 回放按列类型回铸）
        entry = entries[0]
        entry.embedding = [0.1, 0.2, 0.3]
        entry.embedding_model = "probe-model"
        self.composition["store"].set_entry_embedding(entry)
        before = snapshot_plane(self.composition["store"].db)
        events = read_events(self.composition["store"].db)
        self.assertGreaterEqual(len(events), 4)
        self.assertTrue(any(e["table_name"] == "memory_entries" for e in events))

        # 全新空库重建（第二套生产组合，同档 RLS）
        import bootstrap

        rebuild = bootstrap.build_composition(config=self.make_config(self._tmp.name + "-rebuild"))
        self.addCleanup(bootstrap.close_composition, rebuild)
        target_db = rebuild["store"].db
        drop_event_capture(target_db)  # 回放期不产生二次事件
        applied = replay_events(target_db, events, reinstall=False)
        problems = compare_plane(before, snapshot_plane(target_db))
        self.assertEqual(problems, [], f"PG 重建投影与原库不一致: {problems}")

        # 向量列精确回铸
        rebuilt = [e for e in rebuild["store"].entries.values() if e.entry_id == entry.entry_id]
        self.assertTrue(rebuilt, "回放后条目应存在")
        self.assertIsNotNone(rebuilt[0].embedding, "vector 列应回铸为非空")
        self.assertEqual([round(x, 6) for x in rebuilt[0].embedding], [round(x, 6) for x in [0.1, 0.2, 0.3]])
        self.assertEqual(applied, len(events))


if __name__ == "__main__":
    unittest.main()
