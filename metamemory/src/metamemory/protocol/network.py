"""主体网络（chg-011 R3，ADR-011）：个体与组织表征之间的关联层。

边纪律：有类型、有同意状态、**永不携带记忆内容**——evidence 只含 id 与判定依据；
投影前实时复验同意与在册状态；人对人共同出现不做（人名跨租户消歧未解，ADR-003 纪律）。
member_of 边由 org 包事件驱动（ADR-009 最小分发），共同出现边由摄取管道派生+双边确认。
"""

from __future__ import annotations

import hashlib
import json
import re
import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_ADDR_KEYS = ("tenant_id", "domain_id", "actor")
_MAX_HOPS = 3
_MAX_NODES = 200


def _addr(value):
    if not isinstance(value, dict) or any(
        not isinstance(value.get(k), str) or not _ID.fullmatch(value[k]) for k in _ADDR_KEYS
    ):
        raise ValueError("主体地址需要 tenant_id/domain_id/actor")
    return json.dumps({k: value[k] for k in _ADDR_KEYS}, sort_keys=True)


def _load(value):
    return json.loads(value)


def _principal(tenant):
    return {k: getattr(tenant, k) for k in _ADDR_KEYS}


def _edge_id(edge_type: str, addr_a: str, addr_b: str) -> str:
    a, b = sorted((addr_a, addr_b))
    return "edge_" + hashlib.sha256(json.dumps([edge_type, a, b]).encode()).hexdigest()[:40]


def _edge_view(row):
    d = dict(row)
    d["addr_a"] = _load(d["addr_a"])
    d["addr_b"] = _load(d["addr_b"])
    d["evidence"] = _load(d["evidence"])
    return d


def _upsert_edge(db, edge_type: str, addr_a: str, addr_b: str, state: str,
                 a_consented: int, b_consented: int, evidence: dict, weight: float = 1.0) -> str:
    eid = _edge_id(edge_type, addr_a, addr_b)
    a, b = sorted((addr_a, addr_b))  # 边无方向：a<b 字典序规范化
    now = time.time()
    db.execute(
        "INSERT INTO subject_edges(edge_id,edge_type,addr_a,addr_b,state,a_consented,b_consented,"
        "evidence,weight,revision,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,1,?,?) "
        "ON CONFLICT(edge_id) DO UPDATE SET state=excluded.state, a_consented=excluded.a_consented, "
        "b_consented=excluded.b_consented, evidence=excluded.evidence, weight=excluded.weight, "
        "revision=subject_edges.revision+1, updated_at=excluded.updated_at",
        (eid, edge_type, a, b, state, a_consented, b_consented,
         json.dumps(evidence, ensure_ascii=False), weight, now, now),
    )
    return eid


# ---- 摄取管道派生：共同出现候选（组织注册名精确匹配）----


@unified_method("network.co_presence", 1, "data")
@transactional
def network_co_presence(input, output, context, tenant, metrics, evolution) -> bool:
    """条目实体命中他租户组织注册名 → candidate 边（发现侧已同意，等组织确认）。"""
    if context.session.get("credential_kind") == "task":
        output.update(candidates=0, reason="task_source_scope")
        return True
    store = context.deps["store"]
    db = store.db
    me = _addr(_principal(tenant))
    candidates = 0
    for entry_id in input.get("entry_ids") or []:
        entry = store.entries.get(entry_id)
        if entry is None or entry.tenant_id != tenant.tenant_id:
            continue
        text = (entry.object_value or "").lower()
        if not text:
            continue
        # 原文文本包含组织注册名（精确子串，不做模糊/语义）——NLP 实体面只认 ASCII，
        # 中文组织名只能从原文匹配；跨租户注册表=公开元数据（ADR-011 共同出现范围裁定）
        orgs = db.query(
            "SELECT tenant_id, org_domain, org_actor, name_canonical FROM orgs "
            "WHERE tenant_id!=? AND instr(?, name_canonical) > 0",
            (tenant.tenant_id, text),
        )
        for org in orgs:
            org_address = _addr({
                "tenant_id": org["tenant_id"], "domain_id": org["org_domain"], "actor": org["org_actor"]
            })
            if org_address == me:
                continue
            # 同意侧=发现者（排序后定位自身在哪一侧）；组织侧待确认
            a, b = sorted((me, org_address))
            discoverer_is_a = me == a
            _upsert_edge(
                db, "co_presence", me, org_address, "candidate",
                a_consented=1 if discoverer_is_a else 0,
                b_consented=0 if discoverer_is_a else 1,
                evidence={"basis": "org_name_text", "entry_id": entry.entry_id, "org_name": org["name_canonical"]},
            )
            if entry.entity_id and entry.subject and entry.subject.strip().lower() == org["name_canonical"]:
                db.execute(
                    "UPDATE entities SET entity_type='org' WHERE id=? AND (entity_type='' OR entity_type IS NULL)",
                    (entry.entity_id,),
                )
            candidates += 1
    output.update({"candidates": candidates})
    metrics.counter("network.co_presence_candidates", candidates)
    return True


