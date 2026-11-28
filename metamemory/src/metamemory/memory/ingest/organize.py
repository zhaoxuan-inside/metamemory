"""组织（I-022）：双时态落库 + 确定性建边（时序/情境/替代）——无依据不建边。"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC

from metamemory_framework.container.signature import unified_method

from ...config import config_section
from ...signals import find_pii_spans, mask_spans
from ..domain.models import AssociationEdge, MemoryEntry
from ..domain.store import MemoryStore


@unified_method("ingest.organize_links", 1, "orchestration")
def organize_links(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-022：提取路由原子落库；同实体同谓词：NLI 矛盾=真矛盾挂人裁（GOV-4230），
    其余=时间演进 supersedes（窗口内）；情境/时序确定性建边。"""
    store: MemoryStore = context.deps["store"]
    occurred_at = (input.get("normalized") or {}).get("occurred_at", "")
    entry_ids: list[str] = []
    for route in input.get("routes") or []:
        if route.get("route") != "extract":
            continue
        entry = _to_entry(store, route, input, tenant, occurred_at, config_section(context, "memory")["pii_mask_mode"])
        if entry.entry_id in store.entries:
            entry_ids.append(entry.entry_id)
            continue
        existing = store.find_entries(
            subject=entry.subject, predicate=entry.predicate, tenant_id=tenant.tenant_id, domain_id=tenant.domain_id
        )
        episode = store.episodes.get(input.get("episode_id", ""))
        active = [
            e
            for e in existing
            if e.entry_id != entry.entry_id
            and _supersede_allowed(e, context)
            and not e.conflict_pending
            and episode is not None
            and e.owner_actor == episode.owner_actor
            and e.memory_layer == "factual"
            and episode.memory_layer == "factual"
            and not e.gray_forgotten
            and not e.stale
        ]
        newest = _newest(active) if active else None
        if newest is not None:
            context.session["model_record_ids"] = [newest.entry_id]
            verdict = _judge_relation(context, tenant, metrics, newest.object_value, entry.object_value)
            if verdict == "undecidable":
                # ADR-003 abstain 一等：判不了时间演进还是矛盾 → 禁默认 supersedes，挂人裁
                _pend_conflict(context, tenant, metrics, store, entry, newest, "abstain_judge_unavailable")
                entry_ids.append(entry.entry_id)
                continue
            if verdict == "contradict":
                # 真矛盾（同实体同谓词且非时间演进）：双方并存，新原子挂起待人裁
                # （挂起期不参与 L4/简报/撮合——EARS 边界场景；纠错/人裁后解除）
                _pend_conflict(context, tenant, metrics, store, entry, newest, "nli_judge")
                entry_ids.append(entry.entry_id)
                continue
            if verdict == "entail" and _similar(newest.object_value, entry.object_value):
                # chg-012 R2 五处置之 merge：同事实复述 → 不建新条目：
                # 强度叠加 + 锚点增厚（新原子证据并入既有条目）——去重的资产级形态
                _merge_atom(context, tenant, metrics, store, newest, entry, input)
                entry_ids.append(newest.entry_id)
                continue
            store.supersede(newest, entry)  # neutral=时间演进：窗口内关闭旧原子；entail 但不相似=演进
        else:
            context.session.pop("model_record_ids", None)
            store.add_entry(entry)
        entry_ids.append(entry.entry_id)
    context.session.pop("model_record_ids", None)
    _link_episode(store, input.get("episode_id", ""), context)
    output["entry_ids"] = entry_ids
    metrics.counter("organize.entries", len(entry_ids))
    return True


def _similar(a: str, b: str, threshold: float = 0.6) -> bool:
    """字符二元组 Jaccard 相似（纯算法；NLI 已判 entail，这里过滤"蕴含但主题不同"）。"""

    def grams(text):
        value = "".join(text.lower().split())
        return {value[i : i + 2] for i in range(max(0, len(value) - 1))}

    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return False
    return len(ga & gb) / len(ga | gb) >= threshold


def _merge_atom(context, tenant, metrics, store, newest, incoming, input) -> None:
    """合并处置：强度叠加+置信微升+锚点增厚（organize 注解记 extra_anchors）；新原子不落库。"""
    newest.strength = min(9.0, (newest.strength or 1.0) + 0.5)
    newest.confidence = min(1.0, (newest.confidence or 1.0) + 0.05)
    store.add_entry(newest)  # upsert：强度/置信更新
    episode_id = input.get("episode_id", "")
    payload = {
        "predicate_tier": _predicate_tier(context, newest.predicate),
        "extra_anchors": [{"episode_id": episode_id, "object_value": incoming.object_value[:400]}],
    }
    store.db.execute(
        "INSERT INTO entry_annotations(entry_id,method,payload,created_at) VALUES(?,'organize',?,?) "
        "ON CONFLICT(entry_id) DO UPDATE SET payload=excluded.payload",
        (newest.entry_id, json.dumps(payload, ensure_ascii=False), newest.valid_from),
    )
    metrics.counter("organize.merged")
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(tenant.actor, "organize.merge", newest.entry_id,
                     tenant_id=tenant.tenant_id, detail={"merged_object": incoming.object_value[:200]})


def _predicate_tier(context, predicate: str) -> str:
    ontology = config_section(context, "memory").get("predicate_ontology") or []
    return "controlled" if predicate in ontology else "free"


