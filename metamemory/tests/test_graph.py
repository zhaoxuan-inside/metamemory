"""真实核心流程的失败、循环、租约与图校验。"""

from copy import deepcopy

from common import IntegrationCase

from metamemory_framework.engine.graph import Edge, Node, Pipeline, validate_graph


class TestGraph(IntegrationCase):
    def test_core_graphs_validate(self):
        for pipeline in self.composition["flows"].values():
            ok, out = self.call(validate_graph, {"pipeline": pipeline})
            self.assertTrue(ok, out)

    def test_missing_reference_rejected(self):
        flow = deepcopy(self.composition["flows"]["ingest"])
        flow.nodes[flow.entry].edges.append(Edge("absent"))
        ok, _ = self.call(validate_graph, {"pipeline": flow})
        self.assertFalse(ok)

    def test_default_cannot_hide_failure(self):
        flow = deepcopy(self.composition["flows"]["ingest"])
        flow.nodes["route"].edges[-1].to_node = "done"
        ok, _ = self.call(validate_graph, {"pipeline": flow})
        self.assertFalse(ok)

    def test_no_gateway_task_fails_before_organize(self):
        self.context.config["processing"]["mode"] = "model"
        ok, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        self.assertTrue(ok)
        ok, out = self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})
        self.assertFalse(ok)
        self.assertEqual(out["task_status"], "failed")
        self.assertNotIn("organize", out["outputs"])
        self.assertEqual(self.store.entries, {})
        self.assertEqual(len(self.store.episodes), 1)

    def test_real_recompute_loop_completes_empty_queue(self):
        engine = self.composition["engine"]
        tid = engine.submit(self.composition["flows"]["recompute"], tenant_id=self.tenant.tenant_id)
        ok, out = self.call(engine.run_flow, {"task_id": tid})
        self.assertTrue(ok, out)
        self.assertEqual(out["outputs"]["loop"]["iterations"], 1)
        self.assertTrue(out["outputs"]["loop"]["body_output"]["done"])

    def test_loop_limit_fails_with_real_normalizer(self):
        flow = Pipeline(
            "bounded",
            1,
            "loop",
            {
                "loop": Node(
                    "loop",
                    "loop",
                    config={"body": ["ingest.normalize_event"], "until": {"==": [1, 2]}, "max_iterations": 2},
                    edges=[Edge("done")],
                ),
                "done": Node("done", "step", node_class="terminal"),
            },
            deadline_seconds=10,
        )
        tid = self.composition["engine"].submit(flow, {"event": self.document_event()})
        ok, out = self.call(self.composition["engine"].run_flow, {"task_id": tid})
        self.assertFalse(ok)
        self.assertNotIn("done", out["outputs"])

    def test_task_ids_survive_engine_recreation(self):
        from metamemory_framework.engine.executor import GraphExecutor

        first = self.composition["engine"].submit(self.composition["flows"]["recompute"])
        other = GraphExecutor(
            journal=self.composition["journal"], flow_provider=self.composition["engine"].flow_provider
        )
        second = other.submit(self.composition["flows"]["recompute"])
        self.assertNotEqual(first, second)