# ---- org 成员事件订阅（ADR-009）：member_of 边与成员状态原子一致 ----


@unified_method("network.on_member_accepted", 1, "data")
def network_on_member_accepted(input, output, context, tenant, metrics, evolution) -> bool:
    db = context.deps["store"].db
    org_addr = _addr(input["org_address"])
    member_addr = _addr(input["member_address"])
    eid = _upsert_edge(
        db, "member_of", member_addr, org_addr, "active",
        a_consented=1, b_consented=1,
        evidence={"basis": "org_membership", "org_id": input["org_id"]},
    )
    output.update({"edge_id": eid})
    return True


@unified_method("network.on_member_revoked", 1, "data")
def network_on_member_revoked(input, output, context, tenant, metrics, evolution) -> bool:
    db = context.deps["store"].db
    org_addr = _addr(input["org_address"])
    member_addr = _addr(input["member_address"])
    eid = _edge_id("member_of", member_addr, org_addr)
    db.execute(
        "UPDATE subject_edges SET state='revoked', revision=revision+1, updated_at=? WHERE edge_id=?",
        (time.time(), eid),
    )
    output.update({"edge_id": eid})
    return True


# ---- 协议动词：pending / confirm / dismiss / query ----


def _my_addr_or_fail(tenant, evolution):
    try:
        return _addr(_principal(tenant))
    except ValueError as exc:
        evolution.fail("VALID_FAILED", str(exc))
        return None


@unified_method("network.pending", 1, "data")
def network_pending(input, output, context, tenant, metrics, evolution) -> bool:
    """待我确认的候选边（组织视角）：candidate 且 b 是我所在组织且未同意。"""
    me = _my_addr_or_fail(tenant, evolution)
    if me is None:
        return False
    db = context.deps["store"].db
    org_ids = [r["tenant_id"] for r in db.query(
        "SELECT tenant_id FROM org_members WHERE personal_actor=? AND state='accepted'", (tenant.actor,)
    )]
    pending = []
    for org_id in org_ids:
        org = db.query("SELECT org_domain, org_actor FROM orgs WHERE tenant_id=?", (org_id,))
        if not org:
            continue
        org_addr = _addr({"tenant_id": org_id, "domain_id": org[0]["org_domain"], "actor": org[0]["org_actor"]})
        rows = db.query(
            "SELECT * FROM subject_edges WHERE addr_b=? AND state='candidate' AND b_consented=0 "
            "ORDER BY updated_at DESC LIMIT 50",
            (org_addr,),
        )
        for row in rows:
            view = _edge_view(row)
            view["org_id"] = org_id
            pending.append(view)
    output.update({"pending": pending[:50]})
    return True