def _judge_relation(context, tenant, metrics, old_text: str, new_text: str) -> str:
    """同实体同谓词关系判定：NLI 裁判 → "entail"|"neutral"|"contradict"|"undecidable"。

    网关缺席/裁判输出不可解析 = undecidable（ADR-003 abstain 一等：禁默认 supersedes
    掩盖矛盾，也禁默认放行时间演进——挂人裁是唯一合法出路）。
    """
    provider = context.deps.get("inference")
    if provider is None:
        return "undecidable"  # 无推理网关：显式 abstain（原文层快通道仍保底）
    from .extract import _build_nli_prompt, _parse_verdict

    cache = context.deps.get("call_cache")
    prompt = _build_nli_prompt(new_text, old_text)
    verdict = None
    if cache is not None:
        input_hash = cache.input_hash(prompt)
        cached = cache.lookup("organize.conflict_judge", input_hash, "v1")
        if cached is not None:
            verdict = cached
            metrics.counter("llm_cache_hit")
    if verdict is None:
        response = provider.complete({"task": "nli", "prompt": prompt})
        ledger = context.deps.get("metering")
        if ledger is not None and response.get("tokens"):
            ledger.record(tenant.tenant_id, "llm.tokens", response["tokens"], source="organize.conflict_judge")
        verdict = _parse_verdict(response.get("text"))
        if verdict is None:
            metrics.counter("conflict_judge_unparseable")
            return "undecidable"  # 裁判输出不可解析：不静默落置
        if cache is not None:
            cache.store("organize.conflict_judge", cache.input_hash(prompt), "v1", verdict)
    judged: str = verdict["verdict"]
    return judged


def _pend_conflict(context, tenant, metrics, store, entry, against, rule: str) -> None:
    """真矛盾/判不了：双方并存 + 新原子挂起 + conflict_queue 挂人裁 + 审计留痕。"""
    entry.conflict_pending = True
    store.add_entry(entry)
    db = getattr(store, "db", None)  # 持久仓储落 conflict_queue；内存仓储（单测）只标记
    if db is not None:
        db.execute(
            (
                "INSERT INTO conflict_queue(tenant_id, src_entry, dst_entry, detected_rule, verdict, "
                "status, created_at) VALUES(?,?,?,?,?,?,?)"
            ),
            (
                tenant.tenant_id,
                entry.entry_id,
                against.entry_id,
                rule,
                "contradiction" if rule == "nli_judge" else "undecidable",
                "pending",
                _now_iso(),
            ),
        )
    audit = context.deps.get("audit") if context is not None else None
    if audit is not None:
        audit.append(
            tenant.actor if tenant is not None else "system",
            "conflict.detected",
            entry.entry_id,
            tenant_id=getattr(tenant, "tenant_id", None),
            detail={"against": against.entry_id, "rule": rule},
        )
    metrics.counter("organize.conflict_pending")


def _now_iso() -> str:
    from datetime import datetime

    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def _to_entry(
    store: MemoryStore, route: dict, input: dict, tenant, occurred_at: str, mask_mode: str = "redact"
) -> MemoryEntry:
    suspect = bool(route.get("suspect"))
    confidence = min(route["confidence"], 0.3 if suspect else 1.0)
    object_value = route["text"]
    if route.get("pii"):
        # v1.1 §4 动作链 pii 落盘（仅 extract 派生条目）：等长掩码保 span 位——
        # 锚定坐标仍指 episode 原文（授权读取走原文层），条目面不携带明文 PII。
        # verbatim 层（NLP 路径 S1）不掩码：条目=原文片段是 verbatim_only 契约本身。
        object_value = mask_spans(object_value, find_pii_spans(object_value), mask_mode)
    return MemoryEntry(
        entry_id="mem_"
        + hashlib.sha256(
            f"{input.get('episode_id')}:{route['subject']}:{route['predicate']}:{route['span']}".encode()
        ).hexdigest(),
        tenant_id=tenant.tenant_id,
        domain_id=tenant.domain_id,
        subject=route["subject"],
        predicate=route["predicate"],
        object_value=object_value,
        entry_type=route["entry_type"],
        valid_from=occurred_at,
        anchor_episode=input.get("episode_id", ""),
        anchor_span=tuple(route["span"]),
        source_level="S3" if suspect else "S2",
        confidence=confidence,
        visibility="L1" if suspect else "L2",
        injected_suspect=suspect,
    )


def _supersede_allowed(old: MemoryEntry, context=None) -> bool:
    """再巩固窗口：supersedes 重写仅在窗口内行使；窗口外并存（走派生门禁）。"""
    if old.last_recall_at is None:
        return True  # 从未被唤起的旧原子：写侧直接关闭（时间演进型）
    import time

    within_window: bool = (
        time.time() - old.last_recall_at <= config_section(context, "memory")["reconsolidation_window_hours"] * 3600
    )
    return within_window


def _newest(entries: list[MemoryEntry]) -> MemoryEntry:
    return max(entries, key=lambda e: e.learned_at)


def _link_episode(store: MemoryStore, episode_id: str, context=None) -> None:
    """情境边（同 episode 成员互连）+ 时序边（权重 exp(-Δt/σ)，确定性）。"""
    entries = store.entries_of(episode_id)
    for index, entry in enumerate(entries):
        for peer in entries[index + 1 :]:
            store.add_edge(
                AssociationEdge(
                    edge_id=store.next_id("edge"),
                    edge_type="contextual",
                    src_id=entry.entry_id,
                    dst_id=peer.entry_id,
                    evidence={"episode": episode_id},
                )
            )
            gap = abs(entry.learned_at - peer.learned_at)
            store.add_edge(
                AssociationEdge(
                    edge_id=store.next_id("edge"),
                    edge_type="temporal",
                    src_id=entry.entry_id,
                    dst_id=peer.entry_id,
                    weight=round(math.exp(-gap / config_section(context, "memory")["temporal_sigma_seconds"]), 4),
                    evidence={"sigma_seconds": config_section(context, "memory")["temporal_sigma_seconds"]},
                )
            )
