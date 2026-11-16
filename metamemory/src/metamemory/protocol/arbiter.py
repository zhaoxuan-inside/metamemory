"""VisionArbiter：视野裁决器，一切读取路径的唯一裁决点（公理 6，无特殊通道）。

三级：coarse_filter（租户+档位粗筛）→ fine_check（规则精裁）→ purpose_gate（公开层
目的闸，约束 16：发布者允许目的集 × 查询者声明目的，不匹配不放行）。
"""

from __future__ import annotations

from metamemory_framework.container.signature import unified_method

from .authorization import AuthzRegistry

_OPEN_LEVELS = ("L4", "L5")


def _denied(candidate: dict, reason: str, denials: list) -> None:
    denials.append({"memory_id": candidate.get("memory_id"), "reason": reason})


@unified_method("arbiter.coarse_filter", 1, "data")
def coarse_filter(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-023：裁决粗筛——scope 三重搜索面（ADR 15）：self 自己 / network 他人 / public 公共。

    self：仅本租户（含授权引用他人单条）；network：本租户 + 授权 + 已发布开放面；
    public：仅已发布开放面（L4/L5，目的闸在下一级）。
    """
    querier = input["querier"]
    authz: AuthzRegistry = input["authz"]
    scope = input.get("scope", "self")
    allowed: list[dict] = []
    denials: list[dict] = []
    for candidate in input["candidates"]:
        same_tenant = candidate.get("tenant_id") == querier["tenant_id"]
        published_open = candidate.get("visibility") in _OPEN_LEVELS and candidate.get("published")
        granted = (
            authz.active_for(
                querier.get("actor", ""),
                candidate.get("memory_id", ""),
                querier.get("tenant_id", ""),
                candidate.get("tenant_id", ""),
                input.get("declared_purpose"),
                candidate.get("domain_id", ""),
                querier.get("domain_id", ""),
            )
            is not None
        )
        if scope == "public":
            if published_open:
                allowed.append(candidate)
            else:
                _denied(candidate, "NOT_PUBLIC", denials)
        elif scope == "network":
            if same_tenant or published_open or granted:
                allowed.append(candidate)
            else:
                _denied(candidate, "TENANT_SCOPE", denials)
        else:  # self（默认）：自己 + 授权引用
            if same_tenant or granted:
                allowed.append(candidate)
            else:
                _denied(candidate, "TENANT_SCOPE", denials)
    output.update({"allowed": allowed, "denials": denials})
    return True


@unified_method("arbiter.fine_check", 1, "data")
def fine_check(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-024：精裁——撤回/过期拦截、L1 出域拦截、注入疑产物强制 L1、数据化规则（vision_rules）。

    规则即数据（选型 #12，json-logic）：deny 规则命中即拒——裁决策略演化不改代码；
    规则缺失=基线谓词生效（fail-closed 只能收紧）。
    """
    querier = input["querier"]
    allowed: list[dict] = []
    denials: list[dict] = []
    rules = _load_vision_rules(context)
    for candidate in input["candidates"]:
        level = "L1" if candidate.get("injected_suspect") else candidate.get("visibility", "L1")
        if level == "L1" and (
            candidate.get("domain_id") != querier.get("domain_id")
            or candidate.get("tenant_id") != querier.get("tenant_id")
        ):
            _denied(candidate, "L1_DOMAIN_ONLY", denials)
            continue
        if candidate.get("revoked"):
            _denied(candidate, "AUTHZ_REVOKED", denials)
            continue
        rule_hit = _evaluate_deny_rules(rules, candidate, querier)
        if rule_hit is not None:
            _denied(candidate, rule_hit, denials)
            continue
        allowed.append({**candidate, "visibility": level})
    output.update({"allowed": allowed, "denials": denials})
    return True


def _load_vision_rules(context) -> list[dict]:
    """读取启用的 deny 规则（数据面；full 档由 vision_rules 表/规则引擎承载）。"""
    store = context.deps.get("store") if context is not None else None
    db = getattr(store, "db", None)
    if db is None:
        return []
    rows = db.query("SELECT id, domain_id, rule FROM vision_rules WHERE enabled=1")
    return [dict(row) for row in rows]


def _evaluate_deny_rules(rules: list[dict], candidate: dict, querier: dict) -> str | None:
    """逐条求值 json-logic deny 规则：命中返回规则标识（GOV/RULE），未命中 None。"""
    if not rules:
        return None
    from metamemory_framework.engine.executor import JsonLogicLite

    logic = JsonLogicLite()
    data = {"candidate": candidate, "querier": querier}
    for rule in rules:
        if rule["domain_id"] not in ("*", candidate.get("domain_id")):
            continue
        parsed = _safe_parse(rule["rule"])
        if parsed is None:
            return f"RULE_INVALID_{rule['id']}"
        try:
            if logic.evaluate(parsed, data):
                return f"RULE_{rule['id']}"
        except Exception:
            return f"RULE_INVALID_{rule['id']}"
    return None


def _safe_parse(rule_text):
    """规则录入面（API/控制台）已做 JSON 校验；此处兜底返回 None=规则跳过。"""
    import json

    try:
        return json.loads(rule_text)
    except (json.JSONDecodeError, TypeError):
        return None


@unified_method("arbiter.purpose_gate", 1, "data")
def purpose_gate(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-025：公开层目的闸——目的字段是裁决谓词不是记录项（约束 16/G1）。"""
    declared = input.get("declared_purpose")
    allowed: list[dict] = []
    denials: list[dict] = []
    for candidate in input["candidates"]:
        if candidate.get("visibility") not in ("L4", "L5"):
            allowed.append(candidate)
            continue
        if not declared:
            _denied(candidate, "PURPOSE_REQUIRED", denials)
        elif declared in candidate.get("published_purposes", []):
            allowed.append(candidate)
        else:
            _denied(candidate, "PURPOSE_MISMATCH", denials)
    output.update({"allowed": allowed, "denials": denials})
    return True


@unified_method("arbiter.decide", 1, "orchestration")
def arbiter_decide(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-026：唯一裁决入口（粗筛→精裁→目的闸）；放行结果写审计流。"""
    from .access import may_read, may_read_raw

    current: list[dict] = []
    denials: list[dict] = []
    for candidate in input["candidates"]:
        allowed = (
            may_read_raw(context, tenant, candidate["episode_id"])
            if "segment_id" in candidate
            else may_read(
                context,
                tenant,
                candidate.get("memory_id", ""),
                input.get("declared_purpose", "search"),
                input.get("scope", "network"),
            )
        )
        if allowed:
            current.append(candidate)
        else:
            _denied(candidate, "MEMORY_LAYER_DENIED", denials)
    stages: tuple = (
        (coarse_filter, {"scope": input.get("scope", "self")}),
        (fine_check, {}),
        (purpose_gate, {"declared_purpose": input.get("declared_purpose")}),
    )
    for stage, extra in stages:
        result: dict = {}
        stage(
            {**input, "candidates": current, **extra},
            result,
            context,
            tenant,
            metrics,
            evolution,
        )
        current = result.get("allowed", [])
        denials += result.get("denials", [])
    metrics.counter("arbiter.allowed", len(current))
    metrics.counter("arbiter.denied", len(denials))
    audit = context.deps.get("audit") if context is not None else None
    audit_ref = f"audit:{tenant.trace_id}" if tenant is not None else "audit:n/a"
    if audit is not None:  # 裁决放行写审计流（公理 6：唯一裁决点，全量不采样）
        record = audit.append(
            tenant.actor if tenant is not None else "system",
            "arbiter.decide",
            audit_ref,
            tenant_id=getattr(tenant, "tenant_id", None),
            detail={
                "allowed": len(current),
                "denials": [d.get("reason") for d in denials],
            },
        )
        audit_ref = record.get("record_hash", audit_ref)
    output.update({"allowed": current, "denials": denials, "audit_ref": audit_ref})
    return True
