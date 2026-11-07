"""五路并行召回骨架（lite 档）与候选合并。

五路：语义（VectorStore）/ 全文（FullTextStore）/ 图谱（GraphStore）/ 时间线 / 情境
（episode 直取——编码特异性）。lite 档语义与图谱两路降级为词面重叠；接口不变。
候选携带裁决所需字段（tenant/visibility/confidence…），过滤前不做业务加工。
"""
from __future__ import annotations

import re
import time

from metamemory_framework.container.signature import unified_method

from ..domain.models import MemoryEntry
from ..domain.store import MemoryStore


CJK_RUN = re.compile(r"([\u4e00-\u9fa5]+)|([a-z0-9_]+)")


def _tokenize(text: str) -> set[str]:
    """lite 切词：ASCII 词元 + CJK 字符 bigram（zhparser/FTS5 的降级等价物，约束 13 演化位）。"""
    tokens: set[str] = set()
    for word in text.lower().split():
        for cjk, ascii_ in CJK_RUN.findall(word):
            if cjk:
                if len(cjk) == 1:
                    tokens.add(cjk)
                tokens.update(a + b for a, b in zip(cjk, cjk[1:]))
            else:
                tokens.add(ascii_)
    return tokens


def _candidate(entry: MemoryEntry, score: float) -> dict:
    """检索候选：字段形状对齐 _06 API-003 响应合同（span 对象/label/双时态/溯源）。"""
    return {"memory_id": entry.entry_id, "score": score,
            "tenant_id": entry.tenant_id, "domain_id": entry.domain_id,
            "visibility": entry.visibility, "confidence": entry.confidence,
            "confidence_label": "explicit" if entry.source_level == "S1" else "inferred",
            "source_level": entry.source_level, "injected_suspect": entry.injected_suspect,
            "content": entry.object_value, "episode_ref": entry.anchor_episode,
            "anchor_episode": entry.anchor_episode,
            "span": {"start": entry.anchor_span[0], "end": entry.anchor_span[1]},
            "strength": entry.strength,
            "learned_at": entry.learned_at,
            "valid": {"from": entry.valid_from, "to": entry.valid_to}}


