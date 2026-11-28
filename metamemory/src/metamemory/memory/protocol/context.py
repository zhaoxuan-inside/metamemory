"""上下文装配（基底面）：六段调用的 deps 组装与模型出站绑定。

原先住在 api/app.py，但组合根 worker 与测试同样需要——依赖装配是基底职责，
应用壳只做传输适配（ADR-007）。composition dict 在 R2 换成 Kernel 前仍是接线形态。
"""

from __future__ import annotations

import json

from metamemory_framework.container.types import Context


def build_context(composition: dict, tenant) -> Context:
    return Context(
        deps={
            "store": composition["store"],
            "jobs": composition.get("jobs"),
            "data_dir": composition["object_store"].root.parent,
            "authz": composition["authz"],
            "engine": composition["engine"],
            "inference": composition["inference"],
            "call_cache": composition["call_cache"].scoped(tenant.tenant_id, composition["config"]["inference"]),
            "flows": composition["flows"],
            "audit": composition.get("audit"),
            "metering": composition.get("metering"),
            "confirm_signer": composition.get("confirm_signer"),
            "fts": composition.get("fts"),
            "vector_store": composition.get("vector_store"),
            "graph_store": composition.get("graph_store"),
            "read_policies": composition.get("read_policies"),
            "keys": composition.get("keys"),
            "kernel": composition,
        },
        config=composition.get("config", {}),
    )


class PolicyCallCache:
    """A cache hit is a protected model operation, never an authorization bypass."""

    def __init__(self, cache, context):
        self.cache, self.context = cache, context

    def input_hash(self, payload):
        return self.cache.input_hash(payload)

    def _allowed(self):
        provider = self.context.deps.get("inference")
        return bool(provider is not None and provider._allowed())

    def lookup(self, *args, **kwargs):
        return self.cache.lookup(*args, **kwargs) if self._allowed() else None

    def store(self, *args, **kwargs):
        if self._allowed():
            return self.cache.store(*args, **kwargs)
        return None


def bind_inference_scope(composition, context, tenant, provider=None):
    """Bind both provider and persistent cache to live identity and source policy."""
    from metamemory.memory.protocol.access import ScopedInference, principal

    who = principal(context, tenant)
    namespace = json.dumps(
        {k: who.get(k) for k in ("tenant_id", "domain_id", "actor", "owner_actor", "principal_kind", "credential_id")},
        sort_keys=True,
    )
    context.deps["inference"] = ScopedInference(
        provider if provider is not None else composition["inference"], context, tenant
    )
    scoped = composition["call_cache"].scoped(namespace, context.config["inference"])
    context.deps["call_cache"] = PolicyCallCache(scoped, context)
    return context
