"""chg-013 信任栈：逐条签名（episode 签发即签+verify）+ 委托承诺（mandate 升格+预算+去重）。"""

import unittest

from common import HttpIntegrationCase


class EpisodeSigning(HttpIntegrationCase):
    def test_episode_signed_and_verifiable(self):
        status, data = self.request(
            "/v1/memories",
            {"content": "签名验收：原文落袋即签。", "memory_layer": "factual", "source_uri": "sign://1",
             "actor": "alice", "occurred_at": "2026-11-19T00:00:00+08:00"},
        )
        self.assertEqual(status, 202, data)
        rows = self.composition["db"].query(
            "SELECT episode_id FROM memory_episodes WHERE source_uri='sign://1'"
        )
        self.assertTrue(rows, "episode 应已落袋")
        episode_id = rows[0]["episode_id"]
        sig = self.composition["db"].query(
            "SELECT signature, public_key FROM episode_signatures WHERE episode_id=?", (episode_id,)
        )
        self.assertTrue(sig, "受理事务内应完成签名")
        status, data = self.request(f"/v1/verify/{episode_id}")
        self.assertEqual(status, 200, data)
        self.assertTrue(data["signed"])
        self.assertTrue(data["valid"], "验签应通过")

    def test_verify_rejects_foreign_episode(self):
        status, _ = self.request("/v1/verify/ep_not_exists")
        self.assertEqual(status, 404)


class DelegatedCommitment(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.headers = {"Authorization": "Bearer " + self.api_key}
        self.agent_key = self.composition["keys"].create("t1", "d1", "worker", role="agent", owner_actor="alice")
        from metamemory_framework.security.keys import _hash

        self.agent_headers = {"Authorization": "Bearer " + self.agent_key}
        self.agent_hash = _hash(self.agent_key)

    def _declare(self, content):
        status, data = self.request("/v1/intents", {"content": content}, headers=self.agent_headers)
        return status, data

    def test_agent_candidate_without_mandate_stays_candidate(self):
        status, data = self._declare("候选承诺：无委托不生效")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["state"], "candidate")

    def test_mandate_escalates_agent_commit_with_budget_and_dedup(self):
        # 签发委托（can_commit, budget=1）
        status, mandate = self.request(
            "/v1/protocol",
            {"action": "mandate_grant", "body": {"target_credential": self.agent_hash, "can_commit": True,
                                                 "commit_budget": 1}},
            headers=self.headers,
        )
        self.assertEqual(status, 200, mandate)
        # agent 声明 → 候选升格 active（mandate 替代确认卡）
        status, data = self.request(
            "/v1/intents", {"content": "委托承诺：周五前交付设计稿"}, headers=self.agent_headers
        )
        self.assertEqual(status, 200, data)
        self.assertEqual(data["state"], "active")
        # 开放承诺注册表：同内容再声明 → 去重返回既有
        status, data = self.request(
            "/v1/intents", {"content": "委托承诺：周五前交付设计稿"}, headers=self.agent_headers
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("deduplicated"))
        # 预算扣减后：第二条新承诺 → 额度耗尽拒绝
        status, data = self.request("/v1/intents", {"content": "委托承诺：第二条不同承诺"}, headers=self.agent_headers)
        self.assertEqual(status, 429, data)
        self.assertEqual(data.get("reason_code") or data.get("detail", {}).get("reason_code"), "QUOTA_EXCEEDED")
        # 撤销委托 → agent 回到候选流
        status, _ = self.request(
            "/v1/protocol", {"action": "mandate_revoke", "body": {"mandate_id": mandate["mandate_id"]}},
            headers=self.headers,
        )
        self.assertEqual(status, 200)
        status, data = self.request("/v1/intents", {"content": "委托承诺：撤销后的声明"}, headers=self.agent_headers)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["state"], "candidate")


if __name__ == "__main__":
    unittest.main()
