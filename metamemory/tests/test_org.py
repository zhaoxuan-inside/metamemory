"""chg-011 R1 组织租户：创建/邀请/响应/成员判权/组织域内容可见性矩阵。

不变量：成员资格≠内容权限（L1 仅作者、sensitive 仅作者、factual/profile 域内共享）；
owner 不可退出/不可被移除；agent 凭证不入组织上下文。
失败契约：protocol 动作 evolution 失败 → HTTP 400 + detail.reason_code（_run 映射）。
"""

import time
import unittest

from common import HttpIntegrationCase


class OrgScenarios(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.alice = {"Authorization": "Bearer " + self.api_key}
        self.bob_key = self.composition["keys"].create("t2", "d2", "bob", role="admin")
        self.bob = {"Authorization": "Bearer " + self.bob_key}
        self.carol_key = self.composition["keys"].create("t3", "d3", "carol", role="admin")
        self.carol = {"Authorization": "Bearer " + self.carol_key}
        self.composition["worker"].start()
        self.addCleanup(self.composition["worker"].stop)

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

    def action(self, verb, body, headers):
        status, data = self.request("/v1/protocol", {"action": verb, "body": body}, headers=headers)
        if status != 200 and isinstance(data, dict) and isinstance(data.get("detail"), dict):
            data = data["detail"]  # 失败契约：detail={reason_code, reason, retryable}
        return status, data

    def success(self, verb, body, headers):
        status, data = self.action(verb, body, headers)
        self.assertEqual(status, 200, f"{verb}: {data}")
        return data

    def expect_fail(self, verb, body, headers):
        status, data = self.action(verb, body, headers)
        self.assertEqual(status, 400, f"{verb} 应被拒绝: {status} {data}")
        self.assertEqual(data.get("reason_code"), "VALID_FAILED", data)
        return data

    def make_org(self, name="测试组织"):
        data = self.success("org_create", {"name": name}, self.alice)
        return data

    def invite(self, org_id, tenant_id, domain_id, actor, headers, decision=None):
        invited = self.success(
            "org_invite",
            {"org_id": org_id, "target": {"tenant_id": tenant_id, "domain_id": domain_id, "actor": actor}},
            headers,
        )
        if decision:
            return self.success("org_respond", {"org_id": org_id, "decision": decision},
                                {"Authorization": "Bearer " + self._key_of(actor)})
        return invited

    def _key_of(self, actor):
        return {"alice": self.api_key, "bob": self.bob_key, "carol": self.carol_key}[actor]

    def org_headers(self, org_id, actor):
        return {**{"Authorization": "Bearer " + self._key_of(actor)}, "x-mm-org": org_id}

    def test_create_invite_respond_flow(self):
        org = self.make_org()
        self.assertEqual(org["my_role"], "owner")
        self.assertEqual(org["verification_state"], "unverified")
        invite = self.invite(org["org_id"], "t2", "d2", "bob", self.alice)
        self.assertEqual(invite["member"]["state"], "pending")
        again = self.invite(org["org_id"], "t2", "d2", "bob", self.alice)  # 幂等：仍 pending
        self.assertEqual(again["member"]["state"], "pending")
        accepted = self.success("org_respond", {"org_id": org["org_id"], "decision": "accept"}, self.bob)
        self.assertEqual(accepted["member"]["state"], "accepted")
        members = self.success("org_members", {"org_id": org["org_id"]}, self.bob)
        roles = {m["personal_actor"]: m["role"] for m in members["members"]}
        self.assertEqual(roles, {"alice": "owner", "bob": "member"})
        self.invite(org["org_id"], "t3", "d3", "carol", self.alice, decision="decline")

    def test_org_name_canonical_unique_case_insensitive(self):
        self.make_org("Alpha Team")
        data = self.expect_fail("org_create", {"name": "alpha team"}, self.alice)
        self.assertIn("ORG-4090", data.get("reason", ""))

    def test_role_guards(self):
        org = self.make_org("守卫组织")
        data = self.expect_fail(
            "org_invite", {"org_id": org["org_id"], "target": {"tenant_id": "t3", "domain_id": "d3", "actor": "carol"}},
            self.bob,
        )
        self.assertIn("ORG-4030", data.get("reason", ""))
        self.invite(org["org_id"], "t2", "d2", "bob", self.alice)
        rogue = self.action("org_respond", {"org_id": org["org_id"], "decision": "accept"}, self.carol)
        self.assertEqual(rogue[0], 400)  # carol 无待响应邀请
        self.assertIn(
            "ORG-4033", self.expect_fail("org_leave", {"org_id": org["org_id"]}, self.alice).get("reason", "")
        )
        self.assertIn(
            "ORG-4033",
            self.expect_fail("org_remove", {"org_id": org["org_id"], "target_actor": "alice"}, self.alice)
            .get("reason", ""),
        )

    def test_membership_is_not_content_permission(self):
        """组织域可见性矩阵：factual L3 域内共享；sensitive 仅作者；外人/agent 不可入。"""
        org = self.make_org("内容组织")
        self.invite(org["org_id"], "t2", "d2", "bob", self.alice, decision="accept")
        headers_a = self.org_headers(org["org_id"], "alice")
        headers_b = self.org_headers(org["org_id"], "bob")
        for uri, layer in (("org://f1", "factual"), ("org://s1", "sensitive")):
            status, data = self.request(
                "/v1/memories",
                {"content": f"组织域{layer}内容 {uri}", "memory_layer": layer, "source_uri": uri,
                 "actor": "alice", "occurred_at": "2026-11-19T00:00:00+08:00"},
                headers=headers_a,
            )
            self.assertEqual(status, 202, data)
        status, _ = self.request(
            "/v1/memories",
            {"content": "bob 的组织域记录 org://b1", "memory_layer": "factual",
             "source_uri": "org://b1", "actor": "bob", "occurred_at": "2026-11-19T00:00:00+08:00"},
            headers=headers_b,
        )
        self.assertEqual(status, 202)
        self.assertTrue(self.wait_tasks(), "整理任务未在超时内完成")

        def texts_of(payload):
            items = payload.get("items") or payload.get("results") or []
            return " ".join(str(i.get("content") or i.get("object_value") or "") for i in items)

        status, data = self.request("/v1/search", {"query": "组织域", "scope": "self"}, headers=headers_b)
        self.assertEqual(status, 200, data)
        texts = texts_of(data)
        self.assertIn("factual", texts)
        self.assertNotIn("sensitive", texts)
        status, data = self.request("/v1/search", {"query": "组织域", "scope": "self"}, headers=headers_a)
        self.assertEqual(status, 200, data)
        self.assertIn("sensitive", texts_of(data))
        # 外人 carol 带组织头 → 403；agent 凭证带组织头 → 403 ORG-4031
        status, data = self.request("/v1/search", {"query": "组织域", "scope": "self"},
                                    headers=self.org_headers(org["org_id"], "carol"))
        self.assertEqual(status, 403, data)
        self.assertIn("ORG-4030", str(data))
        agent_key = self.composition["keys"].create("t1", "d1", "worker", role="agent", owner_actor="alice")
        status, data = self.request("/v1/search", {"query": "组织域", "scope": "self"},
                                    headers={"Authorization": "Bearer " + agent_key, "x-mm-org": org["org_id"]})
        self.assertEqual(status, 403, data)
        self.assertIn("ORG-4031", str(data))

    def test_leave_and_remove_end_access(self):
        org = self.make_org("退出组织")
        self.invite(org["org_id"], "t2", "d2", "bob", self.alice, decision="accept")
        left = self.success("org_leave", {"org_id": org["org_id"]}, self.bob)
        self.assertEqual(left["state"], "left")
        status, data = self.request("/v1/search", {"query": "x", "scope": "self"},
                                    headers=self.org_headers(org["org_id"], "bob"))
        self.assertEqual(status, 403, data)
        self.invite(org["org_id"], "t3", "d3", "carol", self.alice, decision="accept")
        removed = self.success("org_remove", {"org_id": org["org_id"], "target_actor": "carol"}, self.alice)
        self.assertEqual(removed["state"], "removed")

    def test_org_list_shows_memberships(self):
        org = self.make_org("列表组织")
        data = self.success("org_list", {}, self.alice)
        mine = {m["org_id"]: m for m in data["memberships"]}
        self.assertIn(org["org_id"], mine)
        self.assertEqual(mine[org["org_id"]]["role"], "owner")

    def test_enterprise_verification_flow(self):
        """R2 核验链：owner 提交→pending；非 operator 裁定→403；operator 裁定→verified 徽章。"""
        from metamemory_framework.security.keys import _hash

        operator_key = self.composition["keys"].create("t1", "d1", "root", role="admin")
        self.composition["keys"].grant_operator(_hash(operator_key))
        operator = {"Authorization": "Bearer " + operator_key}
        org = self.make_org("核验组织")
        self.invite(org["org_id"], "t2", "d2", "bob", self.alice, decision="accept")
        # member 不可提交（仅 owner）
        self.expect_fail("org_verify_submit", {"org_id": org["org_id"]}, self.bob)
        # owner 提交 → pending
        submitted = self.success("org_verify_submit", {"org_id": org["org_id"], "note": "材料已邮寄"}, self.alice)
        self.assertEqual(submitted["verification_state"], "pending")
        # pending 期间重复提交被拒
        data = self.expect_fail("org_verify_submit", {"org_id": org["org_id"]}, self.alice)
        self.assertIn("ORG-4091", data.get("reason", ""))
        # 非 operator 裁定 → 403
        status, data = self.action("org_verify_review", {"org_id": org["org_id"], "decision": "verified"}, self.alice)
        self.assertEqual(status, 403, data)
        self.assertIn("ORG-4035", str(data.get("reason", "")))
        # operator 裁定 → verified
        reviewed = self.success(
            "org_verify_review", {"org_id": org["org_id"], "decision": "verified", "note": "材料核验通过"},
            operator,
        )
        self.assertEqual(reviewed["verification_state"], "verified")
        listing = self.success("org_list", {}, self.alice)
        mine = {m["org_id"]: m for m in listing["memberships"]}
        self.assertEqual(mine[org["org_id"]]["verification_state"], "verified")


class TestOrg(OrgScenarios):
    """SQLite 临时目录（真实文件库）。"""


if __name__ == "__main__":
    unittest.main()
