"""五路召回（lite 档）与候选合并。

五路：语义（VectorStore）/ 全文（FullTextStore）/ 图谱（GraphStore）/ 时间线 / 情境
（episode 直取——编码特异性）。语义路连接真实推理网关；图谱路使用持久化关联边。
候选携带裁决所需字段（tenant/visibility/confidence…），过滤前不做业务加工。
"""

from __future__ import annotations

import re
import time

from metamemory_framework.container.signature import unified_method

from ...config import config_section
from ..domain.models import MemoryEntry
from ..domain.search import SearchRepository
from ..protocol.access import scope_for

CJK_RUN = re.compile(r"([\u4e00-\u9fa5]+)|([a-z0-9_]+)")


def _tokenize(text: str) -> set[str]:
    """lite 切词：ASCII 词元 + CJK 字符 bigram（zhparser/FTS5 的降级等价物，约束 13 演化位）。"""
    tokens: set[str] = set()
    for word in text.lower().split():
        for cjk, ascii_ in CJK_RUN.findall(word):
            if cjk:
                if len(cjk) == 1:
                    tokens.add(cjk)
                tokens.update(a + b for a, b in zip(cjk, cjk[1:], strict=False))
            else:
                tokens.add(ascii_)
    return tokens


def _ppr_candidates(store, repo, seeds: list[str], hops: int = 2, damping: float = 0.85) -> list:
    """Personalized PageRank 多跳扩展（chg-012 R4，HippoRAG 2 模式）：

    种子=字面命中条目 → 沿 contextual/temporal/entity 边游走（实体节点扩同实体兄弟条目）
    → 按个人化排名出候选。图缺席=空路（诚实降级，一跳 graph 路仍在）。
    """
    if not seeds:
        return []
    rank: dict[str, float] = {sid: 1.0 for sid in seeds}
    frontier = dict(rank)
    for _ in range(hops):
        nxt: dict[str, float] = {}
        for node, weight in frontier.items():
            neighbors = store.db.query(
                "SELECT dst_id AS n FROM association_edges WHERE src_id=? "
                "AND edge_type IN ('contextual','temporal','entity') "
                "UNION SELECT src_id AS n FROM association_edges WHERE dst_id=? "
                "AND edge_type IN ('contextual','temporal','entity')",
                (node, node),
            )
            expanded: list[str] = []
            for row in neighbors:
                target = row["n"] or ""
                if target.startswith("ent_"):
                    siblings = store.db.query(
                        "SELECT entry_id FROM memory_entries WHERE entity_id=? LIMIT 8", (target,)
                    )
                    expanded.extend(r2["entry_id"] for r2 in siblings)
                elif target.startswith("mem_"):
                    expanded.append(target)
            if not expanded:
                continue
            share = weight * damping / len(expanded)
            for target in expanded:
                nxt[target] = nxt.get(target, 0.0) + share
        for target, weight in nxt.items():
            rank[target] = rank.get(target, 0.0) + weight
        frontier = {k: v for k, v in nxt.items() if k not in rank or rank[k] < v}
    ranked = sorted(((i, s) for i, s in rank.items() if i not in seeds), key=lambda pair: -pair[1])[:12]
    if not ranked:
        return []
    by_id = {e.entry_id: e for e in repo.by_ids([i for i, _ in ranked])}
    return [_candidate(by_id[i], min(0.5, 0.15 + score)) for i, score in ranked if i in by_id]


