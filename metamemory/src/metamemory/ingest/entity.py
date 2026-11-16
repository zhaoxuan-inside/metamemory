"""实体统一（ADR-003 #3 第三级）：match / new / abstain，弃权=新建。

subject 归一解析：别名 0 命中=新建实体；1 命中=match（条目挂实体，同实体图扩散可达）；
多命中=abstain（歧义）——按原语弃权=新建（保守：歧义别名绝不强行合并），歧义留审计。
条目与实体以 entity_id 关联；同实体条目经 graph 路多跳可达（多跳检索的实体面）。
"""

from __future__ import annotations

from metamemory_framework.container.signature import unified_method

from ..domain.models import AssociationEdge
from ..domain.repository import transactional


@unified_method("ingest.resolve_entities", 1, "data")
@transactional
def resolve_entities(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """对本次入库条目做实体归一：三态判定 + entity_id 落点 + 实体边（无依据不建边）。"""
    if context.session.get("credential_kind") == "task":
        output.update(entities_matched=0, entities_created=0, entities_abstained=0, reason="task_source_scope")
        metrics.counter("entity.skipped_source_scope")
        return True
    store = context.deps["store"]
    matched, created, abstained = 0, 0, 0
    for entry_id in input.get("entry_ids") or []:
        entry = store.entries.get(entry_id)
        if entry is None or entry.tenant_id != tenant.tenant_id or not entry.subject or entry.entity_id:
            continue
        state, hits = store.resolve_entity(entry.subject, tenant.tenant_id)
        if state == "match":
            entity = hits[0]
            entity.mention_count += 1
            store.save_entity(entity)
            matched += 1
        elif state == "abstain":
            # 弃权=新建（ADR-003 原语）：歧义别名不强行合并，保守新建并留审计
            entity = store.create_entity(tenant.tenant_id, entry.subject)
            store.link_alias(entity, entry.subject)
            abstained += 1
            audit = context.deps.get("audit")
            if audit is not None:
                audit.append(
                    tenant.actor,
                    "entity.abstain",
                    entity.entity_id,
                    tenant_id=tenant.tenant_id,
                    detail={"ambiguous_alias": entry.subject, "candidates": [h.entity_id for h in hits]},
                )
        else:  # new
            entity = store.create_entity(tenant.tenant_id, entry.subject)
            store.link_alias(entity, entry.subject)
            created += 1
        entry.entity_id = entity.entity_id
        persist = getattr(store, "set_entry_entity", None)
        if persist is not None:
            persist(entry)
        else:
            store.add_entry(entry)
        # 实体边：条目→实体（证据=归一判定；图扩散同实体多跳的数据面）
        store.add_edge(
            AssociationEdge(
                edge_id=store.next_id("edge"),
                edge_type="entity",
                src_id=entry.entry_id,
                dst_id=entity.entity_id,
                evidence={"rule": "entity_resolution", "state": state},
            )
        )
    output.update({"entities_matched": matched, "entities_created": created, "entities_abstained": abstained})
    metrics.counter("entity.match", matched)
    metrics.counter("entity.new", created)
    metrics.counter("entity.abstain", abstained)
    return True