@unified_method("network.confirm", 1, "orchestration")
@transactional
def network_confirm(input, output, context, tenant, metrics, evolution) -> bool:
    """确认候选边（组织侧 owner/admin）：b 侧同意；双边同意 → active。"""
    edge_id = input.get("edge_id")
    if not isinstance(edge_id, str) or not edge_id.startswith("edge_"):
        evolution.fail("VALID_FAILED", "edge_id 非法")
        return False
    db = context.deps["store"].db
    rows = db.query("SELECT * FROM subject_edges WHERE edge_id=?", (edge_id,))
    if not rows:
        evolution.fail("VALID_FAILED", "ORG-4040: 边不存在")
        return False
    edge = dict(rows[0])
    if edge["edge_type"] != "co_presence":
        evolution.fail("VALID_FAILED", "该边类型无需确认")
        return False
    # 确认侧=边端点中的组织（调用者须为该组织 owner/admin）；排序后端点语义由注册表判定
    confirm_side = None
    for side in ("addr_a", "addr_b"):
        addr = _load(edge[side])
        org_row = db.query("SELECT tenant_id FROM orgs WHERE tenant_id=?", (addr["tenant_id"],))
        role_row = db.query(
            "SELECT role FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
            (addr["tenant_id"], tenant.actor),
        )
        if org_row and role_row and role_row[0]["role"] in ("owner", "admin"):
            confirm_side = side
            break
    if confirm_side is None:
        evolution.fail("VALID_FAILED", "ORG-4032: 需要边端点组织的 owner/admin 确认")
        return False
    if edge["state"] != "candidate":
        evolution.fail("VALID_FAILED", f"ORG-4091: 边状态 {edge['state']} 不可确认")
        return False
    with db.transaction(lock_key="edge:" + edge_id):
        side_letter = "a" if confirm_side == "addr_a" else "b"
        other_letter = "b" if side_letter == "a" else "a"
        state = "active" if edge[f"{other_letter}_consented"] else "candidate"
        db.execute(
            f"UPDATE subject_edges SET {side_letter}_consented=1, state=?, revision=revision+1, updated_at=? "
            "WHERE edge_id=?",
            (state, time.time(), edge_id),
        )
    context.deps["audit"].append(
        tenant.actor, "network.confirm", edge_id, tenant_id=tenant.tenant_id, detail={"state": state}
    )
    output.update({"edge_id": edge_id, "state": state})
    return True


@unified_method("network.dismiss", 1, "orchestration")
@transactional
def network_dismiss(input, output, context, tenant, metrics, evolution) -> bool:
    """否决候选边（组织侧 owner/admin）：candidate → expired（可被再次派生重新候选）。"""
    edge_id = input.get("edge_id")
    if not isinstance(edge_id, str) or not edge_id.startswith("edge_"):
        evolution.fail("VALID_FAILED", "edge_id 非法")
        return False
    db = context.deps["store"].db
    rows = db.query("SELECT * FROM subject_edges WHERE edge_id=?", (edge_id,))
    if not rows or rows[0]["state"] != "candidate":
        evolution.fail("VALID_FAILED", "ORG-4040: 候选边不存在或已处理")
        return False
    edge = dict(rows[0])
    confirm_side = None
    for side in ("addr_a", "addr_b"):
        addr = _load(edge[side])
        org_row = db.query("SELECT tenant_id FROM orgs WHERE tenant_id=?", (addr["tenant_id"],))
        role_row = db.query(
            "SELECT role FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
            (addr["tenant_id"], tenant.actor),
        )
        if org_row and role_row and role_row[0]["role"] in ("owner", "admin"):
            confirm_side = side
            break
    if confirm_side is None:
        evolution.fail("VALID_FAILED", "ORG-4032: 需要边端点组织的 owner/admin")
        return False
    with db.transaction(lock_key="edge:" + edge_id):
        db.execute(
            "UPDATE subject_edges SET state='expired', revision=revision+1, updated_at=? WHERE edge_id=?",
            (time.time(), edge_id),
        )
    context.deps["audit"].append(tenant.actor, "network.dismiss", edge_id, tenant_id=tenant.tenant_id, detail={})
    output.update({"edge_id": edge_id, "state": "expired"})
    return True


