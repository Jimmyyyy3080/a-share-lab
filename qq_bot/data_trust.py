"""Physical artifact reconciliation for QQ-facing data trust decisions."""

from __future__ import annotations

from datetime import datetime, time
import json
from pathlib import Path
from typing import Any

import pandas as pd

from qq_bot.daily_coverage import build_daily_coverage_summary
from qq_bot.trading_calendar import TradingCalendarService, get_trading_calendar


_PROFILE_CACHE: dict[Path, tuple[int, int, dict[str, Any]]] = {}


def select_trusted_price_source(data_trust: dict[str, Any]) -> dict[str, Any]:
    """Select the canonical QQ research price source without legacy fallback."""

    daily = data_trust.get("daily_cache") if isinstance(data_trust.get("daily_cache"), dict) else {}
    effective = str(daily.get("effective_trade_date") or daily.get("trusted_effective_date") or "")[:10]
    trusted_effective = str(daily.get("trusted_effective_date") or effective)[:10]
    status = str(daily.get("status") or "failed")
    blocking = (
        not effective
        or effective != trusted_effective
        or status in {"failed", "stale"}
        or int(daily.get("unexplained_missing_count") or 0) > 0
        or int(daily.get("duplicate_count") or 0) > 0
    )
    if blocking:
        return {
            "available": False,
            "source": "none",
            "effective_trade_date": effective,
            "reason": str(daily.get("reason") or "可信全市场日线不可用。"),
        }
    return {
        "available": True,
        "source": "full_market_recent_price_cache",
        "effective_trade_date": effective,
        "reason": "",
    }


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def expected_trade_date(
    now: datetime,
    *,
    calendar_service: TradingCalendarService | Any | None = None,
) -> str:
    calendar = calendar_service or get_trading_calendar()
    completed = calendar.latest_completed_session(now)
    return completed.isoformat() if completed else ""


def profile_market_cache(path: str | Path) -> dict[str, Any]:
    cache_path = Path(path)
    if not cache_path.exists():
        return {"exists": False, "status": "failed", "reason": "全市场缓存文件不存在。"}
    stat = cache_path.stat()
    cached = _PROFILE_CACHE.get(cache_path)
    if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
        return dict(cached[2])

    row_count = 0
    codes: set[str] = set()
    coverage: dict[str, int] = {}
    duplicate_count = 0
    required = {"stock_code", "date", "open", "high", "low", "close", "volume", "amount"}
    try:
        with pd.read_csv(cache_path, dtype={"stock_code": str}, chunksize=250_000) as reader:
            for chunk in reader:
                missing = required - set(chunk.columns)
                if missing:
                    raise ValueError(f"缓存缺少字段：{sorted(missing)}")
                chunk = chunk.dropna(subset=["stock_code", "date"])
                chunk["stock_code"] = chunk["stock_code"].astype(str).str.zfill(6)
                chunk["date"] = chunk["date"].astype(str).str[:10]
                row_count += len(chunk)
                codes.update(chunk["stock_code"].unique().tolist())
                duplicate_count += int(chunk.duplicated(["stock_code", "date"]).sum())
                for day, count in chunk.groupby("date")["stock_code"].nunique().items():
                    coverage[str(day)] = coverage.get(str(day), 0) + int(count)
    except Exception as exc:  # noqa: BLE001 - malformed artifacts fail closed.
        return {"exists": True, "status": "failed", "reason": f"全市场缓存不可读：{exc}"}

    ordered = sorted(coverage.items(), reverse=True)
    result = {
        "exists": True,
        "status": "ok",
        "reason": "",
        "path": str(cache_path),
        "size_bytes": stat.st_size,
        "row_count": row_count,
        "stock_count": len(codes),
        "duplicate_count": duplicate_count,
        "latest_calendar_date": ordered[0][0] if ordered else "",
        "latest_calendar_date_stock_count": ordered[0][1] if ordered else 0,
        "coverage": [{"date": day, "stock_count": count} for day, count in ordered[:20]],
    }
    _PROFILE_CACHE[cache_path] = (stat.st_mtime_ns, stat.st_size, result)
    return dict(result)


