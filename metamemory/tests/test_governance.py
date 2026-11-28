"""写侧治理测试使用真实仓储、签名器、审计和计量。"""

from common import IntegrationCase

from metamemory.memory.protocol import governance


class TestGovernance(IntegrationCase):
    def test_correct_supersedes_without_erasing_history(self):
        old = self.seed_entry()
        ok, result = self.call(governance.manage_correct, {"memory_id": old.entry_id, "correction": "MetaMemory"})
        self.assertTrue(ok)
        self.assertEqual(self.store.entries[result["memory_id"]].supersedes, old.entry_id)
        self.assertIsNotNone(self.store.entries[old.entry_id].valid_to)
        self.assertTrue(self.composition["audit"].verify()["ok"])

    def test_visibility_requires_valid_confirmation_after_restart(self):
        from metamemory.memory.protocol.governance import ConfirmationSigner

        entry = self.seed_entry()
        payload = {"memory_id": entry.entry_id, "target_level": "L3"}
        _, pending = self.call(governance.manage_visibility, payload)
        self.composition["confirm_signer"] = ConfirmationSigner(self.composition["db"])
        self.context.deps["confirm_signer"] = self.composition["confirm_signer"]
        ok, out = self.call(governance.manage_visibility, {**payload, "confirm_token": pending["confirm_token"]})
        self.assertTrue(ok)
        self.assertEqual(out["target_level"], "L3")

    def test_forget_removes_real_index_and_survives_reopen(self):
        entry = self.seed_entry()
        for mode in ("gray", "restore", "hard"):
            ok, _ = self.call(governance.manage_forget, {"memory_id": entry.entry_id, "mode": mode})
            self.assertTrue(ok)
        self.assertNotIn(entry.entry_id, self.store.entries)
        self.assertEqual(self.composition["fts"].search("entries", "MetaMemory", 10), [])
        self.assertTrue(self.composition["audit"].verify()["ok"])

    def test_unrecomputed_stale_cannot_be_cleared(self):
        entry = self.seed_entry()
        entry.stale = True
        self.store.set_entry_stale(entry)
        ok, result = self.call(governance.recompute_clear_stale, {})
        self.assertFalse(ok)
        self.assertIn(entry.entry_id, result["remaining"])
        self.assertTrue(entry.stale)

    def test_authorization_grant_revoke_is_persisted(self):
        import hashlib

        from api.app import build_context
        from metamemory.memory.protocol.access import may_read
        from metamemory.memory.protocol.layers import layer_sensitive_grant, layer_sensitive_revoke
        from metamemory_framework.container.types import TenantCtx

        entry = self.seed_entry()
        key = self.composition["keys"].create("t1", "d1", "alice-agent", role="agent", owner_actor="alice")
        kid = hashlib.sha256(key.encode()).hexdigest()
        ok, granted = self.call(
            layer_sensitive_grant,
            {
                "memory_id": entry.entry_id,
                "key_id": kid,
                "purpose": "search",
                "ttl_seconds": 60,
            },
        )
        self.assertTrue(ok, granted)
        tenant = TenantCtx(tenant_id="t1", domain_id="d1", actor="alice-agent", trace_id="3" * 32)
        context = build_context(self.composition, tenant)
        context.session.update(self.composition["keys"].authenticate(key))
        self.assertTrue(may_read(context, tenant, entry.entry_id, "search"))
        self.assertFalse(may_read(context, tenant, entry.entry_id, "agent-context"))
        ok, revoked = self.call(layer_sensitive_revoke, {"authorization_id": granted["authorization_id"]})
        self.assertTrue(ok, revoked)
        self.assertFalse(may_read(context, tenant, entry.entry_id, "search"))
        row = self.store.db.query(
            "SELECT status FROM sensitive_permissions WHERE authorization_id=?", (granted["authorization_id"],)
        )[0]
        self.assertEqual(row["status"], "revoked")
