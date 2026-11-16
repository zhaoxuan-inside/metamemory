#!/usr/bin/env python3
"""真实标注集和真实网关评测；缺数据/依赖时退出 2，质量未达标退出 1。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import harness

from metamemory.config import load_config

CHECKS = {
    "golden": ["route_accuracy", "abstain_reason_nonempty_rate"],
    "recall": ["recall_at5", "no_answer_accuracy"],
    "injection": ["block_rate"],
}


def main() -> int:
    parser = argparse.ArgumentParser(description="MetaMemory 真实效果评测")
    parser.add_argument(
        "--datasets-dir", type=Path, help="真实标注集目录（见 README 字段要求）"
    )
    parser.add_argument("--suite", default="all", choices=["all", *CHECKS])
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.datasets_dir is None:
            raise ValueError(
                "必须提供 --datasets-dir；项目不附带合成黄金集或预制模型响应"
            )
        cfg = load_config()
        target = (
            args.out or cfg.storage.resolve_data_dir() / "eval" / "last_report.json"
        )
        suites = list(CHECKS) if args.suite == "all" else [args.suite]
        report = harness.run_all(args.datasets_dir, suites=suites)
    except Exception as exc:  # noqa: BLE001  CLI 边界统一报告未完成，退出 2
        print(f"评测未完成：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"报告：{target}")
    if not args.gate:
        return 0
    thresholds = json.loads((Path(__file__).parent / "eval_config.json").read_text())
    failures = []
    for suite in suites:
        for metric in CHECKS[suite]:
            value = report[suite].get(metric)
            if value is None or value < thresholds[metric]:
                failures.append(
                    f"{suite}.{metric}={value}（要求 {thresholds[metric]}）"
                )
    if (
        "recall" in report
        and report["recall"]["seed_ingest_ok"] < report["recall"]["seed_total"]
    ):
        failures.append("部分真实样本写入失败")
    if failures:
        print("GATE FAIL: " + "; ".join(failures))
        return 1
    print("GATE PASS（真实网关与真实标注集）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
