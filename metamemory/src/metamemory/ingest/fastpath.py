"""快通道（I-012）：接入事务内同步直写原文层——零 LLM，<100ms 可检索（US-1）。

幂等合同（_06 API-001 / IDEM-4090）：source_uri 为幂等键——同 URI 同内容=重放
（返回原 episode）；同 URI 不同载荷=幂等冲突（显式失败，附原 episode_id，绝不静默
丢弃新内容）。
"""
from __future__ import annotations

import time

from metamemory_framework.container.signature import unified_method

from ..domain.models import MemoryEpisode
from ..domain.store import MemoryStore


@unified_method("ingest.fastpath_store", 1, "data")
def fastpath_store(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """受理即落袋：原文片段进情境容器，同事务幂等（source_uri + 内容指纹双校验）。"""
    store: MemoryStore = context.deps["store"]
    event = input["event"]
    existing_id = store.by_uri.get(event["source_uri"])
    if existing_id is not None:
        existing = store.episodes[existing_id]
        if existing.content_hash() != MemoryEpisode(
                episode_id="", tenant_id="", domain_id="",
                source_uri="", content=event["content"], actor="", occurred_at="").content_hash():
            # 同键不同载荷：幂等冲突（IDEM-4090）——新内容绝不静默丢弃
            evolution.fail("IDEM_CONFLICT", "同 source_uri 不同内容（幂等冲突，改 URI 或纠错既有条目）")
            output.update({"episode_id": existing_id, "stored": False, "replayed": False,
                           "conflict_with": existing_id})
            metrics.counter("fastpath.idem_conflict")
            return False
        output.update({"episode_id": existing_id, "stored": True, "replayed": True,
                       "content_hash": existing.content_hash()})
        return True
    started = time.perf_counter()
    episode = MemoryEpisode(
        episode_id=store.next_id("ep"), tenant_id=tenant.tenant_id,
        domain_id=tenant.domain_id, source_uri=event["source_uri"],
        content=event["content"], actor=event["actor"], occurred_at=event["occurred_at"],
        topics=event.get("topics") or [],
    )
    store.add_episode(episode)
    latency_ms = round((time.perf_counter() - started) * 1000, 3)  # 真实落袋时延（非估算）
    output.update({"episode_id": episode.episode_id, "stored": True, "replayed": False,
                   "content_hash": episode.content_hash(), "latency_ms": latency_ms})
    metrics.counter("fastpath.stored")
    metrics.mark("fastpath.latency_ms", latency_ms)
    return True
