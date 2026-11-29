"""事件正本等价性验收（M2，v1.1 P2）：删投影库 → 从事件日志重建 → 逐表逐行比对。

工作负载覆盖正本捕获的全部写路径：nlp 管道（episode/segment/entry/词条/边）+
supersede + 可见性 + **裸 SQL 直写**（layers/nlp 的 profile_state、annotations、
memory_terms 直改——触发器捕获的核心价值所在）。PG 变体见 test_event_journal_pg.py。
"""

import json
import unittest

from common import IntegrationCase, skip_on_pg

from metamemory.memory.domain.event_journal import (
    compare_plane,
    read_events,
    replay_events,
    snapshot_plane,
)
from metamemory.memory.domain.models import MemoryEntry, MemoryEpisode


class TestEventJournal(IntegrationCase):
    def run_workload(self):
        """真实写路径工作负载：nlp 管道 + 治理 + 裸 SQL 直写。"""
        _, fp = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        ok, done = self.call(self.composition["engine"].run_flow, {"task_id": fp["task_id"]})
        self.assertTrue(ok, done)
        entries = list(self.store.entries.values())
        self.assertTrue(entries, "工作负载应产出条目")
        entry_id = entries[0].entry_id
        # 裸 SQL 直写路径（触发器捕获的核心价值）：协议层绕过收口方法的写
        self.store.db.execute(
            "UPDATE memory_access SET profile_audience='contacts' WHERE entry_id=?", (entry_id,)
        )
        self.store.db.execute(
            "INSERT INTO entry_annotations VALUES(?,?,?,?) ON CONFLICT(entry_id) "
            "DO UPDATE SET payload=excluded.payload",
            (entry_id, "pii-probe", json.dumps({"probe": True}), "2026-11-28T00:00:00+00:00"),
        )
        return fp, entry_id

    def test_captures_pipeline_and_raw_sql_writes(self):
        self.run_workload()
        events = read_events(self.store.db)
        self.assertGreaterEqual(len(events), 4)
        tables = {e["table_name"] for e in events}
        self.assertIn("memory_episodes", tables)
        self.assertIn("memory_entries", tables)
        self.assertIn("memory_terms", tables)  # nlp 直写面
        self.assertIn("entry_annotations", tables)  # 裸 SQL 直写面
        for e in events:
            if e["table_name"] == "memory_entries":
                self.assertIn("entry_id", e["row_data"])

    def test_rebuild_matches_snapshot_cross_db(self):
        self.run_workload()
        before = snapshot_plane(self.store.db)
        events = read_events(self.store.db)
        import tempfile
        from pathlib import Path

        from metamemory.memory.domain.persist import CORE_SCHEMA, SqliteDb

        with tempfile.TemporaryDirectory() as tmp:
            target = SqliteDb(str(Path(tmp) / "rebuild.db"), schemas=[])
            target.ensure_schema(CORE_SCHEMA)
            target.ensure_schema(CORE_SCHEMA.with_name("sqlite_nlp_tables.sql"))
            target.ensure_schema(CORE_SCHEMA.with_name("sqlite_layer_tables.sql"))
            target.ensure_schema(CORE_SCHEMA.with_name("sqlite_social_tables.sql"))
            target.ensure_schema(CORE_SCHEMA.with_name("sqlite_auth_tables.sql"))
            replay_events(target, events, reinstall=False)
            problems = compare_plane(before, snapshot_plane(target))
        self.assertEqual(problems, [], f"重建投影与原库不一致: {problems}")

    def test_wipe_and_rebuild_in_place(self):
        """删投影库（字面验收）：抹掉内存面 → 原地回放 → 与抹前快照一致。"""
        self.run_workload()
        before = snapshot_plane(self.store.db)
        events = read_events(self.store.db)
        replay_events(self.store.db, events, wipe=True)  # 抹库在捕获拆除窗口内，不入正本
        problems = compare_plane(before, snapshot_plane(self.store.db))
        self.assertEqual(problems, [], f"原地重建与抹前状态不一致: {problems}")
        # 重建后捕获仍在：新写入继续产生事件
        tail_before = read_events(self.store.db)[-1]["seq"]
        self.store.add_episode(
            MemoryEpisode(
                "ep_after_rebuild", "t1", "d1", "repo://after", "重建后新原文", "alice",
                "2026-11-28T00:00:00+00:00", owner_actor="alice",
            )
        )
        tail = read_events(self.store.db)
        self.assertGreater(tail[-1]["seq"], tail_before)

    def test_supersede_and_visibility_are_captured(self):

        episode = self.store.add_episode(
            MemoryEpisode(
                "ep_sup", "t1", "d1", "repo://sup", "内容 sup", "alice",
                "2026-11-28T00:00:00+00:00", owner_actor="alice",
            )
        )
        entry = self.store.add_entry(
            MemoryEntry(
                entry_id="mem_sup", tenant_id="t1", domain_id="d1", subject="alice",
                predicate="偏好", object_value="结论 sup", entry_type="preference",
                valid_from="2026-11-28T00:00:00+00:00", anchor_episode=episode.episode_id,
                anchor_span=(0, 5), owner_actor="alice",
            )
        )
        newer = self.store.add_entry(
            MemoryEntry(
                entry_id="mem_sup2", tenant_id="t1", domain_id="d1", subject="alice",
                predicate="偏好", object_value="结论 sup 新版", entry_type="preference",
                valid_from="2026-11-28T00:00:00+00:00", anchor_episode=episode.episode_id,
                anchor_span=(0, 5), owner_actor="alice",
            )
        )
        self.store.supersede(entry, newer)
        self.store.set_entry_visibility(newer)
        ops = {(e["table_name"], e["op"]) for e in read_events(self.store.db)}
        self.assertIn(("memory_entries", "UPDATE"), ops)  # supersede 关闭旧原子
        self.assertIn(("memory_access", "UPDATE"), ops)  # 可见性变更

    @skip_on_pg()
    def test_all_plane_tables_have_primary_keys(self):
        """正本捕获的完整性前提：每张正本表都可内省出主键。"""
        from metamemory.memory.domain.event_journal import MEMORY_EVENT_TABLES, _table_pk

        for table in MEMORY_EVENT_TABLES:
            self.assertTrue(_table_pk(self.store.db, table, "sqlite"), f"{table} 缺主键")


if __name__ == "__main__":
    unittest.main()
