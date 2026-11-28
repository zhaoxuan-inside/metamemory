"""主题卷（chg-012 R3，business/04 L3 层）：聚类原子→演化摘要卷——泛化性的主要载体。

无模型路径：memory_terms 共现聚类（TF-IDF 词面）；嵌入邻域聚类为配置嵌入后的增强
（诚实降级：词面聚类是本版的单一最佳路径，非降级链）。卷纪律：
- 卷 digest 引用成员条目 id（锚点引用，无未锚文本）；
- 源原子变更（supersede/stale/forgotten）→ 漂移懒惰计算 → 超阈值 stale → rebuild 重算；
- 卷是检索面（theme 路）与简报面的一级公民——读卷不逐条扫原子。
"""

from __future__ import annotations

import hashlib
import json
import re
import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional

_DRIFT_STALE_THRESHOLD = 0.5
_MIN_MEMBERS = 3
_MAX_MEMBERS = 12


def _audit(context, tenant, action, ref, detail):
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(tenant.actor, action, ref, tenant_id=tenant.tenant_id, detail=detail)


def _eligible(entry, tenant):
    return (
        entry.tenant_id == tenant.tenant_id
        and entry.memory_layer == "factual"
        and entry.entry_type not in ("pattern", "intent", "theme")
        and not entry.gray_forgotten
        and not entry.valid_to
        and not entry.stale
        and not entry.conflict_pending
    )


def _clusters(store, tenant) -> list[dict]:
    """term→entry 共现 → union-find：共享 ≥2 个词的条目聚合（词面聚类，零模型）。"""
    rows = store.db.query(
        "SELECT t.entry_id, t.term, t.weight FROM memory_terms t "
        "JOIN memory_entries e ON e.entry_id=t.entry_id "
        "JOIN memory_access m ON m.entry_id=t.entry_id AND m.memory_layer='factual' "
        "WHERE t.tenant_id=? AND e.gray_forgotten=0 AND e.valid_to IS NULL "
        "AND e.stale=0 AND e.conflict_pending=0 ORDER BY t.weight DESC",
        (tenant.tenant_id,),
    )
    by_entry: dict[str, set[str]] = {}
    term_weight: dict[str, float] = {}
    for row in rows:
        by_entry.setdefault(row["entry_id"], set()).add(row["term"])
        term_weight.setdefault(row["term"], 0.0)
        term_weight[row["term"]] += row["weight"]
    parent: dict[str, str] = {eid: eid for eid in by_entry}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    entry_ids = list(by_entry)
    for i, a in enumerate(entry_ids):
        for b in entry_ids[i + 1 :]:
            shared = by_entry[a] & by_entry[b]
            if len(shared) >= 2:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb
    groups: dict[str, list[str]] = {}
    for eid in entry_ids:
        groups.setdefault(find(eid), []).append(eid)
    result = []
    for members in groups.values():
        if not _MIN_MEMBERS <= len(members) <= _MAX_MEMBERS * 4:
            continue
        terms: dict[str, float] = {}
        for eid in members:
            for term in by_entry[eid]:
                terms[term] = terms.get(term, 0.0) + term_weight.get(term, 0.0)
        top = sorted(terms, key=lambda term: terms[term], reverse=True)[:2]
        if len(top) < 2:
            continue
        result.append({"entry_ids": sorted(members), "terms": top})
    result.sort(key=lambda g: -len(g["entry_ids"]))
    return result[:50]  # 单次巩固上限（配额纪律；其余随下次巩固推进）


def _digest(members) -> str:
    parts = []
    for entry in members:
        text = re.sub(r"\s+", " ", entry.object_value or "")[:160]
        parts.append(f"- {text}（{entry.entry_id}）")
    return "\n".join(parts)


@unified_method("theme.consolidate", 1, "orchestration")
@transactional
def theme_consolidate(input, output, context, tenant, metrics, evolution) -> bool:
    """主题卷巩固：聚类→建/更卷（幂等 by 成员集指纹）；卷超限跳过留下次。"""
    store = context.deps["store"]
    db = store.db
    built, updated = 0, 0
    with db.transaction(lock_key="theme:" + tenant.tenant_id):
        clusters = _clusters(store, tenant)
        for cluster in clusters:
            member_ids = cluster["entry_ids"]
            members = [store.entries.get(eid) for eid in member_ids]
            members = [m for m in members if m is not None and _eligible(m, tenant)]
            if len(members) < _MIN_MEMBERS:
                continue
            fingerprint = hashlib.sha256(json.dumps(sorted(member_ids)).encode()).hexdigest()[:24]
            theme_id = "theme_" + fingerprint
            title = "·".join(cluster["terms"])
            digest = _digest(members)
            existing = db.query("SELECT * FROM theme_volumes WHERE theme_id=?", (theme_id,))
            now = time.time()
            if existing:
                row = dict(existing[0])
                if json.loads(row["member_entry_ids"]) != sorted(member_ids) or row["digest_text"] != digest:
                    db.execute(
                        "UPDATE theme_volumes SET title=?, digest_text=?, member_entry_ids=?, stale=0, "
                        "revision=revision+1, updated_at=? WHERE theme_id=?",
                        (title, digest, json.dumps(sorted(member_ids)), now, theme_id),
                    )
                    updated += 1
            else:
                owner = members[0].owner_actor or tenant.actor
                db.execute(
                    "INSERT INTO theme_volumes(theme_id,tenant_id,domain_id,owner_actor,title,digest_text,"
                    "member_entry_ids,drift_score,revision,stale,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,0,1,0,?,?)",
                    (theme_id, tenant.tenant_id, tenant.domain_id, owner, title, digest,
                     json.dumps(sorted(member_ids)), now, now),
                )
                built += 1
    metrics.counter("theme.built", built)
    metrics.counter("theme.updated", updated)
    output.update({"built": built, "updated": updated})
    return True


@unified_method("theme.list", 1, "data")
def theme_list(input, output, context, tenant, metrics, evolution) -> bool:
    """我的主题卷：视图内计算漂移（成员失效比例），超阈值标记 stale（懒惰级联）。"""
    store = context.deps["store"]
    rows = store.db.query(
        "SELECT * FROM theme_volumes WHERE tenant_id=? AND domain_id=? AND stale=0 ORDER BY updated_at DESC LIMIT 50",
        (tenant.tenant_id, tenant.domain_id),
    )
    volumes = []
    for raw in rows:
        volume = dict(raw)
        member_ids = json.loads(volume["member_entry_ids"])
        dead = 0
        for eid in member_ids:
            entry = store.entries.get(eid)
            if entry is None or entry.gray_forgotten or entry.valid_to or entry.stale:
                dead += 1
        drift = dead / len(member_ids) if member_ids else 1.0
        volume["drift_score"] = round(drift, 3)
        volume["stale"] = 1 if drift > _DRIFT_STALE_THRESHOLD else 0
        volumes.append(volume)
    output.update({"volumes": volumes})
    return True


@unified_method("theme.rebuild", 1, "orchestration")
@transactional
def theme_rebuild(input, output, context, tenant, metrics, evolution) -> bool:
    """stale 卷重算：成员失效超阈的卷 → 依当前语料重聚（血缘回连成员条目 id）。"""
    rebuilt: bool = theme_consolidate(input, output, context, tenant, metrics, evolution)
    return rebuilt
