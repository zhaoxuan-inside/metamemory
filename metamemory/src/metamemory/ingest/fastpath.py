"""快通道（I-012）：接入事务内同步直写原文层——零 LLM，<100ms 可检索（US-1）。

幂等合同（_06 API-001 / IDEM-4090）：source_uri 为幂等键——同 URI 同内容=重放
（返回原 episode）；同 URI 不同载荷=幂等冲突（显式失败，附原 episode_id，绝不静默
丢弃新内容）。
"""

from __future__ import annotations

import time

from metamemory_framework.container.signature import unified_method

from ..domain.models import MemoryEpisode
from ..domain.repository import transactional
from ..domain.store import MemoryStore


@unified_method("ingest.fastpath_store", 1, "data")
@transactional
def fastpath_store(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """受理即落袋：原文片段进情境容器，同事务幂等（source_uri + 内容指纹双校验）。"""
    store: MemoryStore = context.deps["store"]
    event = input.get("event")
    if not isinstance(event, dict) or any(
        not isinstance(event.get(k), str) or not event[k].strip()
        for k in ("source_uri", "content", "actor", "occurred_at")
    ):
        evolution.fail("VALID_FAILED", "事件字段必须为非空字符串")
        return False
    from ..protocol.access import principal

    who = principal(context, tenant)
    layer = event.get("memory_layer", "sensitive")
    if layer not in ("sensitive", "factual") or not who["owner_actor"]:
        evolution.fail("VALID_FAILED", "New sources require an owner and sensitive/factual classification")
        return False
    from datetime import datetime

    try:
        occurred = datetime.fromisoformat(event["occurred_at"])
        if occurred.utcoffset() is None:
            raise ValueError("timezone required")
    except ValueError:
        evolution.fail("VALID_FAILED", "occurred_at 必须是带时区的 ISO 时间")
        return False
    if not isinstance(event.get("topics", []), list) or any(not isinstance(v, str) for v in event.get("topics", [])):
        evolution.fail("VALID_FAILED", "topics 必须为字符串列表")
        return False
    existing = store.find_episode(tenant.tenant_id, tenant.domain_id, event["source_uri"])
    if existing is None and store.db.query(
        "SELECT 1 FROM memory_episodes WHERE tenant_id=? AND source_uri=?", (tenant.tenant_id, event["source_uri"])
    ):
        evolution.fail("IDEM_CONFLICT", "该来源已绑定其他数据域")
        return False
    existing_id = existing.episode_id if existing else None
    if existing is not None:
        if existing.owner_actor != who["owner_actor"]:
            evolution.fail("IDEM_CONFLICT", "Source already exists")
            return False
        if any(
            getattr(existing, name) != event[name] for name in ("content", "actor", "occurred_at")
        ) or existing.topics != event.get("topics", []):
            # 同键不同载荷：幂等冲突（IDEM-4090）——新内容绝不静默丢弃
            evolution.fail("IDEM_CONFLICT", "同 source_uri 不同内容（幂等冲突，改 URI 或纠错既有条目）")
            output.update({"episode_id": existing_id, "stored": False, "replayed": False, "conflict_with": existing_id})
            metrics.counter("fastpath.idem_conflict")
            return False
        output.update(
            {"episode_id": existing_id, "stored": True, "replayed": True, "content_hash": existing.content_hash()}
        )
        return True
    started = time.perf_counter()
    episode = MemoryEpisode(
        episode_id=store.next_id("ep"),
        tenant_id=tenant.tenant_id,
        domain_id=tenant.domain_id,
        source_uri=event["source_uri"],
        content=event["content"],
        actor=event["actor"],
        occurred_at=event["occurred_at"],
        topics=event.get("topics") or [],
        owner_actor=who["owner_actor"],
        memory_layer=layer,
    )
    store.add_episode(episode)
    from .dedupe import register as register_lsh

    register_lsh(store.db, tenant.tenant_id, episode.episode_id, event["content"])  # chg-012 R2 近重复指纹
    latency_ms = round((time.perf_counter() - started) * 1000, 3)  # 真实落袋时延（非估算）
    output.update(
        {
            "episode_id": episode.episode_id,
            "stored": True,
            "replayed": False,
            "content_hash": episode.content_hash(),
            "latency_ms": latency_ms,
        }
    )
    metrics.counter("fastpath.stored")
    metrics.mark("fastpath.latency_ms", latency_ms)
    return True
