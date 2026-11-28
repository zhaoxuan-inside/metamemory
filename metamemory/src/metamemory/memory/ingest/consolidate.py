"""巩固管道（consolidate 流程，互补学习系统 CLS 的慢速归纳侧）。

- strength_refresh：强度衰减重算 f(重复,检索,情感)×e^(-λ·Δt)（Δt 锚点=last_recall_at，检索命中已重置）；
- compress_fold：折叠/留原文积压盘点（grep 捞回通道的存储完备率信号，R3 双指标）；
- pattern_induce：S4 模式原子归纳——巩固收益门（R1）：复用频次 ≥ 阈值才固化；
- graph_cleanup：孤悬边清理（硬遗忘/血缘重算后的图完整性）。
定时驱动（full 档 schedules 表 cron；lite 由 API/控制台手动触发）。
"""

from __future__ import annotations

import json
import math
import time

from metamemory_framework.container.policy import ContractViolation, DependencyError, Undecidable
from metamemory_framework.container.signature import unified_method
from metamemory_framework.container.types import Evolution

from ...config import config_section
from ..domain.models import AssociationEdge, MemoryEntry
from .extract import verify_entailment


def _find_or_create_pattern(store, subject: str, predicate: str, tenant_id: str, domain_id: str) -> MemoryEntry | None:
    for entry in store.entries.values():
        if (
            entry.entry_type == "pattern"
            and entry.subject == subject
            and entry.predicate == predicate
            and entry.tenant_id == tenant_id
            and entry.domain_id == domain_id
        ):
            matched: MemoryEntry | None = entry
            return matched
    return None