@unified_method("query.merge_candidates", 1, "data")
def merge_candidates(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-029：合并各路候选并去重，保留首次出现路径与最好分。"""
    paths: dict[str, list[dict]] = input["paths"]
    merged: dict[str, dict] = {}
    for path, items in paths.items():
        for item in items:
            key = item["memory_id"]
            if key not in merged:
                merged[key] = {**item, "paths": [path]}
            elif path not in merged[key]["paths"]:
                merged[key]["paths"].append(path)
    output["candidates"] = list(merged.values())
    metrics.counter("recall.merged", len(merged))
    return True


@unified_method("query.recall", 1, "orchestration")
def query_recall(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-032：五路并行召回（lite 骨架）→ 候选合并；过滤前不做业务加工。"""
    store: MemoryStore = context.deps["store"]
    tokens = _tokenize(input["query"].lower())
    inference = context.deps.get("inference") if context is not None else None
    vectors = context.deps.get("vector_store") if context is not None else None
    intent = input.get("intent") or "fact"  # 检索意图三分（R5）：fact/timepoint/autobiographical
    paths: dict[str, list[dict]] = {
        "fulltext": _fulltext_path(store, tokens, fts=context.deps.get("fts") if context is not None else None,
                                   query=input["query"]),
        "semantic": _semantic_path(store, tokens, query=input["query"],
                                   embedder=inference, vectors=vectors, context=context),
        "graph": _graph_path(store, tokens),
        "timeline": _timeline_path(store, tokens, input.get("since"), intent=intent),
        "context": _context_path(store, input.get("episode_ref"), intent=intent),
    }
    merged: dict = {}
    merge_candidates({"paths": paths}, merged, context, tenant, metrics, evolution)
    published_purposes = _published_purposes(store)
    for candidate in merged.get("candidates", []):  # 公开面目的闸谓词（约束 16）随候选携带
        purposes = published_purposes.get(candidate["memory_id"])
        if purposes is not None:
            candidate["published_purposes"] = purposes
            candidate["published"] = True
    output["candidates"] = merged.get("candidates", [])
    output["paths"] = {name: [item["memory_id"] for item in items]  # 各路真排序（RRF 输入）
                       for name, items in paths.items()}
    return True


@unified_method("query.grep_raw", 1, "data")
def grep_raw(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """原文层语义 grep（_06 mode=grep）：折叠/留原文内容的捞回通道（S1 结论）。

    原文属 L1 证据层：仅本租户可达（owner-only），命中经审计链留痕。
    """
    store: MemoryStore = context.deps["store"]
    fts = context.deps.get("fts")
    query = input["query"]
    hits: list[dict] = []
    if fts is not None:
        for hit in fts.search("segments", query, k=20):
            segment = store.segments.get(hit["id"])
            if segment is None:
                continue
            episode = store.episodes.get(segment.episode_id)
            if episode is None or episode.tenant_id != tenant.tenant_id:
                continue  # 原文 owner-only（跨租户绝不入结果集）
            hits.append({"episode_id": segment.episode_id, "segment_id": segment.segment_id,
                         "span": {"start": segment.span[0], "end": segment.span[1]},
                         "text": segment.text, "score": hit["score"],
                         "source_uri": episode.source_uri})
    else:  # FTS 槽位缺席（单测 stub）：词面扫描原文层
        tokens = _tokenize(query.lower())
        for segment in store.segments.values():
            if not (tokens & _tokenize(segment.text.lower())):
                continue
            episode = store.episodes.get(segment.episode_id)
            if episode is None or episode.tenant_id != tenant.tenant_id:
                continue
            hits.append({"episode_id": segment.episode_id, "segment_id": segment.segment_id,
                         "span": {"start": segment.span[0], "end": segment.span[1]},
                         "text": segment.text, "score": 0.5, "source_uri": episode.source_uri})
    output["grep_hits"] = hits
    metrics.counter("grep.served", len(hits))
    return True


def _published_purposes(store: MemoryStore) -> dict[str, list[str]]:
    """发布投影索引：entry_id → 允许目的集（review_status=published 才进入公开裁决面）。"""
    index: dict[str, list[str]] = {}
    for item in getattr(store, "published", {}).values():
        if item.review_status == "published":
            index.setdefault(item.entry_id, []).extend(item.allowed_purposes)
    return index


def _fulltext_path(store: MemoryStore, tokens: set[str], fts=None, query: str = "") -> list[dict]:
    """全文路：优先 FullTextStore 槽位（bm25，organize 时已索引）；缺席退词面重叠。

    词面重叠只按 object_value（内容）算——subject/predicate 是身份词不是内容信号，
    计入会让全体条目基线同分、RRF 排序退化（评测黄金集暴露的真实缺陷）。
    """
    if fts is not None and query:
        indexed = fts.search("entries", query, k=20)
        hits = []
        for hit in indexed:
            entry = store.entries.get(hit["id"])
            if entry is not None and not entry.gray_forgotten:
                hits.append(_candidate(entry, hit["score"]))
        if hits:
            return hits  # bm25 有命中即用（索引与条目库同源同写，见 organize）
    hits = []
    for entry in store.entries.values():
        if entry.gray_forgotten:  # 灰色遗忘：降权条目退出检索面（可恢复）
            continue
        overlap = len(tokens & _tokenize(entry.object_value.lower()))
        if overlap:
            hits.append(_candidate(entry, overlap / (len(tokens) or 1)))
    return sorted(hits, key=lambda h: h["score"], reverse=True)


def _semantic_path(store: MemoryStore, tokens: set[str], query: str = "",
                   embedder=None, vectors=None, context=None) -> list[dict]:
    """语义路：网关 embeddings + 向量槽位（写侧 embed_entries 已建索引）。

    未配置 embedding_model = 该路返回空（显式计数于写侧/读侧，不静默降质——
    ADR-006：语义缺席是配置选择，不是更低质量的同类替代）。
    """
    if embedder is None or vectors is None or not getattr(embedder, "embedding_model", ""):
        return []
    qvec = embedder.embed([query])[0]  # 未配置/故障 = DependencyError 显式失败
    min_score = 0.5
    if context is not None:
        min_score = float((context.config.get("recall") or {}).get("semantic_min_score", 0.5))
    hits = []
    for hit in vectors.search("entries", qvec, k=20):
        if hit["score"] < min_score:  # 相关性地板：低于地板=无关（拒答语义，不凑数）
            continue
        entry = store.entries.get(hit["id"])
        if entry is not None and not entry.gray_forgotten:
            hits.append(_candidate(entry, hit["score"]))
    return hits


def _graph_path(store: MemoryStore, tokens: set[str]) -> list[dict]:
    """lite 图谱路：一步邻居扩散 + 同实体一跳（实体多跳检索面，HippoRAG 式图扩散）。

    实体边 dst=实体节点（非条目）：经 entity_id 共享实现"同实体条目互达"的一跳；
    权重 0.4（低于情境/时序边，防止实体共现淹没直接命中）。
    """
    direct = {hit["memory_id"] for hit in _fulltext_path(store, tokens)}
    hits: dict[str, dict] = {}
    for edge in store.edges:
        if edge.src_id in direct and edge.edge_type in ("contextual", "temporal"):
            neighbor = store.entries.get(edge.dst_id)
            if neighbor is not None and not neighbor.gray_forgotten:
                hits[neighbor.entry_id] = _candidate(neighbor, edge.weight * 0.5)
    entity_ids = {store.entries[mid].entity_id for mid in direct
                  if mid in store.entries and store.entries[mid].entity_id}
    if entity_ids:
        for entry in store.entries.values():
            if entry.entity_id in entity_ids and entry.entry_id not in direct \
                    and not entry.gray_forgotten and not entry.valid_to:
                hits.setdefault(entry.entry_id, _candidate(entry, 0.4))
    return list(hits.values())


def _timeline_path(store: MemoryStore, tokens: set[str], since: float | None,
                   intent: str = "fact") -> list[dict]:
    """时间线路：近期记忆 + 最小词面相关（拒答语义：无关查询不得凑数返回）。

    intent=timepoint（时点查询）：世界时间 valid_from 排序，且纳入已关闭的历史版本
    （双时态："当时为真、现已失效"可查）。
    """
    cutoff = since if since is not None else time.time() - 86400 * 30
    pool = [e for e in store.entries.values() if not e.gray_forgotten]
    if intent == "timepoint":
        recent = [e for e in pool if _valid_from_ts(e.valid_from) >= cutoff - 86400 * 365]
        recent.sort(key=lambda e: _valid_from_ts(e.valid_from), reverse=True)
    else:
        recent = [e for e in pool if e.learned_at >= cutoff]
        recent.sort(key=lambda e: e.learned_at, reverse=True)
    hits = []
    for e in recent:
        if tokens & _tokenize(e.object_value.lower()):
            hits.append(_candidate(e, 0.4 if intent == "timepoint" else 0.3))
    return hits[:10]


def _context_path(store: MemoryStore, episode_ref: str | None, intent: str = "fact") -> list[dict]:
    """情境触发：episode 成员整体复活（编码特异性）；autobiographical 意图权重上浮。"""
    if not episode_ref:
        return []
    weight = 1.0 if intent == "autobiographical" else 0.8
    return [_candidate(e, weight) for e in store.entries_of(episode_ref) if not e.gray_forgotten]


def _valid_from_ts(iso: str | None) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso).timestamp()
    except (ValueError, TypeError):
        return 0.0
