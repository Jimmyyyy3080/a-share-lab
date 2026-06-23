#!/usr/bin/env python3
"""Smoke checks for the local A-Share Lab research backend."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"


def read_json(path: Path, errors: list[str]) -> dict[str, Any]:
    if not path.exists():
        errors.append(f"missing file: {path}")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"invalid json: {path} ({type(exc).__name__}: {exc})")
        return {}
    if not isinstance(data, dict):
        errors.append(f"json root is not object: {path}")
        return {}
    return data


def assert_boundary(name: str, payload: dict[str, Any], errors: list[str]) -> None:
    boundary = payload.get("project_boundary") or {}
    for field in ["auto_trading", "live_order", "broker_account"]:
        if boundary.get(field) is not False:
            errors.append(f"{name} boundary must set {field}=False")


def main() -> int:
    errors: list[str] = []

    backend = read_json(OUTPUTS / "agent_backend_status.json", errors)
    stock_pool = read_json(OUTPUTS / "agent_stock_pool.json", errors)
    pool_status = read_json(OUTPUTS / "agent_stock_pool_status.json", errors)
    price_validation = read_json(OUTPUTS / "price_cache_validation.json", errors)
    freshness = read_json(OUTPUTS / "data_freshness.json", errors)

    assert_boundary("agent_backend_status", backend, errors)
    assert_boundary("agent_stock_pool_status", pool_status, errors)

    if backend and backend.get("status") not in {"success", "success_with_warnings"}:
        errors.append(f"backend status not successful: {backend.get('status')}")

    items = stock_pool.get("items") or []
    if not isinstance(items, list) or not items:
        errors.append("agent_stock_pool.json has no items")
    else:
        required = {
            "rank",
            "stock_code",
            "final_score",
            "allowed_action",
            "validation_status",
            "validation_reason",
            "recent_signal_quality",
        }
        missing = sorted(required - set(items[0]))
        if missing:
            errors.append(f"agent stock pool missing columns: {missing}")

    if pool_status.get("success") is not True:
        errors.append("agent_stock_pool_status success is not true")
    if price_validation.get("is_valid") is not True:
        errors.append("price_cache_validation is_valid is not true")

    full_cache = freshness.get("full_market_cache") or {}
    if full_cache.get("is_fresh") is not True:
        errors.append("full_market_cache is not fresh")
    if not full_cache.get("latest_trade_date"):
        errors.append("full_market_cache missing latest_trade_date")

    if errors:
        print("Backend smoke test failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Backend smoke test passed.")
    print(f"- latest_trade_date: {full_cache.get('latest_trade_date')}")
    print(f"- stock_pool_rows: {len(items)}")
    print("- boundary: research only, no broker account, no live orders")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