def _candidate(entry: MemoryEntry, score: float) -> dict:
    """检索候选：字段形状对齐 _06 API-003 响应合同（span 对象/label/双时态/溯源）。"""
    return {
        "memory_id": entry.entry_id,
        "memory_layer": entry.memory_layer,
        "score": score,
        "tenant_id": entry.tenant_id,
        "domain_id": entry.domain_id,
        "visibility": entry.visibility,
        "confidence": entry.confidence,
        "confidence_label": "explicit" if entry.source_level == "S1" else "inferred",
        "source_level": entry.source_level,
        "injected_suspect": entry.injected_suspect,
        "content": entry.object_value,
        "episode_ref": entry.anchor_episode,
        "anchor_episode": entry.anchor_episode,
        "span": {"start": entry.anchor_span[0], "end": entry.anchor_span[1]},
        "strength": entry.strength,
        "learned_at": entry.learned_at,
        "valid": {"from": entry.valid_from, "to": entry.valid_to},
    }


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
    """I-032：五路召回→ 候选合并；过滤前不做业务加工。"""
    store = context.deps["store"]
    scope = scope_for(context, tenant, input.get("scope", "self"), input.get("purpose", "search"))
    repo = SearchRepository(store, scope)
    tokens = _tokenize(input["query"].lower())
    fts = context.deps.get("fts")
    vectors = context.deps.get("vector_store")
    inference = context.deps.get("inference")
    intent = input.get("intent") or config_section(context, "recall")["default_intent"]
    if fts is not None:
        indexed = fts.search("entries", input["query"], k=20, eligible=scope.eligible_entries())
        entries = {e.entry_id: e for e in repo.by_ids([hit["id"] for hit in indexed])}
        fulltext = [_candidate(entries[h["id"]], h["score"]) for h in indexed if h["id"] in entries]
    else:
        fulltext = []
    if not fulltext:
        fulltext = sorted(
            (
                _candidate(e, len(tokens & _tokenize(e.object_value.lower())) / (len(tokens) or 1))
                for e in repo.lexical(tokens)
            ),
            key=lambda c: c["score"],
            reverse=True,
        )[:20]
    semantic = []
    if (
        context.config.get("processing", {}).get("mode") != "nlp"
        and inference is not None
        and vectors is not None
        and inference.embedding_model
    ):
        qvec = inference.embed([input["query"]])[0]
        indexed = vectors.search(
            "entries",
            qvec,
            k=20,
            eligible=(
                scope.eligible_entries()[0] + " AND e.visibility!='L4' AND e.embedding_model=?",
                (*scope.eligible_entries()[1], inference.embedding_model),
            ),
        )
        entries = {e.entry_id: e for e in repo.by_ids([hit["id"] for hit in indexed])}
        semantic = [
            _candidate(entries[h["id"]], h["score"])
            for h in indexed
            if h["id"] in entries and h["score"] >= config_section(context, "recall")["semantic_min_score"]
        ]
    since = input.get("since")
    cutoff = float(since) if since is not None else time.time() - 86400 * 30
    recent = repo.entries("e.learned_at>=?", (cutoff,), limit=100)
    if intent == "timepoint":
        recent = repo.entries("unixepoch(e.valid_from)>=?", (cutoff - 86400 * 365,), order="e.valid_from DESC")
    ppr = _ppr_candidates(store, repo, [c["memory_id"] for c in fulltext[:5]]) if fulltext else []
    paths = {
        "fulltext": fulltext,
        "ppr": ppr,
        "semantic": semantic,
        "graph": [_candidate(e, 0.4) for e in repo.graph([h["memory_id"] for h in fulltext])],
        "timeline": [
            _candidate(e, 0.4 if intent == "timepoint" else 0.3)
            for e in recent
            if tokens & _tokenize(e.object_value.lower())
        ][:10],
        "context": [
            _candidate(e, 1.0 if intent == "autobiographical" else 0.8)
            for e in repo.entries("e.anchor_episode=?", (input["episode_ref"],))
        ]
        if input.get("episode_ref")
        else [],
    }
    merged: dict = {}
    merge_candidates({"paths": paths}, merged, context, tenant, metrics, evolution)
    published_purposes = repo.published_purposes([c["memory_id"] for c in merged["candidates"]])
    for candidate in merged["candidates"]:
        if candidate["memory_id"] in published_purposes:
            candidate["published_purposes"] = published_purposes[candidate["memory_id"]]
            candidate["published"] = True
    annotate_candidates(store, merged["candidates"])
    output["candidates"] = merged["candidates"]
    output["paths"] = {name: [item["memory_id"] for item in items] for name, items in paths.items()}
    return True


@unified_method("query.grep_raw", 1, "data")
def grep_raw(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """原文层语义 grep（_06 mode=grep）：折叠/留原文内容的捞回通道（S1 结论）。

    原文属 L1 证据层：仅本租户可达（owner-only），命中经审计链留痕。
    """
    repo = SearchRepository(context.deps["store"], scope_for(context, tenant))
    rows = repo.raw_hits(input["query"], _tokenize(input["query"].lower()), context.deps.get("fts"))
    output["grep_hits"] = [
        {
            "episode_id": r["episode_id"],
            "segment_id": r["segment_id"],
            "span": {"start": r["span_start"], "end": r["span_end"]},
            "text": r["text"],
            "source_uri": r["source_uri"],
        }
        for r in rows
    ]
    metrics.counter("grep.served", len(rows))
    return True


def annotate_candidates(store, candidates):
    import json

    if not candidates:
        return
    ids = [c["memory_id"] for c in candidates]
    rows = store.db.query(
        "SELECT entry_id,method,payload FROM entry_annotations WHERE entry_id IN (" + ",".join("?" for _ in ids) + ")",
        ids,
    )
    annotations = {r["entry_id"]: {"method": r["method"], **json.loads(r["payload"])} for r in rows}
    for candidate in candidates:
        if candidate["memory_id"] in annotations:
            candidate["processing"] = annotations[candidate["memory_id"]]
            candidate["confidence_label"] = "verbatim"
