"""Memory API 门面（I-027/I-028）：add/search 两动词——业务层唯一 import 面（ADR 16）。

add：计量→幂等→快通道→同事务入队（202 受理语义）；
search：五路召回→RRF 融合→VisionArbiter 裁决→预算组装（key 即查询者）。
"""

from __future__ import annotations

from metamemory_framework.container.signature import unified_method
from metamemory_framework.container.types import Evolution

from ...config import config_section, processing_mode
from ..ingest.extract import route_score  # noqa: F401  （注册管道步骤）
from ..ingest.fastpath import fastpath_store  # noqa: F401
from ..ingest.organize import organize_links  # noqa: F401
from ..ingest.steps import (  # noqa: F401
    dedupe_route,
    normalize_event,
    pre_gate,
    segment_units,
    select_worthiness,
)
from ..query.express import budget_pack
from ..query.fusion import rrf_fuse
from ..query.recall import grep_raw, query_recall
from ..query.rerank import rerank  # noqa: F401  （注册精排步骤）
from .arbiter import arbiter_decide
from .authorization import AuthzRegistry


@unified_method("protocol.add", 1, "orchestration")
def protocol_add(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-027：接收信息——受理即落袋（快通道）+ ingest 流程任务式受理。"""
    store = context.deps["store"]
    with store.db.transaction(lock_key="accept:" + tenant.tenant_id):
        return _accept_add(input, output, context, tenant, metrics, evolution)


def _accept_add(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    quota_cfg = context.config.get("quota") or {}
    quota = int(quota_cfg.get("max_pending_events", context.config.get("max_pending_events", 10_000)))
    engine = context.deps["engine"]
    if engine.journal is not None:
        pending = engine.journal.db.query(
            "SELECT COUNT(*) AS n FROM tasks WHERE tenant_id=? AND status IN ('pending','running','waiting')",
            (tenant.tenant_id,),
        )[0]["n"]
    else:
        pending = sum(t["status"] in ("pending", "running", "waiting") for t in engine.tasks.values())
    store = context.deps["store"]
    event = input.get("event") or {}
    replay = store.find_episode(tenant.tenant_id, tenant.domain_id, event.get("source_uri", ""))
    if pending >= quota and replay is None:
        evolution.fail("QUOTA_EXCEEDED", "写入配额封顶（配额即 COGS 上界）", retryable=True)
        metrics.counter("add.quota_blocked")
        return False
    fastpath: dict = {}
    if not fastpath_store({"event": input["event"]}, fastpath, context, tenant, metrics, evolution):
        evolution.push_cause("fastpath_store", evolution)
        return False
    engine = context.deps["engine"]
    selected_mode = processing_mode(context.config)
    source = store.episodes[fastpath["episode_id"]]
    local_for_privacy = (
        source.memory_layer != "factual" and context.config.get("processing", {}).get("mode", "auto") == "auto"
    )
    browser = context.session.get("credential_kind") == "browser"
    if local_for_privacy or browser:
        selected_mode = "nlp"
    pipeline = context.deps["flows"]["nlp" if selected_mode == "nlp" else "ingest"]
    from copy import deepcopy

    snapshot = deepcopy(context.config)
    if local_for_privacy or browser:
        snapshot["processing"]["mode"] = "nlp"
    if "inference" in snapshot:
        snapshot["inference"].pop("api_key", None)
    params = {
        "_identity": __import__("metamemory.memory.protocol.access", fromlist=["principal"]).principal(context, tenant),
        "episode_id": fastpath["episode_id"],
        "normalized": {
            **{k: input["event"][k] for k in ("source_uri", "content", "actor", "occurred_at")},
            "topics": input["event"].get("topics", []),
        },
        "event": input["event"],
    }
    key = f"{tenant.tenant_id}:{tenant.domain_id}:{input['event']['source_uri']}"
    if browser:
        task_id = context.deps["jobs"].submit(pipeline, params, params["_identity"], source, snapshot, key)
    else:
        task_id = engine.submit(
            pipeline, params=params, tenant_id=tenant.tenant_id, idempotency_key=key, config_snapshot=snapshot
        )
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(
            tenant.actor,
            "memory.add",
            input["event"]["source_uri"],
            tenant_id=tenant.tenant_id,
            detail={"task_id": task_id},
        )
    ledger = context.deps.get("metering")
    if ledger is not None and not fastpath.get("replayed"):
        ledger.record(tenant.tenant_id, "storage.events", 1, source="protocol.add")
    metrics.counter("add.accepted")
    output.update(
        {
            "task_id": task_id,
            "processing_mode": selected_mode,
            "status_url": f"/v1/tasks/{task_id}/events",
            "sse_url": f"/v1/tasks/{task_id}/events",
            "fastpath": {"stored": True, "latency_ms": fastpath.get("latency_ms")},
            "idempotency": {"replayed": bool(fastpath.get("replayed"))},
        }
    )
    return True


@unified_method("protocol.search", 1, "orchestration")
def protocol_search(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-028：查询信息——召回→融合→裁决→组装；结果集由视野铁律决定（ADR 15）。

    mode=grep：原文层捞回通道（owner-only，不经公开面；仍落审计）。
    """
    input = {"scope": "network", "purpose": "search", **input}
    if (
        not isinstance(input.get("query"), str)
        or not input["query"].strip()
        or len(input["query"]) > 8192
        or input.get("scope", "self") not in ("self", "network", "public")
        or input.get("mode", "fused") not in ("fused", "grep")
    ):
        evolution.fail("VALID_FAILED", "查询文本、范围或模式非法")
        return False
    for field, maximum in (("top_k", 50), ("token_budget", 65536)):
        if field in input and (type(input[field]) is not int or not 1 <= input[field] <= maximum):
            evolution.fail("VALID_FAILED", f"{field} 必须在 1..{maximum} 内")
            return False
    if input.get("mode") == "grep":
        grep_out: dict = {}
        grep_raw({"query": input["query"]}, grep_out, context, tenant, metrics, evolution)
        guarded: dict = {}
        arbiter_decide(
            {
                "candidates": [
                    {
                        **hit,
                        "memory_id": hit["segment_id"],
                        "content": hit["text"],
                        "tenant_id": tenant.tenant_id,
                        "domain_id": tenant.domain_id,
                        "visibility": "L1",
                    }
                    for hit in grep_out.get("grep_hits", [])
                ],
                "querier": _querier(tenant),
                "authz": _authz(context),
            },
            guarded,
            context,
            tenant,
            metrics,
            evolution,
        )
        output["items"] = [
            {k: c[k] for k in ("episode_id", "segment_id", "span", "text", "source_uri")} for c in guarded["allowed"]
        ]
        output["denials"] = guarded["denials"]
        output["unanswered"] = {"reason": "NO_MATCH"} if not output["items"] else None
        audit = context.deps.get("audit")
        if audit is not None:
            audit.append(
                tenant.actor,
                "search.grep",
                input["query"][:128],
                tenant_id=tenant.tenant_id,
                detail={"hits": len(output["items"])},
            )
        metrics.counter("search.served")
        return True
    recall_out: dict = {}
    if not query_recall(
        {
            "query": input["query"],
            "episode_ref": input.get("episode_ref"),
            "intent": input.get("intent"),
            "since": input.get("since"),
            "scope": input.get("scope", "self"),
            "purpose": input.get("purpose"),
        },
        recall_out,
        context,
        tenant,
        metrics,
        evolution,
    ):
        evolution.push_cause("query_recall", evolution)
        return False
    policy_input = {
        "querier": _querier(tenant),
        "authz": _authz(context),
        "declared_purpose": input.get("purpose"),
        "scope": input.get("scope", "self"),
    }
    # 自定义 deny 规则在任何内容发送给外部重排模型前执行。
    authorized: dict = {}
    arbiter_decide(
        {**policy_input, "candidates": recall_out["candidates"]}, authorized, context, tenant, metrics, evolution
    )
    allowed_by_id = {c["memory_id"]: c for c in authorized["allowed"]}
    ranked_lists = {path: [mid for mid in ids if mid in allowed_by_id] for path, ids in recall_out["paths"].items()}
    fused: dict = {}
    rrf_fuse({"ranked_lists": ranked_lists}, fused, context, tenant, metrics, evolution)
    context.session["model_record_ids"] = list(allowed_by_id)
    rerank(
        {
            "query": input["query"],
            "fused": fused.get("fused", []),
            "contents": {mid: c["content"] for mid, c in allowed_by_id.items()},
        },
        fused,
        context,
        tenant,
        metrics,
        evolution,
    )
    # 从数据库重新读取可读集合：撤回/删除/降档在长时模型调用期间发生也不再出站。
    from ..domain.search import SearchRepository
    from ..query.recall import _candidate
    from .access import external_view, is_owner, scope_for

    repo = SearchRepository(context.deps["store"], scope_for(context, tenant, input["scope"], input["purpose"]))
    current = {e.entry_id: _candidate(e, 0.0) for e in repo.by_ids(list(allowed_by_id))}
    from ..query.recall import annotate_candidates

    annotate_candidates(context.deps["store"], list(current.values()))
    purposes = repo.published_purposes(list(current))
    for mid, candidate in current.items():
        if mid in purposes:
            candidate.update(published=True, published_purposes=purposes[mid])
    ranked = [_decorate(current[f["memory_id"]], fused) for f in fused.get("fused", []) if f["memory_id"] in current]
    arb_out: dict = {}
    arbiter_decide({**policy_input, "candidates": ranked}, arb_out, context, tenant, metrics, evolution)
    top_k = max(1, min(int(input.get("top_k", config_section(context, "recall")["top_k"])), 50))
    packed: dict = {}
    budget_pack(
        {
            "items": arb_out.get("allowed", [])[:top_k],
            "token_budget": input.get("token_budget", config_section(context, "recall")["token_budget"]),
        },
        packed,
        context,
        tenant,
        metrics,
        evolution,
    )
    _touch_recalled(context, packed.get("packed") or [])  # 检索命中重置再巩固窗口锚点（数据流不变式⑤）
    items = packed.get("packed", [])
    if input.get("verify"):  # API-004 精确验证模式：逐条附 NLI 判定与引文证据
        _attach_verification(items, input["query"], context, tenant, metrics)
    output["items"] = [
        item if is_owner(context, tenant, context.deps["store"].entries[item["memory_id"]]) else external_view(item)
        for item in items
    ]
    output["denials"] = []
    output["unanswered"] = {"reason": "NO_MATCH"} if not packed.get("packed") else None
    audit = context.deps.get("audit")  # 读取路径审计：全量不采样（US-7）
    if audit is not None:
        audit.append(
            tenant.actor,
            "search.served",
            input["query"][:128],
            tenant_id=tenant.tenant_id,
            detail={"allowed": len(output["items"]), "denied": len(output["denials"])},
        )
    ledger = context.deps.get("metering")
    if ledger is not None:
        ledger.record(tenant.tenant_id, "search.served", 1, source="protocol.search")
    metrics.counter("search.served")
    return True


def _attach_verification(items: list, query: str, context, tenant, metrics) -> None:
    """精确验证：断言（query 即断言）对每条内容做 NLI，附引文证据。

    网关缺席 = 逐条显式标注 unavailable（不静默伪装成已验证；检索本体不受影响）。
    """
    from ..ingest.extract import verify_entailment

    for item in items:
        verdict: dict = {}
        try:
            verify_entailment(
                {"atom_text": query, "span_text": item.get("content", "")},
                verdict,
                context,
                tenant,
                metrics,
                Evolution(),
            )
            item["entailment"] = {
                "verdict": verdict.get("verdict"),
                "confidence": verdict.get("confidence"),
                "anchor": item.get("span"),
            }
        except Exception as exc:  # DependencyError（网关缺席/故障）→ 显式标注
            item["entailment"] = {"verdict": "unavailable", "reason": type(exc).__name__}


def _touch_recalled(context, packed: list) -> None:
    """检索命中写回：last_recall_at=now（再巩固窗口 72h 起算），经 store 写穿。"""
    import time

    store = context.deps.get("store")
    touch = getattr(store, "touch_entry", None)
    if touch is None:
        return
    for item in packed:
        entry = store.entries.get(item.get("memory_id", ""))
        if entry is not None:
            entry.last_recall_at = time.time()
            touch(entry)


def _decorate(candidate: dict, fused: dict) -> dict:
    scores = {f["memory_id"]: f["fusion_score"] for f in fused.get("fused", [])}
    return {**candidate, "fusion_score": scores.get(candidate["memory_id"], 0.0)}


def _querier(tenant) -> dict:
    return {"tenant_id": tenant.tenant_id, "domain_id": tenant.domain_id, "actor": tenant.actor}


def _authz(context) -> AuthzRegistry:
    authz: AuthzRegistry = context.deps["authz"]
    return authz