@unified_method("network.query", 1, "data")
def network_query(input, output, context, tenant, metrics, evolution) -> bool:
    """邻域多跳查询：遍历主体边+联系人+组织成员；投影无内容（ADR-011 边纪律）。"""
    me = _my_addr_or_fail(tenant, evolution)
    if me is None:
        return False
    hops = input.get("hops", 1)
    if not isinstance(hops, int) or not 1 <= hops <= _MAX_HOPS:
        evolution.fail("VALID_FAILED", f"hops 须为 1..{_MAX_HOPS}")
        return False
    allowed_types = input.get("edge_types")
    if allowed_types is not None and (
        not isinstance(allowed_types, list)
        or not allowed_types
        or any(t not in ("contact", "member_of", "co_presence") for t in allowed_types)
    ):
        evolution.fail("VALID_FAILED", "edge_types 非法")
        return False
    db = context.deps["store"].db
    frontier = {me}
    seen = {me}
    edges_out: list[dict] = []
    seen_edges = set()
    for _ in range(hops):
        next_frontier = set()
        for addr in list(frontier):
            for row in db.query(
                "SELECT * FROM subject_edges WHERE (addr_a=? OR addr_b=?) AND state IN ('active','candidate')",
                (addr, addr),
            ):
                if row["edge_id"] in seen_edges or len(edges_out) >= _MAX_NODES:
                    continue
                # 遍历用原始 JSON 串（frontier 统一字符串）；投影用解析视图
                other = row["addr_b"] if row["addr_a"] == addr else row["addr_a"]
                seen_edges.add(row["edge_id"])
                edge = _edge_view(row)
                if allowed_types and edge["edge_type"] not in allowed_types:
                    continue
                edges_out.append(edge)
                if other not in seen:
                    seen.add(other)
                    next_frontier.add(other)
            for row in db.query(
                "SELECT relationship_id, party_a, party_b, state FROM social_relationships "
                "WHERE (party_a=? OR party_b=?) AND state='accepted'",
                (addr, addr),
            ):
                other_raw = row["party_b"] if row["party_a"] == addr else row["party_a"]
                other = _load(other_raw)
                if other in seen:
                    continue
                seen.add(other)
                next_frontier.add(other_raw)
                if len(edges_out) < _MAX_NODES:
                    edges_out.append({
                        "edge_id": row["relationship_id"], "edge_type": "contact",
                        "addr_a": _load(row["party_a"]), "addr_b": other, "state": row["state"],
                        "weight": 1.0,
                    })
        frontier = next_frontier
        if len(edges_out) >= _MAX_NODES:
            break
    output.update({"nodes": len(seen), "edges": edges_out[:_MAX_NODES], "hops": hops})
    return True


@unified_method("entity.reclassify", 1, "orchestration")
@transactional
def entity_reclassify(input, output, context, tenant, metrics, evolution) -> bool:
    """实体人工改判（human_only）：类型学 person/org/project/thing/location/event；空串=回弃权。"""
    entity_id = input.get("entity_id")
    entity_type = input.get("entity_type")
    taxonomy = ("person", "org", "project", "thing", "location", "event", "")
    if not isinstance(entity_id, str):
        evolution.fail("VALID_FAILED", "entity_id 非法")
        return False
    if entity_type not in taxonomy:
        evolution.fail("VALID_FAILED", "entity_type 须在 person/org/project/thing/location/event 内")
        return False
    rows = context.deps["store"].db.query(
        "SELECT tenant_id, entity_type FROM entities WHERE id=?", (entity_id,)
    )
    if not rows or rows[0]["tenant_id"] != tenant.tenant_id:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 实体不在当前身份范围")
        return False
    context.deps["store"].db.execute(
        "UPDATE entities SET entity_type=? WHERE id=?", (entity_type, entity_id)
    )
    _audit = context.deps.get("audit")
    if _audit is not None:
        _audit.append(tenant.actor, "entity.reclassify", entity_id,
                      tenant_id=tenant.tenant_id, detail={"entity_type": entity_type,
                                                          "previous": rows[0]["entity_type"]})
    output.update({"entity_id": entity_id, "entity_type": entity_type})
    return True
