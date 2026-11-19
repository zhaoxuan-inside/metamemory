"""实体合并治理（chg-012 R1）：人工判定的实体合并/撤销——消歧的治理面。

三段消歧（规则→嵌入候选→批量 LLM 裁决）中，本模块承载第三段的"人裁"出口与撤销面：
自动段产出的 merged 候选与人工合并共用同一 link 账本；撤销沿血缘级联重算（stale 下游）。
规则段（组织注册名/别名精确）已由摄取管道实现；嵌入候选段依赖配置嵌入，另立增量。
"""

from __future__ import annotations

import json
import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional


def _audit(context, tenant, action, ref, detail):
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(tenant.actor, action, ref, tenant_id=tenant.tenant_id, detail=detail)


def _entity(context, tenant, entity_id):
    rows = context.deps["store"].db.query(
        "SELECT * FROM entities WHERE id=? AND tenant_id=?", (entity_id, tenant.tenant_id)
    )
    return dict(rows[0]) if rows else None


@unified_method("entity.merge", 1, "orchestration")
@transactional
def entity_merge(input, output, context, tenant, metrics, evolution) -> bool:
    """合并两个实体（human_only）：alias 归并+条目重定向+link 账本+血缘 stale。"""
    entity_id, other_id = input.get("entity_id"), input.get("other_entity_id")
    if not isinstance(entity_id, str) or not isinstance(other_id, str) or entity_id == other_id:
        evolution.fail("VALID_FAILED", "entity_id/other_entity_id 非法或相同")
        return False
    store = context.deps["store"]
    entity, other = _entity(context, tenant, entity_id), _entity(context, tenant, other_id)
    if entity is None or other is None:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 实体不在当前身份范围")
        return False
    canonical, merged_away = (entity, other) if entity["mention_count"] >= other["mention_count"] else (other, entity)
    now = time.time()
    import secrets

    link_id = "lnk_" + secrets.token_hex(16)
    db = store.db
    with db.transaction(lock_key="entity:" + canonical["id"]):
        db.execute(
            "INSERT INTO entity_links(link_id,tenant_id,entity_id,other_entity_id,status,basis,evidence,"
            "revision,created_at) VALUES(?,?,?,?,'merged',?,?,1,?)",
            (link_id, tenant.tenant_id, canonical["id"], merged_away["id"], str(input.get("basis") or "manual"),
             json.dumps({"merged_name": merged_away["canonical_name"]}, ensure_ascii=False), now),
        )
        db.execute(
            "UPDATE entity_aliases SET entity_id=? WHERE entity_id=?", (canonical["id"], merged_away["id"])
        )
        db.execute(
            "UPDATE memory_entries SET entity_id=?, stale=1 WHERE entity_id=?", (canonical["id"], merged_away["id"])
        )
        db.execute("DELETE FROM entities WHERE id=?", (merged_away["id"],))
    _audit(context, tenant, "entity.merge", canonical["id"],
           {"merged_away": merged_away["id"], "link_id": link_id, "basis": str(input.get("basis") or "manual")})
    metrics.counter("entity.merged")
    output.update({"canonical": canonical["id"], "merged_away": merged_away["id"], "link_id": link_id})
    return True


@unified_method("entity.merge_undo", 1, "orchestration")
@transactional
def entity_merge_undo(input, output, context, tenant, metrics, evolution) -> bool:
    """撤销合并（human_only）：link 账本回放——实体重建+条目回迁+血缘 stale（错的合并必须可撤销且可追溯）。"""
    link_id = input.get("link_id")
    if not isinstance(link_id, str):
        evolution.fail("VALID_FAILED", "link_id 非法")
        return False
    store = context.deps["store"]
    db = store.db
    rows = db.query("SELECT * FROM entity_links WHERE link_id=? AND tenant_id=? AND status='merged'",
                    (link_id, tenant.tenant_id))
    if not rows:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 合并记录不存在或已撤销")
        return False
    link = dict(rows[0])
    canonical_id, merged_id = link["entity_id"], link["other_entity_id"]
    canonical = _entity(context, tenant, canonical_id)
    if canonical is None:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 主实体已被删除，撤销需人工重建")
        return False
    evidence = json.loads(link["evidence"] or "{}")
    db = store.db
    with db.transaction(lock_key="entity:" + canonical_id):
        db.execute(
            "INSERT INTO entities(id,tenant_id,canonical_name,entity_type,mention_count,created_at) "
            "VALUES(?,?,?,'',0,?) ON CONFLICT(id) DO NOTHING",
            (merged_id, tenant.tenant_id, evidence.get("merged_name") or "已撤销合并实体", now_iso()),
        )
        db.execute(
            "UPDATE memory_entries SET entity_id=?, stale=1 WHERE entity_id=?", (merged_id, canonical_id)
        )
        db.execute("UPDATE entity_links SET status='undone', revision=revision+1 WHERE link_id=?", (link_id,))
    _audit(context, tenant, "entity.merge_undo", link_id, {"canonical": canonical_id, "restored": merged_id})
    metrics.counter("entity.merge_undone")
    output.update({"link_id": link_id, "restored": merged_id})
    return True


def now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()
