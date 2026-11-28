"""接收管道步骤族 I：归一/切分/门禁/查重/选取（I-013~I-017）。

硬约束落地：pre_gate 输出携带 confidence 软信号（可被下游推翻回写；安全/PII 门
fail-closed 只能收紧）；segment 为写侧第一决策（span 保底可逆，约束 13/ADR 18）。
"""

from __future__ import annotations

import hashlib
import re

from metamemory_framework.container.signature import unified_method

from ...config import config_section
from ...signals import DecisionRule, DecisionTable, KeywordSignal, KeywordSpec
from ..domain.models import Segment
from ..domain.store import MemoryStore
from .fastpath import fastpath_store  # noqa: F401  （注册快通道步骤）


@unified_method("ingest.normalize_event", 1, "data")
def normalize_event(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-013：事件归一——形态标记、空白清理、时间锚定（四要素齐备）。"""
    event = input["event"]
    content = str(event["content"])
    if not content.strip():
        evolution.fail("EMPTY_CONTENT", "归一后内容为空，不受理")
        return False
    output["normalized"] = {
        "source_uri": event["source_uri"],
        "content": content,
        "actor": event["actor"],
        "occurred_at": event["occurred_at"],
        "topics": event.get("topics") or [],
    }
    return True


@unified_method("ingest.segment_units", 1, "data")
def segment_units(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-014：单元切分——段落/标点规则切分，参数版本可演化。"""
    store: MemoryStore = context.deps["store"]
    content = input["normalized"]["content"]
    pieces = [p for p in re.split(r"\n+|[。！?？;；]", content) if p.strip()]
    offset, segments = 0, []
    for piece in pieces:
        start = content.find(piece, offset)
        leading = len(piece) - len(piece.lstrip())
        trailing = len(piece.rstrip())
        span = (start + leading, start + trailing)
        segment = Segment(
            segment_id="seg_" + hashlib.sha256(f"{input['episode_id']}:{span}".encode()).hexdigest(),
            episode_id=input["episode_id"],
            text=piece.strip(),
            span=span,
            basis="paragraph_split",
            param_version=config_section(context, "memory")["segment_param_version"],
        )
        store.add_segment(segment)
        segments.append(
            {"segment_id": segment.segment_id, "text": segment.text, "span": list(span), "basis": segment.basis}
        )
        offset = start + len(piece)
    output["segments"] = segments
    metrics.counter("segment.units", len(segments))
    return True


@unified_method("ingest.pre_gate", 1, "data")
def pre_gate(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-015：安全/PII 门（fail-closed）+ 注入疑标记；输出带 confidence 软信号。

    M1 收编（v1.1 §4）：判定逻辑改为 signals 声明式决策表，输出形状逐字段等价
    （suspect/pii/confidence 语义不变）；injection/pii 均为安全类信号（只收紧不放宽）。
    信号命中留痕入 output["gate_trace"]（决策持久，差异①），供血缘与评测回放。
    """
    table, signals = _gate_signals(config_section(context, "memory")["injection_patterns"])
    gated, trace = [], []
    for segment in input["segments"]:
        hits = [signal.evaluate(segment["text"]) for signal in signals]
        decision = table.resolve(hits)
        gated.append(
            {
                **segment,
                "suspect": "injection" in decision.hits,
                "pii": "pii_email" in decision.hits,
                "confidence": decision.confidence,
            }
        )
        trace.append(
            {
                "segment_id": segment.get("segment_id", ""),
                "rule": decision.rule,
                "confidence": decision.confidence,
                "hits": sorted(decision.hits),
            }
        )
    output["gated"] = gated
    output["confidence"] = min((g["confidence"] for g in gated), default=1.0)
    output["gate_trace"] = trace
    return True


_GATE_CACHE: dict[tuple, tuple[DecisionTable, list[KeywordSignal]]] = {}


def _gate_signals(injection_patterns: list[str]) -> tuple[DecisionTable, list[KeywordSignal]]:
    """从配置构建门禁信号与决策表，按模式元组缓存（配置变更即换表）。

    等价映射：注入=子串匹配（escape 后 IGNORECASE search）置信 0.2；
    PII 邮箱=正则置信 0.6；无命中=0.95。优先级保证 injection 命中压过 pii。
    """
    key = tuple(sorted(injection_patterns))
    cached = _GATE_CACHE.get(key)
    if cached is None:
        signals = [
            KeywordSignal(
                KeywordSpec("injection", patterns=tuple(re.escape(p) for p in injection_patterns),
                            security=True, confidence_on_hit=0.2)
            ),
            KeywordSignal(
                KeywordSpec("pii_email", patterns=(r"[\w.+-]+@[\w-]+\.[\w.]+",), security=True, confidence_on_hit=0.6)
            ),
        ]
        table = DecisionTable(
            [
                DecisionRule("injection_gate", require_any=("injection",), priority=2,
                             actions=("guard",), base_confidence=0.2),
                DecisionRule("pii_gate", require_any=("pii_email",), priority=1,
                             actions=("pii_mask",), base_confidence=0.6),
                DecisionRule("pass_gate", is_default=True, actions=("pass",), base_confidence=0.95),
            ]
        )
        cached = (table, signals)
        _GATE_CACHE[key] = cached
    return cached


@unified_method("ingest.dedupe_route", 2, "data")
def dedupe_route(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-016：查重短路——同内容 hash 已入库则路由 duplicate（排除本 episode 自身）。

    chg-012 R2：精确 hash 之外增 SimHash/LSH 近重复（改写/转述级，租户内）——
    近重复仍留原文（append-only），仅折叠理解管道（duplicate=留原文不提取）。
    """
    store: MemoryStore = context.deps["store"]
    episode_id = input.get("episode_id", "")
    route = "new"
    for segment in input["gated"]:
        for prior in store.duplicate_episodes(_hash(segment["text"]), tenant.tenant_id, tenant.domain_id):
            if prior != episode_id:  # 其他 episode 已有同内容 → 重复；自身不算
                route = "duplicate"
    if route == "new":
        from .dedupe import doc_chain_root, near_duplicate_of

        event = input.get("event") or {}
        near = near_duplicate_of(
            store.db, tenant.tenant_id, episode_id, event.get("content", ""),
            fetch_content=lambda cid: store.episodes[cid].content,
            exempt_doc_chain=doc_chain_root(store.db, episode_id),
        )
        if near:
            route = "duplicate"
            output["near_duplicate_of"] = near
            metrics.counter("ingest.near_duplicate")
    output["route"] = route
    output["content_hash"] = _hash(input["gated"][0]["text"]) if input["gated"] else ""
    return True


@unified_method("ingest.select_worthiness", 1, "data")
def select_worthiness(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-017：具体性/时效/投入度三项规则信号 + 反面清单——值得度预判（便宜，全量过）。"""
    selected = []
    for segment in input["gated"]:
        text = segment["text"]
        if any(word in text for word in config_section(context, "memory")["negative_words"]):
            selected.append({**segment, "worthiness": "none", "signals": {"negative_list": True}})
            continue
        signals = {
            "concreteness": len(re.findall(r"\d|[\u4e00-\u9fa5]{2,}(?=:|：)", text)),
            "timeliness": sum(word in text for word in config_section(context, "memory")["urgency_words"]),
            "investment": sum(word in text for word in config_section(context, "memory")["emphasis_words"]),
        }
        score = sum(signals.values())
        worthiness = (
            "high"
            if score >= config_section(context, "memory")["worthiness_high"]
            else ("mid" if score >= config_section(context, "memory")["worthiness_mid"] else "low")
        )
        selected.append({**segment, "worthiness": worthiness, "signals": signals})
    rank = {"none": 0, "low": 1, "mid": 2, "high": 3}
    output["selected"] = selected
    output["worthiness"] = "none" if not selected else max(selected, key=lambda s: rank[s["worthiness"]])["worthiness"]
    return True


def _hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()[:16]