def _artifact_date(path: Path) -> str:
    if not path.exists() or not path.stat().st_size:
        return ""
    if path.suffix.lower() == ".json":
        data = _read_json(path)
        for key in ("data_date", "latest_trade_date", "trade_date", "target_date", "report_date", "generated_at"):
            value = str(data.get(key) or "")[:10]
            if len(value) == 10:
                return value
    if path.suffix.lower() == ".csv":
        try:
            header = pd.read_csv(path, nrows=0)
            candidates = [column for column in ("data_date", "latest_trade_date", "trade_date", "date") if column in header.columns]
            latest = ""
            if candidates:
                column = candidates[0]
                for chunk in pd.read_csv(path, usecols=[column], chunksize=100_000):
                    values = chunk[column].dropna().astype(str).str[:10]
                    if not values.empty:
                        latest = max(latest, str(values.max()))
                if latest:
                    return latest
        except Exception:
            return ""
    return datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()


def _metadata_issues(freshness: dict[str, Any], profile: dict[str, Any], cache_path: Path) -> list[str]:
    metadata = freshness.get("full_market_cache") if isinstance(freshness.get("full_market_cache"), dict) else {}
    if not metadata:
        return ["缺少按当前缓存重新生成的 full_market_cache 元数据。"]
    issues: list[str] = []
    raw_path = str(metadata.get("path") or "")
    if raw_path and Path(raw_path).resolve() != cache_path.resolve():
        issues.append("数据新鲜度元数据指向另一运行环境。")
    for key in ("row_count", "stock_count"):
        if metadata.get(key) not in (None, "") and int(metadata.get(key) or 0) != int(profile.get(key) or 0):
            issues.append(f"元数据 {key} 与真实缓存不一致。")
    return issues


