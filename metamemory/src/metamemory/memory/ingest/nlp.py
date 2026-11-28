"""无推理模型的正式 NLP 管道：词法/TF-IDF、原文锚定与可解释的共现关联。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections import Counter
from pathlib import Path

import jieba  # type: ignore[import-untyped]

from metamemory_framework.container.signature import unified_method

from ...config import config_section
from ..domain.models import AssociationEdge, MemoryEntry

_ENTITY = re.compile(r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z0-9_-]*|[A-Z]{2,}[A-Za-z0-9_-]*)\b")


_ENGINE = None
_ENGINE_LOCK = threading.RLock()


def _analyzer(cache_dir: str):
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            jieba.setLogLevel(logging.WARNING)
            tokenizer = jieba.Tokenizer()
            tokenizer.tmp_dir = cache_dir
            idf_path = Path(jieba.__file__).parent / "analyse/idf.txt"
            with idf_path.open(encoding="utf-8") as source:
                idf = {word: float(weight) for line in source for word, weight in [line.rstrip().rsplit(" ", 1)]}
            median = sorted(idf.values())[len(idf) // 2]
            _ENGINE = tokenizer, idf, median
        return _ENGINE


def analyze(text: str, cache_dir: Path, limit: int):
    cache_dir.mkdir(parents=True, exist_ok=True)
    with _ENGINE_LOCK:
        tokenizer, idf, median = _analyzer(str(cache_dir))
        words = [
            word.lower()
            for word in tokenizer.cut(text)
            if len(word.strip()) > 1 and re.search(r"[\w\u4e00-\u9fff]", word)
        ]
        counts = Counter(words)
        ranked = sorted(
            ((term, count * idf.get(term, median) / max(1, len(words))) for term, count in counts.items()),
            key=lambda pair: (-pair[1], pair[0]),
        )[:limit]
    keywords = [{"term": term, "weight": weight, "basis": "tfidf"} for term, weight in ranked]
    entities = list(dict.fromkeys(_ENTITY.findall(text)))
    for name in entities:
        if name.lower() not in {k["term"] for k in keywords}:
            keywords.append({"term": name.lower(), "weight": 1.0, "basis": "identifier_match"})
    return keywords[:limit], entities


@unified_method("nlp.organize", 1, "data")
def organize_nlp(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    store = context.deps["store"]
    cfg = config_section(context, "processing")
    episode = store.episodes[input["episode_id"]]
    if (episode.tenant_id, episode.domain_id) != (tenant.tenant_id, tenant.domain_id):
        evolution.fail("NOT_FOUND", "原文不在当前身份范围")
        return False
    import tempfile

    data_root = context.deps.get("data_dir")
    if data_root is None:
        data_root = (
            store.db.db_path.parent
            if str(store.db.db_path) != ":memory:"
            else Path(tempfile.gettempdir()) / "metamemory-nlp"
        )
    cache_root = Path(data_root) / "nlp-cache"
    # chg-012 R2：NLP 路径近重复折叠（改写/转述级，租户内）——留原文不建条
    from .dedupe import doc_chain_root, near_duplicate_of

    near = near_duplicate_of(
        store.db, tenant.tenant_id, episode.episode_id, episode.content,
        fetch_content=lambda cid: store.episodes[cid].content,
        exempt_doc_chain=doc_chain_root(store.db, episode.episode_id),
    )
    if near:
        output.update({"folded": True, "near_duplicate_of": near})
        metrics.counter("nlp.near_duplicate_folded")
        return True
    ids, linked = [], 0
    previous = None
    for segment in input.get("gated", input.get("segments", [])):
        for offset in range(0, len(segment["text"]), cfg["chunk_max_chars"]):
            piece = segment["text"][offset : offset + cfg["chunk_max_chars"]]
            start = segment["span"][0] + offset
            span = (start, start + len(piece))
            if not piece.strip() or episode.content[span[0] : span[1]] != piece:
                evolution.fail("NLP_ANCHOR_INVALID", "片段必须与原文精确一致")
                return False
            entry_id = "mem_" + hashlib.sha256(f"nlp-v1:{episode.episode_id}:{span}".encode()).hexdigest()
            ids.append(entry_id)
            if entry_id in store.entries:
                previous = entry_id
                continue
            keywords, entities = analyze(piece, cache_root, cfg["keywords_per_chunk"])
            terms = [k["term"] for k in keywords]
            with store.db.transaction():
                entry = MemoryEntry(
                    entry_id=entry_id,
                    tenant_id=tenant.tenant_id,
                    domain_id=tenant.domain_id,
                    subject=entities[0] if entities else tenant.actor,
                    predicate="observed_text",
                    object_value=piece,
                    entry_type="event",
                    valid_from=episode.occurred_at,
                    anchor_episode=episode.episode_id,
                    anchor_span=span,
                    source_level="S1",
                    confidence=1.0,
                    # chg-011：组织上下文写入经 event.visibility 注入 L3（域内）；个人域保持 L1
                    visibility=(input.get("event") or {}).get("visibility") or "L1",
                    injected_suspect=bool(segment.get("suspect")),
                )
                store.add_entry(entry)
                payload = {
                    "verification": "verbatim_only",
                    "confidence_basis": "exact_source_span",
                    "keywords": keywords,
                    "entities": entities,
                    "version": "nlp-v1",
                }
                store.db.execute(
                    "INSERT INTO entry_annotations VALUES(?,?,?,?) ON CONFLICT(entry_id) "
                    "DO UPDATE SET method=excluded.method,payload=excluded.payload",
                    (entry_id, "nlp", json.dumps(payload, ensure_ascii=False), episode.occurred_at),
                )
                for keyword in keywords:
                    store.db.execute(
                        "INSERT INTO memory_terms VALUES(?,?,?,?) ON CONFLICT(entry_id,term) "
                        "DO UPDATE SET weight=excluded.weight",
                        (entry_id, tenant.tenant_id, keyword["term"], keyword["weight"]),
                    )
                if previous:
                    store.add_edge(
                        AssociationEdge(
                            store.next_id("edge"),
                            "contextual",
                            previous,
                            entry_id,
                            evidence={"rule": "adjacent_source_chunks", "episode_id": episode.episode_id},
                        )
                    )
                    linked += 1
                if terms and context.session.get("credential_kind") != "task":
                    matches = store.db.query(
                        "SELECT t.entry_id, COUNT(*) AS overlap FROM memory_terms t "
                        "JOIN memory_entries e ON e.entry_id=t.entry_id JOIN memory_access a ON a.entry_id=e.entry_id "
                        "WHERE a.owner_actor=? AND t.tenant_id=? AND e.domain_id=? "
                        "AND t.entry_id!=? AND e.stale=0 AND e.gray_forgotten=0 AND e.valid_to IS NULL AND t.term IN ("
                        + ",".join("?" for _ in terms)
                        + ") GROUP BY t.entry_id ORDER BY overlap DESC,t.entry_id LIMIT ?",
                        (
                            episode.owner_actor,
                            tenant.tenant_id,
                            tenant.domain_id,
                            entry_id,
                            *terms,
                            cfg["max_associations"],
                        ),
                    )
                    for match in matches:
                        store.add_edge(
                            AssociationEdge(
                                store.next_id("edge"),
                                "contextual",
                                entry_id,
                                match["entry_id"],
                                weight=match["overlap"] / len(terms),
                                evidence={
                                    "rule": "shared_keywords",
                                    "overlap": match["overlap"],
                                    "terms": terms,
                                    "method": "nlp-v1",
                                },
                            )
                        )
                        linked += 1
            previous = entry_id
    output.update(entry_ids=ids, processing_method="nlp", verification="verbatim_only", associations=linked)
    metrics.counter("nlp.entries", len(ids))
    metrics.counter("nlp.associations", linked)
    return True
