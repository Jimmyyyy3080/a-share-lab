#!/usr/bin/env python3
"""Probe normalized research domains without printing response bodies."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


DEFAULT_DOMAINS = [
    "announcements",
    "financials",
    "capital_flow",
    "industry",
    "reports",
    "limit_up_sentiment",
    "market_heat",
    "investor_interaction",
    "concept_hit",
    "stock_news",
    "stock_events",
    "dragon_tiger_detail",
]


def format_research_pro_readiness(status: dict[str, bool]) -> str:
    labels = {
        "quote": "实时行情",
        "daily": "日线缓存",
        "capital_flow": "资金流",
        "announcements": "公告",
        "financials": "财报",
        "reports": "研报",
    }
    lines = ["Stock Research Pro 准备度"]
    for key, label in labels.items():
        lines.append(f"{label}：{'可用' if status.get(key) else '缺失'}")
    return "\n".join(lines)


def run_check(
    gateway: Any,
    *,
    target: str,
    domains: list[str] | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for domain in domains or DEFAULT_DOMAINS:
        evidence = gateway.query(domain, target, force_refresh=force_refresh)
        results[domain] = {
            "status": evidence.status,
            "record_count": len(evidence.records),
            "source": evidence.source,
            "as_of": evidence.as_of,
            "fetched_at": evidence.fetched_at,
            "cache_hit": evidence.cache_hit,
            "stale": evidence.stale,
            "quality_flags": list(evidence.quality_flags),
            "error_kind": evidence.error.split(":", 1)[0][:80] if evidence.error else "",
        }
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "target": target,
        "domains": results,
        "health": gateway.health(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check QQ bot research-domain sources and caches.")
    parser.add_argument("target", nargs="?", default="300390")
    parser.add_argument("--domains", default=",".join(DEFAULT_DOMAINS))
    parser.add_argument("--force-refresh", action="store_true")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from qq_bot.env_loader import load_env_file

    load_env_file(args.env_file)
    from qq_bot.research_data.gateway import create_default_gateway

    domains = [item.strip() for item in args.domains.split(",") if item.strip()]
    result = run_check(
        create_default_gateway(),
        target=args.target,
        domains=domains,
        force_refresh=args.force_refresh,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    statuses = {item["status"] for item in result["domains"].values()}
    return 1 if statuses and statuses <= {"failed", "unavailable"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