def evaluate_data_trust(
    *,
    cache_path: str | Path,
    freshness_path: str | Path,
    sync_status_path: str | Path,
    critical_artifacts: list[str | Path],
    now: datetime | None = None,
    min_coverage_ratio: float = 0.85,
    min_coverage_count: int = 4500,
    realtime: dict[str, Any] | None = None,
    calendar_service: TradingCalendarService | Any | None = None,
) -> dict[str, Any]:
    current = now or datetime.now()
    cache = Path(cache_path)
    profile = profile_market_cache(cache)
    calendar = calendar_service or get_trading_calendar()
    expected = expected_trade_date(current, calendar_service=calendar)
    realtime_status = realtime or {
        "status": "open_not_checked" if calendar.session_state(current) == "open" else "market_closed",
        "latest_quote_time": "",
    }
    if profile.get("status") == "failed":
        daily = {
            "status": "failed",
            "expected_trade_date": expected,
            "effective_trade_date": "",
            "reason": str(profile.get("reason") or "全市场缓存不可用。"),
        }
        report = {"status": "failed", "reason": daily["reason"]}
        return {
            "status": "failed",
            "report_date": current.date().isoformat(),
            "latest_trade_date": "",
            "reason": report["reason"],
            "sources": [],
            "official_push_allowed": False,
            "realtime": realtime_status,
            "daily_cache": daily,
            "report": report,
            "calendar": calendar.health(),
        }

    freshness = _read_json(Path(freshness_path))
    sync_status = _read_json(Path(sync_status_path))
    coverage_summary = build_daily_coverage_summary(
        profile,
        expected_trade_date=expected,
        sync_status=sync_status,
        min_coverage_ratio=min_coverage_ratio,
        min_coverage_count=min_coverage_count,
    )
    stock_count = int(coverage_summary.get("stock_count") or 0)
    threshold = int(coverage_summary.get("coverage_threshold") or 0)
    effective_date = str(coverage_summary.get("trusted_effective_date") or "")
    effective_count = int(coverage_summary.get("trusted_effective_count") or 0)
    coverage_ratio = float(coverage_summary.get("trusted_effective_ratio") or 0.0)
    issues = _metadata_issues(freshness, profile, cache)
    if int(profile.get("duplicate_count") or 0):
        issues.append(f"缓存存在 {profile['duplicate_count']} 个重复键。")
    if sync_status and sync_status.get("target_date") == expected and sync_status.get("result") not in {"success", "dry_run"}:
        issues.append(f"最近收盘同步状态为 {sync_status.get('result')}。")
    explained_missing_count = int(coverage_summary.get("explained_missing_count") or 0)
    unexplained_missing_count = int(coverage_summary.get("unexplained_missing_count") or 0)
    if sync_status and sync_status.get("target_date") == expected and unexplained_missing_count:
        issues.append(f"当日仍有 {unexplained_missing_count} 个无法解释的行情缺口。")

    if not effective_date:
        daily_status = "failed"
        daily_reason = "没有交易日达到全市场覆盖阈值。"
    elif coverage_summary.get("latest_cache_is_partial") and coverage_summary.get("latest_cache_date") != effective_date:
        daily_status = "stale"
        daily_reason = str(coverage_summary.get("user_summary") or "")
    elif effective_date < expected:
        daily_status = "stale"
        daily_reason = f"全市场有效交易日为 {effective_date}，落后预期交易日 {expected}。"
    elif issues:
        daily_status = "degraded"
        daily_reason = "；".join(issues)
    else:
        daily_status = "fresh"
        daily_reason = f"全市场缓存已覆盖预期交易日 {expected}。"

    daily = {
        "status": daily_status,
        "expected_trade_date": expected,
        "effective_trade_date": effective_date,
        "latest_calendar_date": str(profile.get("latest_calendar_date") or ""),
        "latest_calendar_date_stock_count": int(profile.get("latest_calendar_date_stock_count") or 0),
        "latest_cache_date": str(coverage_summary.get("latest_cache_date") or ""),
        "latest_cache_stock_count": int(coverage_summary.get("latest_cache_stock_count") or 0),
        "latest_cache_coverage_ratio": float(coverage_summary.get("latest_cache_coverage_ratio") or 0.0),
        "latest_cache_is_partial": bool(coverage_summary.get("latest_cache_is_partial")),
        "trusted_effective_date": effective_date,
        "trusted_effective_count": effective_count,
        "trusted_effective_ratio": coverage_ratio,
        "coverage_count": effective_count,
        "coverage_ratio": round(coverage_ratio, 6),
        "coverage_threshold": threshold,
        "stock_count": stock_count,
        "row_count": int(profile.get("row_count") or 0),
        "duplicate_count": int(profile.get("duplicate_count") or 0),
        "explained_missing_count": explained_missing_count,
        "unexplained_missing_count": unexplained_missing_count,
        "suspended_count": int(sync_status.get("suspended_count") or 0),
        "pre_listing_count": int(sync_status.get("pre_listing_count") or 0),
        "delisted_count": int(sync_status.get("delisted_count") or 0),
        "code_transition_count": int(sync_status.get("code_transition_count") or 0),
        "source_failure_count": int(sync_status.get("source_failure_count") or 0),
        "unknown_count": int(sync_status.get("unknown_count", unexplained_missing_count) or 0),
        "recommended_action": str(coverage_summary.get("recommended_action") or ""),
        "coverage_summary": coverage_summary,
        "reason": daily_reason,
    }

    artifact_details: list[dict[str, Any]] = []
    artifact_issues: list[str] = []
    for value in critical_artifacts:
        path = Path(value)
        artifact_date = _artifact_date(path)
        artifact_details.append({"path": str(path), "exists": path.exists(), "data_date": artifact_date})
        if not path.exists() or not path.stat().st_size:
            artifact_issues.append(f"关键报告 artifact 缺失：{path.name}")
        elif effective_date and (not artifact_date or artifact_date < effective_date):
            artifact_issues.append(f"{path.name} 数据日期 {artifact_date or '未知'} 落后于 {effective_date}")

    if daily_status in {"failed", "stale"}:
        report_status = daily_status
        report_reason = daily_reason
    elif artifact_issues or daily_status == "degraded":
        report_status = "degraded"
        report_reason = "；".join(artifact_issues + ([daily_reason] if daily_status == "degraded" else []))
    else:
        report_status = "fresh"
        report_reason = f"日线缓存和关键报告 artifacts 已对齐到 {effective_date}。"
    report = {"status": report_status, "reason": report_reason, "artifacts": artifact_details}

    sources = ["full_market_recent_price_cache"]
    if freshness:
        sources.append("data_freshness")
    if sync_status:
        sources.append("market_sync_status")
    sources.extend(Path(value).stem for value in critical_artifacts if Path(value).exists())
    result = {
        "status": report_status,
        "report_date": current.date().isoformat(),
        "latest_trade_date": effective_date,
        "reason": report_reason,
        "sources": sorted(set(sources)),
        "official_push_allowed": report_status == "fresh",
        "realtime": realtime_status,
        "daily_cache": daily,
        "report": report,
        "calendar": calendar.health(),
    }
    result["trusted_price_source"] = select_trusted_price_source(result)
    return result
