"""提取/锚定/忠实校验/四态路由（I-018~I-021）。

硬约束：无引文不记忆（锚定失败→abstain 转复核，不静默）；四态=提取/折叠/留原文/
abstain（约束 15：判不了是合法结论，禁默认落置）；注入疑段落置信强制封顶。
M2 理解闭环：NLI 忠实校验走网关 LLM 裁判（ADR-006 唯一路径，llm_calls 缓存幂等）；
裁判输出解析失败 = ContractViolation → 复核（禁启发式兜底，禁静默降质）。
"""

from __future__ import annotations

import json

from metamemory_framework.container.policy import ContractViolation, DependencyError
from metamemory_framework.container.signature import unified_method
from metamemory_framework.container.types import Evolution

from ...signals import DecisionRule, DecisionTable, SignalHit

NLI_NODE = "ingest.verify_entailment"


@unified_method("ingest.extract_deep", 1, "orchestration")
def extract_deep(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-018：深提取编排——强模型命题化；调用缓存命中直接回填（A7 幂等重放不重复付费）。"""
    provider = context.deps.get("inference")
    if provider is None:
        evolution.fail("PROVIDER_MISSING", "推理网关未装配")
        return False
    prompt = _build_prompt(input.get("selected") or input.get("segments") or [])
    response = _complete_cached(context, metrics, provider, prompt)
    ledger = context.deps.get("metering")
    if ledger is not None and response.get("tokens") and not response.get("_cache_hit"):
        ledger.record(tenant.tenant_id, "llm.tokens", response["tokens"], source="ingest.extract_deep")
    atoms = response.get("atoms")
    if ledger is not None and atoms:
        ledger.record(tenant.tenant_id, "extract.atoms", len(atoms), source="ingest.extract_deep")
    if atoms is None:
        try:
            atoms = json.loads(response.get("text") or "null")
        except (json.JSONDecodeError, TypeError) as exc:
            raise ContractViolation("extract_response_invalid_json") from exc
    if not isinstance(atoms, list) or any(
        not isinstance(atom, dict)
        or any(
            not isinstance(atom.get(key), str) or not atom[key].strip()
            for key in ("text", "subject", "predicate", "quote", "entry_type")
        )
        for atom in atoms
    ):
        raise ContractViolation("extract_response_invalid_atoms")
    episode_content = input.get("normalized", {}).get("content", "")
    worthiness_map = {s["text"]: s for s in input.get("selected") or []}
    candidates = [_enrich(atom, episode_content, worthiness_map, context, tenant, metrics) for atom in atoms]
    output["atom_candidates"] = candidates
    output["candidates"] = candidates
    metrics.counter("extract.candidates", len(candidates))
    return True


def _complete_cached(context, metrics, provider, prompt: str) -> dict:
    """推理调用经 CallCache：键 = (step, input_hash, prompt_version)；未装配缓存时直连。"""
    cache = context.deps.get("call_cache")
    if cache is None:
        direct: dict = provider.complete({"task": "extract", "prompt": prompt})
        return direct
    input_hash = cache.input_hash(prompt)
    prompt_version = (context.config.get("inference") or {}).get("prompt_version", "v1")
    cached = cache.lookup("ingest.extract_deep", input_hash, prompt_version)
    if cached is not None:
        metrics.counter("llm_cache_hit")
        return {**{k: v for k, v in cached.items() if k != "cached_at"}, "_cache_hit": True}
    response = provider.complete({"task": "extract", "prompt": prompt})
    if "atoms" in response or "text" in response:
        cache.store("ingest.extract_deep", input_hash, prompt_version, response)
    completed: dict = response
    return completed


def _enrich(atom: dict, episode_content: str, worthiness_map: dict, context, tenant, metrics) -> dict:
    """逐原子补引文锚点与 NLI 判定（锚定/校验下沉为步骤，提取只做编排）。"""
    anchor: dict = {}
    anchor_span(
        {"quote": atom.get("quote") or atom["text"], "episode_content": episode_content},
        anchor,
        None,
        tenant,
        metrics,
        Evolution(),
    )
    span_text = ""
    if anchor.get("anchored"):
        span_text = episode_content[anchor["span"][0] : anchor["span"][1]]
    verdict: dict = {"verdict": "neutral", "confidence": 0.0}
    if anchor.get("anchored"):  # 无锚点不校验（路由层先按 NO_ANCHOR 弃权）
        verify_entailment(
            {"atom_text": atom["text"], "span_text": span_text}, verdict, context, tenant, metrics, Evolution()
        )
    quote = atom["quote"]
    source: dict = next((value for text, value in worthiness_map.items() if quote in text), {})
    return {
        **atom,
        **anchor,
        **verdict,
        "worthiness": source.get("worthiness", "low"),
        "suspect": bool(source.get("suspect")),
        "pii": bool(source.get("pii")),
    }


@unified_method("ingest.anchor_span", 1, "algorithm")
def anchor_span(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-019：引文锚定——原文 span 定位（纯计算）；找不到是业务结论非异常。"""
    quote = input["quote"]
    content = input["episode_content"]
    start = content.find(quote)
    if not quote or start < 0:
        output["anchored"] = False
        return True
    output.update({"anchored": True, "span": [start, start + len(quote)]})
    return True


@unified_method("ingest.verify_entailment", 1, "data")
def verify_entailment(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-020：NLI 忠实校验（三态）——网关 LLM 裁判；解析失败转复核，无启发式兜底。"""
    provider = context.deps.get("inference") if context is not None else None
    if provider is None:
        raise DependencyError("provider_missing: NLI 裁判需要推理网关（ADR-006 唯一路径）")
    prompt = _build_nli_prompt(input["atom_text"], input["span_text"])
    prompt_version = "v1"
    cache = context.deps.get("call_cache")
    input_hash = None
    if cache is not None:
        prompt_version = (context.config.get("inference") or {}).get("nli_prompt_version", "v1")
        input_hash = cache.input_hash(prompt)
        cached = cache.lookup(NLI_NODE, input_hash, prompt_version)
        if cached is not None:
            metrics.counter("llm_cache_hit")
            output.update({k: v for k, v in cached.items() if k != "cached_at"})
            return True
    response = provider.complete({"task": "nli", "prompt": prompt})
    ledger = context.deps.get("metering")
    if ledger is not None and response.get("tokens") and not response.get("_cache_hit"):
        ledger.record(tenant.tenant_id if tenant is not None else "", "llm.tokens", response["tokens"], source=NLI_NODE)
    verdict = _parse_verdict(response.get("text"))
    if verdict is None:
        raise ContractViolation("nli_parse_failed: 裁判输出非约定 JSON（转复核，禁启发式兜底）")
    if cache is not None and input_hash is not None:
        cache.store(NLI_NODE, input_hash, prompt_version, verdict)
    output.update(verdict)
    return True


def _parse_verdict(text: str | None) -> dict | None:
    """裁判文本 → 三态判定：约定 JSON {verdict: entail|contradict|neutral, confidence}。"""
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    if not isinstance(parsed, dict) or parsed.get("verdict") not in ("entail", "contradict", "neutral"):
        return None
    confidence = parsed.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
        return None
    return {"verdict": parsed["verdict"], "confidence": float(confidence)}


def _build_nli_prompt(atom_text: str, span_text: str) -> str:
    """NLI 裁判 prompt（v1）：三态判定 + 置信，只输出 JSON（版本入幂等键）。"""
    return (
        "你是自然语言推理裁判。判断【断言】是否被【原文】支持：\n"
        '只输出 JSON：{"verdict": "entail|contradict|neutral", "confidence": 0到1的小数}\n'
        "entail=原文支持断言；contradict=原文与断言矛盾；neutral=原文信息不足。\n"
        f"【断言】{atom_text}\n【原文】{span_text}"
    )


@unified_method("ingest.route_score", 1, "data")
def route_score(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """I-021：四态路由——提取 / 折叠 / 留原文 / abstain（挂复核带原因码）。

    M1 收编（v1.1 §4）：候选字段转信号（anchor/verdict/worth），四态阶梯转
    优先级决策表——abstain 三档为安全类信号（置信 0，fail-closed），输出形状
    逐字段等价（route/abstain_reason/review_refs 语义不变）。
    """
    routes, review = [], []
    for candidate in input["candidates"]:
        decision = _ROUTE_TABLE.resolve(_candidate_signals(candidate))
        route, reason = _ROUTE_OUT[decision.rule]
        item = {**candidate, "route": route, "abstain_reason": reason}
        if route == "abstain":
            review.append({"reason": reason, "text": candidate.get("text")})
        routes.append(item)
    output["routes"] = routes
    if review:
        output["review_refs"] = review
    metrics.counter("score.extract", sum(r["route"] == "extract" for r in routes))
    metrics.counter("score.abstain", len(review))
    return True


def _candidate_signals(candidate: dict) -> list[SignalHit]:
    """候选字段 → 信号面（字段语义固定，非文本信号源）。"""
    anchored = bool(candidate.get("anchored", False))
    hits = [
        SignalHit("anchored", anchored, 1.0, False),
        SignalHit("anchor_missing", not anchored, 0.0, True),
    ]
    verdict = candidate.get("verdict", "neutral")
    for name in ("entail", "contradict", "neutral"):
        hits.append(SignalHit(f"verdict_{name}", verdict == name, 1.0, False))
    worthiness = candidate.get("worthiness")
    hits.append(SignalHit("worth_high", worthiness == "high", 1.0, False))
    hits.append(SignalHit("worth_mid", worthiness == "mid", 1.0, False))
    return hits


_ROUTE_OUT = {
    "abstain_no_anchor": ("abstain", "NO_ANCHOR"),
    "abstain_nli_reject": ("abstain", "NLI_REJECT"),
    "abstain_nli_boundary": ("abstain", "NLI_BOUNDARY"),
    "extract_route": ("extract", None),
    "fold_route": ("fold", None),
    "keep_raw_route": ("keep_raw", None),
}

_ROUTE_TABLE = DecisionTable(
    [
        DecisionRule("abstain_no_anchor", require_any=("anchor_missing",), priority=5,
                     actions=("guard_review",), base_confidence=0.0),
        DecisionRule("abstain_nli_reject", require_all=("anchored", "verdict_contradict"), priority=4,
                     actions=("guard_review",), base_confidence=0.0),
        DecisionRule("abstain_nli_boundary", require_all=("anchored", "verdict_neutral"), priority=3,
                     actions=("guard_review",), base_confidence=0.0),
        DecisionRule("extract_route", require_all=("anchored", "verdict_entail", "worth_high"), priority=2,
                     actions=("extract",), base_confidence=1.0),
        DecisionRule("fold_route", require_all=("anchored", "verdict_entail", "worth_mid"), priority=1,
                     actions=("fold",), base_confidence=1.0),
        DecisionRule("keep_raw_route", is_default=True, actions=("keep_raw",), base_confidence=1.0),
    ]
)


def _build_prompt(segments: list) -> str:
    """深提取 prompt（v1）：命题化 + 强制引文 + JSON 数组输出（prompt 版本入幂等键）。"""
    lines = [segment.get("text", "") for segment in segments]
    return (
        "你是记忆提取引擎。把下面的每一段话拆成原子断言（一句可拆多条），"
        "只输出 JSON 数组，每个元素含字段：text（断言内容）、subject、predicate、"
        "quote（必须逐字来自原文，用于引文锚定）、entry_type（preference/fact/promise/event）。\n"
        "段落：\n" + "\n".join(lines)
    )
