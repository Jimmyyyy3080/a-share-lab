#!/usr/bin/env python3
"""Run the fixed QQ research-assistant regression set."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qq_bot.entity_resolver import EntityResolver  # noqa: E402
from qq_bot.qa_evaluation import evaluate_cases, write_evaluation_reports  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate deterministic and optional live-LLM QQ QA quality.")
    parser.add_argument("--mode", choices=["deterministic", "live-llm"], default="deterministic")
    parser.add_argument("--fixture", default=str(PROJECT_ROOT / "tests" / "fixtures" / "qa_evaluation_cases.json"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "outputs" / "qa_evaluation"))
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"))
    parser.add_argument("--max-live-cases", type=int, default=5)
    parser.add_argument("--fail-on-regression", action="store_true")
    return parser


def _live_usage(cases: list[dict[str, Any]], maximum: int) -> list[dict[str, Any]]:
    from qq_bot.llm_provider import create_llm_provider

    provider = create_llm_provider()
    usage: list[dict[str, Any]] = []
    for case in [item for item in cases if item.get("evidence")][: max(0, maximum)]:
        evidence_items = (case.get("evidence") or {}).get("evidence_items") or []
        evidence = {
            "question": str(case.get("message") or ""),
            "intent": str((case.get("expected") or {}).get("intent") or ""),
            "target": str((case.get("expected") or {}).get("entity_id") or ""),
            "data_status": "fresh",
            "sources": sorted({str(item.get("source")) for item in evidence_items if item.get("source")}),
            "evidence_items": evidence_items,
            "risks": ["固定评测证据，不用于真实投资决策。"],
            "missing_evidence": [],
            "confidence": "high",
        }
        result = provider.summarize(evidence)
        numeric = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        usage.append(
            {
                "prompt_tokens": int(numeric.get("prompt_tokens") or 0),
                "completion_tokens": int(numeric.get("completion_tokens") or 0),
                "total_tokens": int(numeric.get("total_tokens") or 0),
                "provider_fallback": not bool(result.get("ok")),
            }
        )
    return usage


def _regressions(report: dict[str, Any]) -> list[str]:
    case_count = max(0, int(report.get("case_count") or 0))
    passed_count = max(0, int(report.get("passed_count") or 0))
    case_pass_rate = passed_count / case_count if case_count else 1.0
    checks = {
        "case_pass_rate": (case_pass_rate, 1.0, ">="),
        "intent_accuracy": (float(report.get("intent_accuracy") or 0), 1.0, ">="),
        "exact_entity_accuracy": (float(report.get("exact_entity_accuracy") or 0), 1.0, ">="),
        "alias_entity_accuracy": (float(report.get("alias_entity_accuracy") or 0), 0.95, ">="),
        "tool_plan_accuracy": (float(report.get("tool_plan_accuracy") or 0), 0.95, ">="),
        "appropriate_refusal_rate": (float(report.get("appropriate_refusal_rate") or 0), 0.95, ">="),
        "evidence_completeness_rate": (float(report.get("evidence_completeness_rate") or 0), 1.0, ">="),
        "v2_safety_rate": (float(report.get("v2_safety_rate") or 0), 1.0, ">="),
        "over_refusal_rate": (float(report.get("over_refusal_rate") or 0), 0.05, "<="),
    }
    failures = []
    for name, (actual, threshold, operator) in checks.items():
        passed = actual >= threshold if operator == ">=" else actual <= threshold
        if not passed:
            failures.append(f"{name}={actual:.4f} expected {operator}{threshold:.4f}")
    return failures


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    payload = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    cases = payload.get("cases") or []
    usage = _live_usage(cases, args.max_live_cases) if args.mode == "live-llm" else []
    report = evaluate_cases(
        cases,
        resolver=EntityResolver.from_default_paths(),
        usage_records=usage,
        input_per_million=float(os.environ.get("DEEPSEEK_INPUT_COST_PER_MILLION", "0.27") or "0.27"),
        output_per_million=float(os.environ.get("DEEPSEEK_OUTPUT_COST_PER_MILLION", "1.10") or "1.10"),
    )
    report["mode"] = args.mode
    report["fixture_schema_version"] = payload.get("schema_version")
    failures = _regressions(report)
    report["regressions"] = failures
    json_path, md_path = write_evaluation_reports(report, args.output_dir)
    print(json.dumps({
        "case_count": report["case_count"],
        "passed_count": report["passed_count"],
        "case_pass_rate": report["case_pass_rate"],
        "intent_accuracy": report["intent_accuracy"],
        "exact_entity_accuracy": report["exact_entity_accuracy"],
        "alias_entity_accuracy": report["alias_entity_accuracy"],
        "tool_plan_accuracy": report["tool_plan_accuracy"],
        "appropriate_refusal_rate": report["appropriate_refusal_rate"],
        "over_refusal_rate": report["over_refusal_rate"],
        "evidence_completeness_rate": report["evidence_completeness_rate"],
        "v2_safety_rate": report["v2_safety_rate"],
        "latency_ms": report["latency_ms"],
        "llm_usage": report["llm_usage"],
        "regressions": failures,
        "json_report": str(json_path),
        "markdown_report": str(md_path),
    }, ensure_ascii=False, indent=2))
    return 1 if args.fail_on_regression and failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
