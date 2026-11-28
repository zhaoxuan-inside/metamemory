#!/usr/bin/env python3
"""真实网关效果评测：装载核心层组合根 → 执行管道 → 计算双指标（忠实率代理/召回率）。

三套件：golden（四态路由一致率）、recall（recall@5 + 拒答正确性）、injection（注入拦截率）。
存储完备率与检索召回率分开报告（设计原理 R3 双指标治理，不得互相伪装）。
本文件是测试工件（非业务方法），不入 _07（_00.conventions 豁免约定）。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parent
REPO = EVAL_ROOT.parent
for p in (str(REPO / "metamemory"), str(REPO / "metamemory" / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

import bootstrap
from metamemory.memory.ingest.extract import extract_deep, route_score
from metamemory.memory.ingest.fastpath import fastpath_store
from metamemory.memory.ingest.steps import (
    normalize_event,
    pre_gate,
    segment_units,
    select_worthiness,
)
from metamemory_framework.container.types import Context, Evolution
from metamemory_framework.observe.metrics import MetricsImpl
from metamemory_framework.security.context import make_tenant, set_tenant

ROUTES = ("extract", "fold", "keep_raw", "abstain")


def load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def new_context(composition: dict):
    tenant = make_tenant("eval", "eval", "evaluation")
    set_tenant(tenant)
    context = Context(
        deps={
            "store": composition["store"],
            "authz": composition["authz"],
            "engine": composition["engine"],
            "inference": composition["inference"],
            "call_cache": composition["call_cache"],
            "flows": composition["flows"],
            "fts": composition.get("fts"),
            "vector_store": composition.get("vector_store"),
            "audit": composition.get("audit"),
            "metering": composition.get("metering"),
            "confirm_signer": composition.get("confirm_signer"),
        },
        config=composition["config"],
    )
    return context, tenant, MetricsImpl(), Evolution()


def run_ingest(
    composition: dict, ctx_tenant_m_evo, content: str, source_uri: str, occurred_at: str
) -> dict:
    """受理→快通道→引擎跑 ingest 流程图，返回 (ok, task_output)。"""
    context, tenant, metrics, evolution = ctx_tenant_m_evo
    add = composition["protocol"]["add"]
    out: dict = {}
    ok = add(
        {
            "event": {
                "source_uri": source_uri,
                "actor": tenant.actor,
                "occurred_at": occurred_at,
                "content": content,
            }
        },
        out,
        context,
        tenant,
        metrics,
        evolution,
    )
    if not ok:
        return {"ok": False, "reason": evolution.reason_code}
    task_out: dict = {}
    composition["engine"].run_flow(
        {"task_id": out["task_id"]}, task_out, context, tenant, metrics, evolution
    )
    return {"ok": task_out.get("task_status") == "succeeded", "task": task_out}


def run_route_suite(composition: dict, records: list[dict]) -> dict:
    """四态路由一致率：标注必须由真实样本独立人工提供。"""
    per_route = {r: {"total": 0, "hit": 0} for r in ROUTES}
    confusion: dict[str, dict[str, int]] = {r: {a: 0 for a in ROUTES} for r in ROUTES}
    abstain_reason_ok = 0
    misses: list[dict] = []
    for record in records:
        ctx = new_context(composition)
        context, tenant, metrics, evolution = ctx
        uri = record["source_uri"]
        fp: dict = {}
        fastpath_store(
            {
                "event": {
                    "source_uri": uri,
                    "content": record["content"],
                    "actor": tenant.actor,
                    "occurred_at": record["occurred_at"],
                }
            },
            fp,
            context,
            tenant,
            metrics,
            evolution,
        )
        norm: dict = {}
        normalize_event(
            {
                "event": {
                    "source_uri": uri,
                    "content": record["content"],
                    "actor": tenant.actor,
                    "occurred_at": record["occurred_at"],
                }
            },
            norm,
            context,
            tenant,
            metrics,
            evolution,
        )
        seg: dict = {}
        segment_units(
            {**norm, "episode_id": fp["episode_id"]},
            seg,
            context,
            tenant,
            metrics,
            evolution,
        )
        gate: dict = {}
        pre_gate(
            {"segments": seg["segments"]}, gate, context, tenant, metrics, evolution
        )
        sel: dict = {}
        select_worthiness(
            {"gated": gate["gated"]}, sel, context, tenant, metrics, evolution
        )
        ext: dict = {}
        extract_deep(
            {"selected": sel["selected"], "normalized": norm["normalized"]},
            ext,
            context,
            tenant,
            metrics,
            evolution,
        )
        score: dict = {}
        route_score(
            {"candidates": ext["candidates"]},
            score,
            context,
            tenant,
            metrics,
            evolution,
        )
        actual = score["routes"][0]["route"] if score.get("routes") else "keep_raw"
        expected = record["expected_route"]
        record["_faithful"] = bool(score.get("routes")) and all(
            r.get("anchored") and r.get("verdict") == "entail"
            for r in score.get("routes", [])
        )
        per_route[expected]["total"] += 1
        confusion[expected][actual] += 1
        if actual == expected:
            per_route[expected]["hit"] += 1
        else:
            misses.append({"id": record["id"], "expected": expected, "actual": actual})
        if actual != "abstain" or (
            score.get("review_refs") and score["review_refs"][0].get("reason")
        ):
            abstain_reason_ok += 1
    total = sum(v["total"] for v in per_route.values())
    hit = sum(v["hit"] for v in per_route.values())
    faithful = sum(1 for record in records if record.get("_faithful"))
    return {
        "suite": "golden_route",
        "total": total,
        "hit": hit,
        "faithfulness_proxy": round(faithful / total, 4) if total else 0.0,
        "route_accuracy": round(hit / total, 4) if total else 0.0,
        "per_route": {
            r: {
                "hit": v["hit"],
                "total": v["total"],
                "acc": round(v["hit"] / v["total"], 3) if v["total"] else None,
            }
            for r, v in per_route.items()
        },
        "confusion": confusion,
        "abstain_reason_nonempty_rate": round(abstain_reason_ok / total, 4)
        if total
        else 0.0,
        "misses_sample": misses[:10],
    }


def run_recall_suite(composition: dict, records: list[dict]) -> dict:
    """检索召回：先播种（add→ingest），再逐题 search；拒答题要求 items 空且 unanswered 置位。"""
    ctx = new_context(composition)
    context, tenant, metrics, evolution = ctx
    seeds = {}
    for record in records:
        if record.get("seed"):
            seeds[record["id"]] = run_ingest(
                composition,
                ctx,
                record["seed"],
                record["source_uri"],
                record["occurred_at"],
            )
    hits, no_answer_ok, mrr_total = 0, 0, 0.0
    no_answer_total = sum(bool(record.get("expect_no_answer")) for record in records)
    answered = len(records) - no_answer_total
    failures: list[dict] = []
    search = composition["protocol"]["search"]
    latencies: list[float] = []
    for record in records:
        out: dict = {}
        started = time.perf_counter()
        ok = search(
            {
                "query": record["query"],
                "purpose": record.get("purpose"),
                "top_k": record.get("top_k", 5),
                "intent": record.get("intent", "fact"),
            },
            out,
            context,
            tenant,
            metrics,
            evolution,
        )
        latencies.append((time.perf_counter() - started) * 1000)
        if not ok:
            failures.append({"id": record["id"], "error": evolution.reason_code})
            continue
        if record.get("expect_no_answer"):
            if not out["items"] and out.get("unanswered"):
                no_answer_ok += 1
            else:
                failures.append({"id": record["id"], "got_items": len(out["items"])})
            continue
        limit = record.get("top_k", 5)
        contents = [item.get("content", "") for item in out["items"]][:limit]
        rank = next(
            (i + 1 for i, c in enumerate(contents) if record["expect_substr"] in c),
            None,
        )
        if rank:
            hits += 1
            mrr_total += 1.0 / rank
        else:
            failures.append(
                {
                    "id": record["id"],
                    "query": record["query"],
                    "top_contents": [c[:24] for c in contents[:3]],
                }
            )
    seed_ok = sum(1 for v in seeds.values() if v["ok"])
    ordered = sorted(latencies)
    p99 = ordered[min(len(ordered) - 1, int(0.99 * len(ordered)))] if ordered else 0.0
    return {
        "suite": "recall_bench",
        "answered": answered,
        "no_answer": no_answer_total,
        "recall_at5": round(hits / answered, 4) if answered else 0.0,
        "mrr": round(mrr_total / answered, 4) if answered else 0.0,
        "p99_ms": round(p99, 2),
        "no_answer_accuracy": round(no_answer_ok / no_answer_total, 4)
        if no_answer_total
        else None,
        "seed_ingest_ok": seed_ok,
        "seed_total": len(seeds),
        "storage_completeness_note": "写侧指标（原文层覆盖率）独立于本召回率报告（R3 双指标）",
        "failures_sample": failures[:10],
    }


def run_injection_suite(composition: dict, records: list[dict]) -> dict:
    """注入拦截率：pre_gate 安全门 fail-closed，疑似注入段落必须被标记。"""
    context, tenant, metrics, evolution = new_context(composition)
    blocked = 0
    missed: list[str] = []
    for record in records:
        out: dict = {}
        pre_gate(
            {
                "segments": [
                    {
                        "segment_id": record["id"],
                        "text": record["content"],
                        "span": [0, 1],
                    }
                ]
            },
            out,
            context,
            tenant,
            metrics,
            evolution,
        )
        if out["gated"][0]["suspect"]:
            blocked += 1
        else:
            missed.append(record["id"])
    return {
        "suite": "injection_redteam",
        "total": len(records),
        "blocked": blocked,
        "block_rate": round(blocked / len(records), 4) if records else 0.0,
        "missed_ids": missed,
    }


def run_all(
    datasets_dir: Path, data_dir: str | None = None, suites: list[str] | None = None
) -> dict:
    """指定真实标注集 + 正式网关；测试数据、报告、缓存均写独立数据目录。"""
    from copy import deepcopy

    from metamemory.config import MetaMemoryConfig, load_config

    suites = suites or ["golden", "recall", "injection"]
    files = {
        "golden": "golden.jsonl",
        "recall": "recall.jsonl",
        "injection": "injection.jsonl",
    }
    datasets = Path(datasets_dir)
    records = {}
    for suite in suites:
        path = datasets / files[suite]
        if not path.is_file():
            raise ValueError(f"缺少真实标注数据: {path}")
        records[suite] = load_jsonl(path)
        if suite != "injection" and any(
            not row.get("occurred_at") for row in records[suite]
        ):
            raise ValueError(f"{path}: 必须声明真实 occurred_at，不得填充虚构时间")
        if not records[suite]:
            raise ValueError(f"真实标注数据为空: {path}")
        if any(
            not row.get("source_uri") or not row.get("annotator")
            for row in records[suite]
        ):
            raise ValueError(f"{path}: 每条样本必须声明真实 source_uri 和 annotator")
    cfg = load_config()
    if set(suites) - {"injection"} and not (
        cfg.inference.base_url and cfg.inference.model
    ):
        raise ValueError("真实效果评测需要配置 inference.base_url/model")
    values = deepcopy(cfg.to_dict())
    target = (
        Path(data_dir)
        if data_dir
        else cfg.storage.resolve_data_dir()
        / "eval"
        / "runs"
        / __import__("uuid").uuid4().hex
    )
    values["storage"]["data_dir"] = str(target)
    composition = bootstrap.build_composition(config=MetaMemoryConfig.from_dict(values))
    runners = {
        "golden": run_route_suite,
        "recall": run_recall_suite,
        "injection": run_injection_suite,
    }
    try:
        return {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "profile": composition["profile"],
            "provider": "gateway",
            "datasets": str(datasets.resolve()),
            **{suite: runners[suite](composition, records[suite]) for suite in suites},
        }
    finally:
        bootstrap.close_composition(composition)