@unified_method("consolidate.strength_refresh", 1, "data")
def strength_refresh(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """强度衰减：按日指数衰减，检索命中（last_recall_at）即再巩固锚点。"""
    store = context.deps["store"]
    now = time.time()
    refreshed = 0
    for entry in store.entries.values():
        if entry.tenant_id != tenant.tenant_id:
            continue
        anchor = entry.last_recall_at or entry.learned_at
        days = max(0.0, (now - anchor) / 86400.0)
        new_strength = round(math.exp(-config_section(context, "memory")["strength_decay_per_day"] * days), 4)
        if entry.gray_forgotten:
            new_strength = 0.0  # 灰色遗忘恒零（可恢复）
        if abs(new_strength - entry.strength) > 1e-4:
            entry.strength = new_strength
            persist = getattr(store, "set_entry_strength", None)
            if persist is not None:
                persist(entry)
            refreshed += 1
    output["refreshed"] = refreshed
    metrics.counter("consolidate.strength_refreshed", refreshed)
    return True


@unified_method("consolidate.compress_fold", 1, "data")
def compress_fold(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """折叠积压盘点：fold/keep_raw 路由的内容只在原文层——grep 捞回通道的完备率信号。"""
    store = context.deps["store"]
    observations = []
    db = getattr(store, "db", None)
    if db is not None:
        rows = db.query(
            (
                "SELECT tasks.params, task_steps.output FROM task_steps JOIN tasks ON "
                "tasks.id=task_steps.task_id WHERE tasks.tenant_id=? AND task_steps.output IS NOT NULL"
            ),
            (tenant.tenant_id,),
        )
        for row in rows:
            observations.append((json.loads(row["params"]), json.loads(row["output"])))
    else:
        engine = context.deps.get("engine")
        for task in engine.tasks.values() if engine else []:
            for result in task.get("outputs", {}).values():
                observations.append((task.get("params", {}), result))
    folded = [
        (params.get("episode_id"), route["quote"])
        for params, result in observations
        for route in result.get("routes", [])
        if route.get("route") in ("fold", "keep_raw") and route.get("quote")
    ]
    covered = sum(
        episode_id in store.episodes and quote in store.episodes[episode_id].content for episode_id, quote in folded
    )
    completeness = round(covered / len(folded), 4) if folded else None
    output.update({"fold_routed": len(folded), "covered_in_raw": covered, "storage_completeness": completeness})
    metrics.gauge("consolidate.fold_observations", len(folded))
    if completeness is not None:
        metrics.gauge("consolidate.fold_completeness", completeness)

    return True


def derive_pattern(sources, context, tenant, metrics) -> tuple[str, float]:
    """真实网关归纳，并对全部源事实做 NLI；不生成模板事实，不伪造泛化收益。"""
    provider = context.deps.get("inference")
    if provider is None:
        raise DependencyError("pattern_provider_missing")
    from ..protocol.access import is_owner

    if any(
        e.memory_layer != "factual" or not is_owner(context, tenant, e) or e.stale or e.gray_forgotten or e.valid_to
        for e in sources
    ):
        raise DependencyError("pattern_sources_not_authorized")
    context.session["model_record_ids"] = [e.entry_id for e in sources]
    records = [{"id": entry.entry_id, "text": entry.object_value} for entry in sources]
    prompt = (
        "仅根据给定记忆归纳一条可被这些来源共同支持的具体结论，不推断未出现的偏好或规律。"
        '没有共同结论则返回 null。否则返回 JSON {"text": "结论", "source_ids": ["所有所用来源id"]}。'
        "\n来源：" + json.dumps(records, ensure_ascii=False)
    )
    cache = context.deps.get("call_cache")
    key = cache.input_hash(prompt) if cache else None
    version = config_section(context, "inference")["prompt_version"]
    parsed = cache.lookup("consolidate.pattern_induce", key, version) if cache else None
    if parsed is None:
        response = provider.complete({"task": "pattern", "prompt": prompt})
        ledger = context.deps.get("metering")
        if ledger is not None:
            ledger.record(
                tenant.tenant_id, "llm.tokens", response.get("tokens", 0), source="consolidate.pattern_induce"
            )
        try:
            parsed = json.loads(response.get("text") or "null")
        except (json.JSONDecodeError, TypeError) as exc:
            raise ContractViolation("pattern_invalid_json") from exc
        if parsed is None:
            raise Undecidable("PATTERN_NO_SUPPORTED_CONCLUSION")
    if (
        not isinstance(parsed, dict)
        or not isinstance(parsed.get("text"), str)
        or not parsed["text"].strip()
        or not isinstance(parsed.get("source_ids"), list)
        or set(parsed["source_ids"]) != {entry.entry_id for entry in sources}
    ):
        raise ContractViolation("pattern_invalid_sources")
    verdict: dict = {}
    verify_entailment(
        {"atom_text": parsed["text"], "span_text": "\n".join(e.object_value for e in sources)},
        verdict,
        context,
        tenant,
        metrics,
        Evolution(),
    )
    if verdict["verdict"] != "entail":
        raise Undecidable("PATTERN_NOT_ENTAILED")
    if cache is not None:
        cache.store("consolidate.pattern_induce", key, version, parsed)
    confidence = min([verdict["confidence"], *[e.confidence for e in sources]])
    # chg-013 R3 漂移治理：委托行为（episode actor != owner）的证据按配置权重降权
    try:
        delegated = any(
            (context.deps["store"].episodes.get(e.anchor_episode or "").actor or "") != e.owner_actor
            for e in sources
            if e.anchor_episode
        )
        if delegated:
            factor = float(config_section(context, "governance").get("delegated_weight", 0.5))
            confidence = round(confidence * factor, 4)
            metrics.counter("consolidate.delegated_weighted")
    except (KeyError, AttributeError):
        pass  # 锚点缺失=无法判定委托性，按本人证据处理（宁缺毋滥的反面是少降权，可接受）
    return parsed["text"], confidence * config_section(context, "memory")["pattern_confidence_factor"]


@unified_method("consolidate.pattern_induce", 1, "orchestration")
def pattern_induce(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """跨独立情境的具体结论归纳：真实模型、引文来源与忠实性校验后落库。"""
    store = context.deps["store"]
    from ...config import processing_mode

    if processing_mode(context.config) == "nlp":
        output.update(induced=0, refreshed=0, reason="model_based_induction_disabled_in_nlp_mode")
        return True
    cfg = config_section(context, "memory")
    groups: dict[tuple[str, str, str], list[MemoryEntry]] = {}
    from ..protocol.access import is_owner

    for entry in store.entries.values():
        if (
            not is_owner(context, tenant, entry)
            or entry.memory_layer != "factual"
            or entry.tenant_id != tenant.tenant_id
            or entry.entry_type in ("pattern", "intent")
            or entry.gray_forgotten
            or entry.valid_to
            or entry.stale
            or entry.conflict_pending
            or entry.injected_suspect
            or entry.confidence < cfg["low_confidence_floor"]
        ):
            continue
        groups.setdefault((entry.domain_id, entry.subject, entry.predicate), []).append(entry)
    induced, refreshed = 0, 0
    for (domain_id, subject, predicate), sources in groups.items():
        contexts = {e.anchor_episode for e in sources if e.anchor_episode}
        if len(sources) < cfg["pattern_min_sources"] or len(contexts) < cfg["pattern_min_contexts"]:
            continue
        text, confidence = derive_pattern(sources, context, tenant, metrics)
        pattern = _find_or_create_pattern(store, subject, predicate, tenant.tenant_id, domain_id)
        if pattern is None:
            first = sources[0]
            pattern = MemoryEntry(
                entry_id=store.next_id("mem"),
                tenant_id=tenant.tenant_id,
                domain_id=domain_id,
                subject=subject,
                predicate=predicate,
                object_value=text,
                entry_type="pattern",
                valid_from=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                anchor_episode=first.anchor_episode,
                anchor_span=first.anchor_span,
                source_level="S4",
                confidence=confidence,
                visibility="L1",
            )
            induced += 1
        else:
            pattern.object_value, pattern.confidence = text, confidence
            refreshed += 1
        store.add_entry(pattern)
        for source in sources:
            if any(
                e.src_id == pattern.entry_id and e.dst_id == source.entry_id and e.edge_type == "derived"
                for e in store.edges
            ):
                continue
            store.add_edge(
                AssociationEdge(
                    edge_id=store.next_id("edge"),
                    edge_type="derived",
                    src_id=pattern.entry_id,
                    dst_id=source.entry_id,
                    evidence={"rule": "model_and_nli", "contexts": len(contexts)},
                )
            )
        fts = context.deps.get("fts")
        if fts is not None:
            fts.index("entries", pattern.entry_id, pattern.object_value)
    output.update({"induced": induced, "refreshed": refreshed})
    metrics.counter("consolidate.pattern_induced", induced)
    return True


@unified_method("consolidate.graph_cleanup", 1, "data")
def graph_cleanup(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """图完整性：孤悬边清理（端点已被硬遗忘的边；无依据不建边的反面——依据已亡则边不存）。"""
    store = context.deps["store"]
    orphan_ids = [
        edge.edge_id
        for edge in store.edges
        if edge.src_id not in store.entries
        and edge.src_id not in store.entities
        or edge.dst_id not in store.entries
        and edge.dst_id not in store.entities
    ]
    if orphan_ids and hasattr(store, "db"):
        store.db.execute(
            f"DELETE FROM association_edges WHERE edge_id IN ({','.join('?' for _ in orphan_ids)})", orphan_ids
        )
    output["removed_orphan_edges"] = len(orphan_ids)
    metrics.counter("consolidate.orphan_edges_removed", len(orphan_ids))
    return True
