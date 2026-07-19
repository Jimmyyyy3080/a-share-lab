#!/usr/bin/env python3
"""Build the standard stock pool output for the research agent.

This script reads already-generated backend artifacts and writes a stable
agent-facing pool. It does not calculate trading orders or modify source data.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from agent_backend_config import config_meta, load_agent_backend_config


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
SCREENER_JSON = OUTPUTS / "visual_screener_data.json"
DASHBOARD_JSON = OUTPUTS / "visual_dashboard_data.json"
PRICE_VALIDATION_JSON = OUTPUTS / "price_cache_validation.json"
DATA_FRESHNESS_JSON = OUTPUTS / "data_freshness.json"
AKQ_FORWARD_RETURN_CSV = OUTPUTS / "akquant_factor_forward_return.csv"
LOCAL_SIGNAL_BACKTEST_STATUS_JSON = OUTPUTS / "local_signal_portfolio_backtest_status.json"
OUT_CSV = OUTPUTS / "agent_stock_pool.csv"
OUT_JSON = OUTPUTS / "agent_stock_pool.json"
OUT_STATUS = OUTPUTS / "agent_stock_pool_status.json"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"_read_error": f"{type(exc).__name__}: {exc}"}


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return default
        text = str(value).strip()
        if text in {"", "nan", "None", "--"}:
            return default
        return float(text)
    except Exception:
        return default


def safe_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return default if text in {"", "nan", "None"} else text


def decide_allowed_action(row: dict[str, Any], market_regime: str, config: dict[str, Any]) -> str:
    repair_status = safe_text(row.get("repair_status"), "clean")
    risk_flags = safe_text(row.get("risk_flags"), "无")
    professional_level = safe_text(row.get("professional_level"))
    akq_level = safe_text(row.get("akquant_factor_level"))
    is_watchlist = bool(row.get("is_watchlist") or row.get("is_final_watchlist"))
    if repair_status == "unrepaired":
        return "blocked_data_review"
    if "ST" in risk_flags.upper():
        return "blocked_risk_review"
    if market_regime == "risk_off":
        return safe_text((config.get("market") or {}).get("risk_off_allowed_action"), "observe_only")
    if "A 级" in professional_level and akq_level == "AKQ-A" and is_watchlist:
        return "research_watch"
    if "A 级" in professional_level or akq_level in {"AKQ-A", "AKQ-B"}:
        return "watch_with_limits"
    return "review_only"


def file_mtime_date(path: Path) -> str:
    if not path.exists():
        return ""
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")


def artifact_stale(path: Path, latest_trade_date: str) -> bool:
    modified_date = file_mtime_date(path)
    return bool(latest_trade_date and modified_date and modified_date < latest_trade_date)


def validation_context(latest_trade_date: str) -> dict[str, str]:
    statuses: list[str] = []
    reasons: list[str] = []
    quality_notes: list[str] = []

    if not AKQ_FORWARD_RETURN_CSV.exists():
        statuses.append("unknown")
        reasons.append("缺少 AKQ forward return 验证")
    else:
        try:
            akq_frame = pd.read_csv(AKQ_FORWARD_RETURN_CSV)
            if artifact_stale(AKQ_FORWARD_RETURN_CSV, latest_trade_date):
                statuses.append("stale")
                reasons.append("AKQ forward return 验证早于最新交易日")
            elif akq_frame.empty:
                statuses.append("failed")
                reasons.append("AKQ forward return 验证为空")
            elif safe_float(akq_frame.get("sample_count", pd.Series(dtype=float)).sum()) <= 0:
                statuses.append("unknown")
                reasons.append("AKQ forward return 暂无未来收益样本")
                quality_notes.append("forward_return_pending")
            else:
                statuses.append("pass")
                win_rate = safe_float(akq_frame["win_rate"].dropna().mean(), 0)
                avg_return = safe_float(akq_frame["average_return"].dropna().mean(), 0)
                quality_notes.append(f"akq_win_rate={round(win_rate, 4)},akq_avg_return={round(avg_return, 4)}")
        except Exception as exc:  # noqa: BLE001
            statuses.append("failed")
            reasons.append(f"AKQ forward return 读取失败:{type(exc).__name__}")

    backtest_status = read_json(LOCAL_SIGNAL_BACKTEST_STATUS_JSON)
    if not LOCAL_SIGNAL_BACKTEST_STATUS_JSON.exists():
        statuses.append("unknown")
        reasons.append("缺少本地组合回测状态")
    elif backtest_status.get("_read_error"):
        statuses.append("failed")
        reasons.append("本地组合回测状态读取失败")
    else:
        dates = backtest_status.get("dates") or {}
        metrics = backtest_status.get("metrics") or {}
        end_date = safe_text(dates.get("end_date"))
        if latest_trade_date and end_date and end_date < latest_trade_date:
            statuses.append("stale")
            reasons.append(f"本地组合回测截止 {end_date}，早于 {latest_trade_date}")
        elif not metrics:
            statuses.append("failed")
            reasons.append("本地组合回测缺少 metrics")
        else:
            statuses.append("pass")
            cumulative = safe_float(metrics.get("cumulative_return"))
            drawdown = safe_float(metrics.get("max_drawdown"))
            sharpe = safe_float(metrics.get("simple_sharpe"))
            if cumulative > 0 and sharpe > 0:
                quality_notes.append(f"local_backtest_positive,cum={round(cumulative, 4)},sharpe={round(sharpe, 4)}")
            else:
                quality_notes.append(f"local_backtest_weak,cum={round(cumulative, 4)},drawdown={round(drawdown, 4)}")

    if "failed" in statuses:
        status = "failed"
    elif "stale" in statuses:
        status = "stale"
    elif any(item == "pass" for item in statuses):
        status = "pass"
    else:
        status = "unknown"

    return {
        "validation_status": status,
        "validation_reason": "；".join(reasons) if reasons else "验证结果可用",
        "recent_signal_quality": "；".join(quality_notes) if quality_notes else "unknown",
    }


def build_entry_reason(row: dict[str, Any]) -> str:
    parts = []
    for label, field in [
        ("Professional", "professional_level"),
        ("AKQ", "akquant_factor_level"),
        ("买点", "buy_point_status"),
        ("信号", "signal_types"),
        ("行业确认", "sector_confirmation"),
    ]:
        text = safe_text(row.get(field))
        if text:
            parts.append(f"{label}:{text}")
    return "；".join(parts) if parts else safe_text(row.get("selection_reason"), "暂无明确入选理由")


def build_avoid_reason(row: dict[str, Any], market_regime: str) -> str:
    reasons = []
    if market_regime == "risk_off":
        reasons.append("市场闸门 risk_off")
    risk_flags = safe_text(row.get("risk_flags"), "无")
    if risk_flags and risk_flags != "无":
        reasons.append(f"风险标记:{risk_flags}")
    repair_status = safe_text(row.get("repair_status"), "clean")
    if repair_status != "clean":
        reasons.append(f"数据状态:{repair_status}")
    distance = safe_float(row.get("distance_ma20_pct_clean", row.get("distance_ma20_pct")), 0)
    if distance > 25:
        reasons.append(f"距 MA20 偏离 {round(distance, 2)}%")
    if not reasons:
        reasons.append("仍需人工复核盘口、公告、估值与成交承接")
    return "；".join(reasons)


def build_evidence_summary(row: dict[str, Any], market_regime: str) -> str:
    return "；".join(
        [
            f"市场:{market_regime}",
            f"分数:{round(safe_float(row.get('agent_final_score')), 3)}",
            f"行业强度:{row.get('sector_strength_score', '--')}",
            f"RPS60:{row.get('rps60', '--')}",
            f"20日:{row.get('pct_20d_clean', row.get('pct_20d', '--'))}%",
            f"数据:{safe_text(row.get('repair_status'), 'clean')}",
        ]
    )


def level_rank(action: str) -> int:
    order = {
        "research_watch": 1,
        "watch_with_limits": 2,
        "observe_only": 3,
        "review_only": 4,
        "blocked_data_review": 8,
        "blocked_risk_review": 9,
    }
    return order.get(action, 5)


def build_pool() -> tuple[pd.DataFrame, dict[str, Any]]:
    config = load_agent_backend_config()
    scoring = config.get("scoring") or {}
    outputs_config = config.get("outputs") or {}
    screener = read_json(SCREENER_JSON)
    dashboard = read_json(DASHBOARD_JSON)
    validation = read_json(PRICE_VALIDATION_JSON)
    freshness = read_json(DATA_FRESHNESS_JSON)
    items = screener.get("items") or []
    if not isinstance(items, list) or not items:
        raise RuntimeError(f"未找到可用 screener items：{SCREENER_JSON}")

    market = dashboard.get("market") or {}
    market_regime = safe_text(market.get("regime"), "unknown")
    latest_date = safe_text(market.get("latest_trade_date") or (screener.get("meta") or {}).get("latest_trade_date"))
    validation_gate = validation_context(latest_date)

    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        professional_score = safe_float(item.get("professional_score"))
        akq_score = safe_float(item.get("akquant_factor_score"))
        visual_score = safe_float(item.get("visual_screener_score"))
        unified_score = safe_float(item.get("unified_watchlist_score"))
        technical_score = safe_float(item.get("candidate_score"))
        sector_score = safe_float(item.get("sector_strength_score"))
        weighted_score = (
            professional_score * safe_float(scoring.get("professional_weight"), 0.40)
            + akq_score * safe_float(scoring.get("akq_weight"), 0.25)
            + technical_score * safe_float(scoring.get("technical_weight"), 0.15)
            + sector_score * safe_float(scoring.get("sector_weight"), 0.20)
        )
        final_score = max(unified_score, weighted_score)
        if final_score <= 0:
            final_score = min(visual_score, safe_float(scoring.get("max_score"), 100))
        final_score = max(0, min(final_score, safe_float(scoring.get("max_score"), 100)))

        row = {
            "stock_code": safe_text(item.get("stock_code")),
            "stock_name": safe_text(item.get("stock_name")),
            "latest_trade_date": latest_date,
            "market_regime": market_regime,
            "final_score": round(final_score, 4),
            "grade": safe_text(item.get("professional_level") or item.get("akquant_factor_level") or "未分级"),
            "professional_level": safe_text(item.get("professional_level")),
            "professional_score": professional_score,
            "akq_level": safe_text(item.get("akquant_factor_level")),
            "akq_score": akq_score,
            "technical_score": technical_score,
            "chan_score": None,
            "sector_score": sector_score,
            "industry": safe_text(item.get("industry")),
            "sector": safe_text(item.get("sector")),
            "theme": safe_text(item.get("security_theme") or item.get("concept")),
            "close": safe_float(item.get("close")),
            "pct_1d": safe_float(item.get("pct_1d")),
            "pct_20d": safe_float(item.get("pct_20d_clean", item.get("pct_20d"))),
            "pct_60d": safe_float(item.get("pct_60d_clean", item.get("pct_60d"))),
            "rps20": safe_float(item.get("rps20")),
            "rps60": safe_float(item.get("rps60")),
            "distance_ma20_pct": safe_float(item.get("distance_ma20_pct_clean", item.get("distance_ma20_pct"))),
            "signal_types": safe_text(item.get("signal_types")),
            "buy_point_status": safe_text(item.get("buy_point_status")),
            "risk_flags": safe_text(item.get("risk_flags"), "无"),
            "data_quality_status": safe_text(item.get("repair_status"), "clean"),
            "is_watchlist": bool(item.get("is_watchlist") or item.get("is_final_watchlist")),
            "paper_status": safe_text(item.get("paper_status")),
            "entry_reason": "",
            "avoid_reason": "",
            "evidence_summary": "",
            "validation_status": validation_gate["validation_status"],
            "validation_reason": validation_gate["validation_reason"],
            "recent_signal_quality": validation_gate["recent_signal_quality"],
            "allowed_action": "",
        }
        row["allowed_action"] = decide_allowed_action(item, market_regime, config)
        if validation_gate["validation_status"] in {"failed", "stale"} and row["allowed_action"] == "watch_with_limits":
            row["allowed_action"] = "review_only"
        row["entry_reason"] = build_entry_reason(item)
        row["avoid_reason"] = build_avoid_reason(item, market_regime)
        row["evidence_summary"] = build_evidence_summary({**item, "agent_final_score": row["final_score"]}, market_regime)
        row["_action_rank"] = level_rank(row["allowed_action"])
        rows.append(row)

    frame = pd.DataFrame(rows)
    frame = frame.sort_values(["_action_rank", "final_score", "professional_score", "akq_score"], ascending=[True, False, False, False])
    top_n = int(safe_float(outputs_config.get("agent_stock_pool_top_n"), len(frame)))
    if top_n > 0:
        frame = frame.head(top_n)
    frame["rank"] = range(1, len(frame) + 1)
    frame = frame.drop(columns=["_action_rank"])
    ordered = [
        "rank",
        "stock_code",
        "stock_name",
        "latest_trade_date",
        "market_regime",
        "final_score",
        "grade",
        "professional_level",
        "professional_score",
        "akq_level",
        "akq_score",
        "technical_score",
        "chan_score",
        "sector_score",
        "industry",
        "sector",
        "theme",
        "close",
        "pct_20d",
        "pct_60d",
        "rps20",
        "rps60",
        "distance_ma20_pct",
        "signal_types",
        "buy_point_status",
        "risk_flags",
        "data_quality_status",
        "is_watchlist",
        "paper_status",
        "entry_reason",
        "avoid_reason",
        "evidence_summary",
        "validation_status",
        "validation_reason",
        "recent_signal_quality",
        "allowed_action",
    ]
    frame = frame[ordered]
    status = {
        "generated_at": now_text(),
        "success": True,
        "latest_trade_date": latest_date,
        "market_regime": market_regime,
        "row_count": int(len(frame)),
        "research_watch_count": int((frame["allowed_action"] == "research_watch").sum()),
        "observe_only_count": int((frame["allowed_action"] == "observe_only").sum()),
        "blocked_count": int(frame["allowed_action"].astype(str).str.startswith("blocked").sum()),
        "backend_config": config_meta(),
        "validation_gate": validation_gate,
        "price_validation": {
            "is_valid": validation.get("is_valid"),
            "latest_effective_date": validation.get("latest_effective_date"),
            "latest_date_stock_count": validation.get("latest_date_stock_count"),
        },
        "data_freshness": {
            "cache_latest_trade_date": (freshness.get("full_market_cache") or {}).get("latest_trade_date"),
            "cache_latest_trade_date_stock_count": (freshness.get("full_market_cache") or {}).get("latest_trade_date_stock_count"),
            "coverage_ratio": (freshness.get("full_market_cache") or {}).get("coverage_ratio"),
        },
        "outputs": {
            "csv": str(OUT_CSV),
            "json": str(OUT_JSON),
            "status": str(OUT_STATUS),
        },
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
        },
    }
    return frame, status


def main() -> int:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    try:
        frame, status = build_pool()
        frame.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
        OUT_JSON.write_text(
            json.dumps(
                {
                    "meta": status,
                    "items": frame.to_dict(orient="records"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        OUT_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"智能体标准股票池 CSV 已生成：{OUT_CSV}")
        print(f"智能体标准股票池 JSON 已生成：{OUT_JSON}")
        print(f"智能体标准股票池状态已生成：{OUT_STATUS}")
        return 0
    except Exception as exc:  # noqa: BLE001
        status = {
            "generated_at": now_text(),
            "success": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "outputs": {"csv": str(OUT_CSV), "json": str(OUT_JSON), "status": str(OUT_STATUS)},
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
            },
        }
        OUT_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"智能体标准股票池生成失败：{status['reason']}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
