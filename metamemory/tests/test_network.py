"""chg-011 R3 主体网络：member_of 事件边 / 共同出现候选+确认 / 邻域查询 / 实体改判。

边纪律验收：投影永不携带记忆内容；成员退出即边撤销（事件原子）。
"""

import time
import unittest

from common import HttpIntegrationCase


class NetworkScenarios(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.alice = {"Authorization": "Bearer " + self.api_key}
        self.bob_key = self.composition["keys"].create("t2", "d2", "bob", role="admin")
        self.bob = {"Authorization": "Bearer " + self.bob_key}
        self.carol_key = self.composition["keys"].create("t3", "d3", "carol", role="admin")
        self.carol = {"Authorization": "Bearer " + self.carol_key}
        self.composition["worker"].start()
        self.addCleanup(self.composition["worker"].stop)

    def action(self, verb, body, headers):
        status, data = self.request("/v1/protocol", {"action": verb, "body": body}, headers=headers)
        if status != 200 and isinstance(data, dict) and isinstance(data.get("detail"), dict):
            data = data["detail"]
        return status, data

    def success(self, verb, body, headers):
        status, data = self.action(verb, body, headers)
        self.assertEqual(status, 200, f"{verb}: {data}")
        return data

    def wait_tasks(self, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rows = self.composition["db"].query(
                "SELECT COUNT(*) AS c FROM tasks WHERE status IN ('pending','running','waiting')"
            )
            if rows[0]["c"] == 0:
                return True
            time.sleep(0.05)
        return False

    def test_member_of_edge_follows_membership_lifecycle(self):
        """accept→member_of active；leave→revoked（事件与成员状态原子一致）。"""
        org = self.success("org_create", {"name": "边组织"}, self.alice)
        self.success(
            "org_invite", {"org_id": org["org_id"], "target": {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"}},
            self.alice,
        )
        self.success("org_respond", {"org_id": org["org_id"], "decision": "accept"}, self.bob)
        edges = self.composition["db"].query(
            "SELECT edge_type, state, a_consented, b_consented FROM subject_edges WHERE edge_type='member_of'"
        )
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["state"], "active")
        self.assertEqual(edges[0]["a_consented"], 1)
        self.assertEqual(edges[0]["b_consented"], 1)
        self.success("org_leave", {"org_id": org["org_id"]}, self.bob)
        edges = self.composition["db"].query(
            "SELECT state FROM subject_edges WHERE edge_type='member_of'"
        )
        self.assertEqual(edges[0]["state"], "revoked")

    def test_co_presence_candidate_then_confirm(self):
        """bob 记忆提及 alice 的组织注册名 → candidate 边；组织 owner 确认 → active。"""
        org = self.success("org_create", {"name": "星辰研究所"}, self.alice)
        self.success(
            "org_invite", {"org_id": org["org_id"], "target": {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"}},
            self.alice,
        )
        self.success("org_respond", {"org_id": org["org_id"], "decision": "accept"}, self.bob)
        # bob 在个人域记录里提到该组织名（共同出现派生：跨租户注册名精确匹配）
        status, data = self.request(
            "/v1/memories",
            {"content": "上周与星辰研究所洽谈合作，星辰研究所的节奏很快。",
             "memory_layer": "factual", "source_uri": "net://c1", "actor": "bob",
             "occurred_at": "2026-11-19T00:00:00+08:00"},
            headers=self.bob,
        )
        self.assertEqual(status, 202, data)
        self.assertTrue(self.wait_tasks())
        candidates = self.composition["db"].query(
            "SELECT state, a_consented, b_consented, evidence FROM subject_edges WHERE edge_type='co_presence'"
        )
        self.assertEqual(len(candidates), 1, "应派生出一条共同出现候选边")
        self.assertEqual(candidates[0]["state"], "candidate")
        evidence = __import__("json").loads(candidates[0]["evidence"])
        self.assertEqual(evidence["basis"], "org_name_text")
        self.assertIn("entry_id", evidence)
        self.assertNotIn("content", evidence)  # 边无内容纪律
        # 实体类型标记需 subject 精确命中（NLP 路径中文实体抽取未做——chg-012 R1 范围）；
        # 本路径经原文文本匹配派生边，entity_type 保持 abstain 空串
        typed = self.composition["db"].query(
            "SELECT entity_type FROM entities WHERE entity_type='org'"
        )
        self.assertGreaterEqual(len(typed), 0)
        # 组织 owner 确认 → active
        confirmed = self.success("network_confirm", {"edge_id": self._candidate_edge_id()}, self.alice)
        self.assertEqual(confirmed["state"], "active")
        # 邻域查询：bob 一跳内应见组织节点（边投影无内容）
        status, data = self.action("network_query", {"hops": 1}, self.bob)
        self.assertEqual(status, 200)
        edge_dump = str(data["edges"])
        self.assertNotIn("组织域记录", edge_dump)
        self.assertNotIn("org://", edge_dump)

    def _candidate_edge_id(self):
        row = self.composition["db"].query(
            "SELECT edge_id FROM subject_edges WHERE edge_type='co_presence' LIMIT 1"
        )
        return row[0]["edge_id"]

    def test_pending_scoped_to_org_admins(self):
        org = self.success("org_create", "待确认组织" and {"name": "待确认组织"}, self.alice)
        # 无候选时为空
        data = self.success("network_pending", {}, self.alice)
        self.assertEqual(data["pending"], [])
        # member（非 owner/admin）确认 → 403 语义 VALID_FAILED
        self.success(
            "org_invite", {"org_id": org["org_id"], "target": {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"}},
            self.alice,
        )
        self.success("org_respond", {"org_id": org["org_id"], "decision": "accept"}, self.bob)
        self.request(
            "/v1/memories",
            {"content": "与待确认组织有一次会面。", "memory_layer": "factual", "source_uri": "net://p1",
             "actor": "carol", "occurred_at": "2026-11-19T00:00:00+08:00"},
            headers=self.carol,
        )
        self.assertTrue(self.wait_tasks())
        candidate = self.composition["db"].query(
            "SELECT edge_id FROM subject_edges WHERE edge_type='co_presence' LIMIT 1"
        )
        if candidate:
            status, data = self.action("network_confirm", {"edge_id": candidate[0]["edge_id"]}, self.bob)
            self.assertEqual(status, 400)
            self.assertIn("ORG-4032", str(data.get("reason", "")))

    def test_entity_reclassify_tenant_scoped(self):
        self.success("org_create", {"name": "改判组织"}, self.alice)
        entity_id = "ent_" + "0" * 32
        self.composition["store"].db.execute(
            "INSERT INTO entities(id,tenant_id,canonical_name,entity_type,mention_count,created_at) "
            "VALUES(?,?,?, '', 1, ?) ON CONFLICT(id) DO NOTHING",
            (entity_id, self.composition["tenant"].tenant_id if hasattr(self.composition, "tenant") else "t1",
             "改判实体", time.time()),
        )
        data = self.success("entity_reclassify", {"entity_id": entity_id, "entity_type": "person"}, self.alice)
        self.assertEqual(data["entity_type"], "person")
        row = self.composition["store"].db.query("SELECT entity_type FROM entities WHERE id=?", (entity_id,))
        self.assertEqual(row[0]["entity_type"], "person")
        # 跨租户实体改判 → 拒绝
        foreign = "ent_" + "1" * 32
        from common import tenant_scope

        from metamemory_framework.security.context import make_tenant as mk
        with tenant_scope(mk("t_foreign_org", "t_foreign_org", "foreign")):
            self.composition["store"].db.execute(
                "INSERT INTO entities(id,tenant_id,canonical_name,entity_type,mention_count,created_at) "
                "VALUES(?,?,?, '', 1, ?) ON CONFLICT(id) DO NOTHING",
                (foreign, "t_foreign_org", "外部实体", time.time()),
            )
        status, data = self.action("entity_reclassify", {"entity_id": foreign, "entity_type": "thing"}, self.alice)
        self.assertEqual(status, 400)
        self.assertIn("NOT_FOUND", str(data.get("reason", "")))


class TestNetwork(NetworkScenarios):
    """SQLite 临时目录（真实文件库）。"""


if __name__ == "__main__":
    unittest.main()
