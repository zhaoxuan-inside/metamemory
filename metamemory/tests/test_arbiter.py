"""T-011：VisionArbiter——粗筛/精裁/目的闸/唯一裁决入口（US-5/6/7）。"""

import unittest
from dataclasses import replace

from common import IntegrationCase, make_session

from metamemory.memory.protocol.arbiter import arbiter_decide, coarse_filter, fine_check, purpose_gate


def candidate(**kw):
    base = {
        "memory_id": "mem_1",
        "tenant_id": "t1",
        "domain_id": "d1",
        "visibility": "L2",
        "source_level": "S1",
        "confidence": 0.9,
    }
    base.update(kw)
    return base


class TestCoarseFilter(unittest.TestCase):
    def test_same_tenant_allowed(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        coarse_filter(
            {"candidates": [candidate()], "querier": {"tenant_id": "t1"}, "authz": ctx.deps["authz"]},
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(len(out["allowed"]), 1)

    def test_cross_tenant_l1_blocked(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        coarse_filter(
            {"candidates": [candidate(tenant_id="t2")], "querier": {"tenant_id": "t1"}, "authz": ctx.deps["authz"]},
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(out["denials"][0]["reason"], "TENANT_SCOPE")

    def test_cross_tenant_published_l4_allowed(self):
        """network/public 面：已发布开放条目可达；self 面不混入（ADR 15 三重面）。"""
        ctx, tenant, m, evo = make_session()
        out = {}
        coarse_filter(
            {
                "candidates": [candidate(tenant_id="t2", visibility="L4", published=True)],
                "querier": {"tenant_id": "t1"},
                "authz": ctx.deps["authz"],
                "scope": "network",
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(len(out["allowed"]), 1)
        # self 面（默认）：跨租户公共条目不可达
        out2 = {}
        coarse_filter(
            {
                "candidates": [candidate(tenant_id="t2", visibility="L4", published=True)],
                "querier": {"tenant_id": "t1"},
                "authz": ctx.deps["authz"],
            },
            out2,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(out2["denials"][0]["reason"], "TENANT_SCOPE")

    def test_public_scope_only_published(self):
        """public 面：仅已发布条目（本租户未发布条目也不入公共面）。"""
        ctx, tenant, m, evo = make_session()
        out = {}
        coarse_filter(
            {
                "candidates": [
                    candidate(memory_id="mem_own"),  # 本租户未发布
                    candidate(memory_id="mem_pub", tenant_id="t2", visibility="L5", published=True),
                ],
                "querier": {"tenant_id": "t1"},
                "authz": ctx.deps["authz"],
                "scope": "public",
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual({c["memory_id"] for c in out["allowed"]}, {"mem_pub"})

    def test_authz_bridges_cross_tenant(self):
        ctx, tenant, m, evo = make_session()
        ctx.deps["authz"].grant(
            grantee="t1:alice", object_ref="mem_9", level="L2", purpose="assist", tenant_id="t2", domain_id="d2"
        )
        out = {}
        coarse_filter(
            {
                "candidates": [candidate(tenant_id="t2", domain_id="d2", memory_id="mem_9")],
                "querier": {"tenant_id": "t1", "actor": "alice"},
                "declared_purpose": "assist",
                "authz": ctx.deps["authz"],
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(len(out["allowed"]), 1)


class TestFineCheck(unittest.TestCase):
    def test_l1_stays_in_domain(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        fine_check(
            {
                "candidates": [candidate(visibility="L1", domain_id="d_other")],
                "querier": {"tenant_id": "t1", "domain_id": "d1"},
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(out["denials"][0]["reason"], "L1_DOMAIN_ONLY")

    def test_injected_suspect_forced_l1(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        result = fine_check(
            {
                "candidates": [candidate(visibility="L4", injected_suspect=True)],
                "querier": {"tenant_id": "t1", "domain_id": "d1"},
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertTrue(result)
        self.assertEqual(out["allowed"][0]["visibility"], "L1")  # 注入疑产物禁止自动升档

    def test_revoked_denied(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        fine_check(
            {"candidates": [candidate(revoked=True)], "querier": {"tenant_id": "t1", "domain_id": "d1"}},
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(out["denials"][0]["reason"], "AUTHZ_REVOKED")


class TestPurposeGate(unittest.TestCase):
    def test_l4_requires_purpose(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        purpose_gate({"candidates": [candidate(visibility="L4")], "declared_purpose": None}, out, ctx, tenant, m, evo)
        self.assertEqual(out["denials"][0]["reason"], "PURPOSE_REQUIRED")

    def test_purpose_mismatch_blocked(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        purpose_gate(
            {
                "candidates": [candidate(visibility="L4", published_purposes=["job_matching"])],
                "declared_purpose": "ad_marketing",
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(out["denials"][0]["reason"], "PURPOSE_MISMATCH")

    def test_purpose_match_allowed(self):
        ctx, tenant, m, evo = make_session()
        out = {}
        purpose_gate(
            {
                "candidates": [candidate(visibility="L4", published_purposes=["job_matching"])],
                "declared_purpose": "job_matching",
            },
            out,
            ctx,
            tenant,
            m,
            evo,
        )
        self.assertEqual(len(out["allowed"]), 1)


class TestArbiterDecide(IntegrationCase):
    def test_end_to_end_three_stages(self):
        from metamemory.memory.protocol.layers import layer_profile_create, layer_profile_set

        entry = self.seed_entry()
        self.store.set_entry_visibility(replace(entry, visibility="L2"))
        profiles = []
        for text in ("MetaMemory public profile", "MetaMemory stale-purpose projection"):
            ok, draft = self.call(layer_profile_create, {"content": text, "source_ids": []})
            self.assertTrue(ok, draft)
            ok, published = self.call(
                layer_profile_set,
                {
                    "memory_id": draft["memory_id"],
                    "enabled": True,
                    "audience": "public",
                    "expected_revision": draft["revision"],
                },
            )
            self.assertTrue(ok, published)
            profiles.append(published["memory_id"])
        candidates = [
            candidate(memory_id=entry.entry_id, visibility="L2"),
            candidate(memory_id=profiles[0], visibility="L5", published=True, published_purposes=["search"]),
            # A stale candidate projection must fail the purpose stage even if its persisted record is readable.
            candidate(memory_id=profiles[1], visibility="L5", published=True, published_purposes=["other-purpose"]),
        ]
        out = {}
        ok = arbiter_decide(
            {
                "candidates": candidates,
                "querier": {"tenant_id": "t1", "domain_id": "d1", "actor": "alice"},
                "authz": self.context.deps["authz"],
                "declared_purpose": "search",
                "scope": "network",
            },
            out,
            self.context,
            self.tenant,
            self.metrics,
            self.evolution,
        )
        self.assertTrue(ok)
        self.assertEqual({c["memory_id"] for c in out["allowed"]}, {entry.entry_id, profiles[0]})
        self.assertTrue(any(d["reason"] == "PURPOSE_MISMATCH" for d in out["denials"]))
        self.assertTrue(out["audit_ref"])
        self.assertTrue(self.composition["audit"].verify()["ok"])


if __name__ == "__main__":
    unittest.main()
