"""持久任务队列、租约、恢复和实际通知总线。"""

from common import IntegrationCase

from metamemory_framework.engine.executor import GraphExecutor


class TestDispatch(IntegrationCase):
    def test_task_queue_claim_ack(self):
        queue = self.composition["queue"]
        ident = queue.enqueue("doc", {"path": "README.md"})
        claimed = queue.poll("doc", owner="first")
        self.assertEqual(claimed[0]["_id"], ident)
        self.assertEqual(queue.poll("doc", owner="second"), [])
        queue.ack(ident)
        self.assertEqual(queue.depth("doc"), 0)

    def test_journal_restores_real_recompute(self):
        engine = self.composition["engine"]
        tid = engine.submit(self.composition["flows"]["recompute"], tenant_id=self.tenant.tenant_id)
        restored = GraphExecutor(journal=self.composition["journal"], flow_provider=engine.flow_provider)
        ok, out = self.call(restored.run_flow, {"task_id": tid})
        self.assertTrue(ok, out)
        self.assertEqual(self.composition["journal"].load_task(tid)["status"], "succeeded")

    def test_active_lease_cannot_be_stolen_on_restore(self):
        engine = self.composition["engine"]
        journal = self.composition["journal"]
        tid = engine.submit(self.composition["flows"]["recompute"], tenant_id=self.tenant.tenant_id)
        self.assertTrue(journal.claim_task(tid, "other"))
        restored = GraphExecutor(journal=journal, flow_provider=engine.flow_provider)
        ok, _ = self.call(restored.run_flow, {"task_id": tid})
        self.assertFalse(ok)
        self.assertEqual(self.evolution.reason_code, "TASK_LEASED")

    def test_outbox_replay_delivers_to_real_bus(self):
        bus = self.composition["notify"]["bus"]
        outbox = self.composition["notify"]["outbox"]
        outbox.progress({"task_id": "README", "status": "accepted"})
        count = outbox.drain(bus.progress)
        self.assertEqual(count, 1)
        self.assertEqual(bus.recent("README")[0]["status"], "accepted")
        self.assertEqual(outbox.pending(), 0)

    def test_scheduler_enqueues_with_owning_identity(self):
        import hashlib

        worker = self.composition["worker"]
        key = self.composition["keys"].create(self.tenant.tenant_id, self.tenant.domain_id, self.tenant.actor)
        worker.schedules = [
            {
                "name": "consolidation",
                "pipeline": "consolidate",
                "interval_minutes": 60,
                "tenant_id": self.tenant.tenant_id,
                "domain_id": self.tenant.domain_id,
                "credential_id": hashlib.sha256(key.encode()).hexdigest(),
            }
        ]
        import time

        worker._run_due_schedules(time.time())
        tasks = self.composition["journal"].incomplete_tasks()
        self.assertEqual(len(tasks), 1)
        record = self.composition["journal"].load_task(tasks[0])
        self.assertEqual(record["params"]["_identity"]["domain_id"], self.tenant.domain_id)
        context, tenant = worker.context_factory(record)
        self.assertIs(context.deps["store"], self.store)
        self.assertEqual(tenant.domain_id, self.tenant.domain_id)

    def test_schedule_without_credential_does_not_invent_an_owner(self):
        import time

        worker = self.composition["worker"]
        worker.schedules = [
            {
                "name": "unsigned",
                "pipeline": "consolidate",
                "interval_minutes": 60,
                "tenant_id": self.tenant.tenant_id,
                "domain_id": self.tenant.domain_id,
            }
        ]
        worker._run_due_schedules(time.time())
        self.assertEqual(self.composition["journal"].incomplete_tasks(), [])

    def test_worker_stops_and_joins(self):
        worker = self.composition["worker"]
        worker.start()
        worker.stop()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
