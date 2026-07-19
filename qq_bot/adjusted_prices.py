"""Separate, validated forward-adjusted price view for calculations."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import pandas as pd


PRICE_COLUMNS = (
    "stock_code",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "adjust_flag",
    "source",
    "updated_at",
)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def validate_adjusted_prices(
    path: str | Path,
    *,
    expected_latest_date: str = "",
    extreme_return_pct: float = 100.0,
) -> dict[str, Any]:
    source = Path(path)
    if not source.exists() or not source.stat().st_size:
        return {"status": "failed", "reason": "QFQ price store is missing.", "path": str(source)}
    row_count = 0
    codes: set[str] = set()
    latest_date = ""
    duplicate_count = 0
    invalid_ohlc_count = 0
    invalid_basis_count = 0
    extreme_return_count = 0
    order_violation_count = 0
    last_key: tuple[str, str] | None = None
    last_close: dict[str, float] = {}
    required = set(PRICE_COLUMNS)
    try:
        with pd.read_csv(source, dtype={"stock_code": str, "date": str}, chunksize=250_000) as reader:
            for chunk in reader:
                missing = required - set(chunk.columns)
                if missing:
                    raise ValueError(f"missing columns: {sorted(missing)}")
                chunk = chunk.loc[:, PRICE_COLUMNS].copy()
                chunk["stock_code"] = chunk["stock_code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
                chunk["date"] = chunk["date"].astype(str).str[:10]
                numeric = {}
                for column in ("open", "high", "low", "close"):
                    numeric[column] = pd.to_numeric(chunk[column], errors="coerce")
                invalid_ohlc_count += int(
                    (
                        numeric["open"].isna()
                        | numeric["high"].isna()
                        | numeric["low"].isna()
                        | numeric["close"].isna()
                        | (numeric["low"] > numeric["open"])
                        | (numeric["low"] > numeric["close"])
                        | (numeric["high"] < numeric["open"])
                        | (numeric["high"] < numeric["close"])
                        | (numeric["low"] > numeric["high"])
                    ).sum()
                )
                invalid_basis_count += int((chunk["adjust_flag"].astype(str).str.lower() != "qfq").sum())
                duplicate_count += int(chunk.duplicated(["stock_code", "date"]).sum())
                for code, day, close in zip(chunk["stock_code"], chunk["date"], numeric["close"]):
                    key = (str(code), str(day))
                    if last_key is not None:
                        if key == last_key:
                            duplicate_count += 1
                        elif key < last_key:
                            order_violation_count += 1
                    previous = last_close.get(str(code))
                    if previous and pd.notna(close):
                        change = abs((float(close) / previous - 1) * 100)
                        if change > float(extreme_return_pct):
                            extreme_return_count += 1
                    if pd.notna(close) and float(close) > 0:
                        last_close[str(code)] = float(close)
                    last_key = key
                row_count += len(chunk)
                codes.update(chunk["stock_code"].unique())
                if not chunk.empty:
                    latest_date = max(latest_date, str(chunk["date"].max()))
    except Exception as exc:
        return {"status": "failed", "reason": f"QFQ price store is unreadable: {exc}", "path": str(source)}

    reasons: list[str] = []
    if invalid_basis_count:
        reasons.append(f"adjust_flag is not qfq for {invalid_basis_count} rows")
    if duplicate_count:
        reasons.append(f"duplicate code/date keys: {duplicate_count}")
    if invalid_ohlc_count:
        reasons.append(f"invalid OHLC rows: {invalid_ohlc_count}")
    if order_violation_count:
        reasons.append(f"store is not sorted by code/date: {order_violation_count}")
    if expected_latest_date and latest_date != expected_latest_date:
        reasons.append(f"latest QFQ date {latest_date or 'missing'} does not match {expected_latest_date}")
    status = "failed" if reasons else "degraded" if extreme_return_count else "ok"
    if extreme_return_count:
        reasons.append(f"extreme adjusted returns require review: {extreme_return_count}")
    return {
        "status": status,
        "reason": "; ".join(reasons),
        "path": str(source),
        "price_basis": "qfq",
        "adjustment_source": "baostock.adjustflag=2",
        "row_count": row_count,
        "stock_count": len(codes),
        "latest_date": latest_date,
        "duplicate_count": duplicate_count,
        "invalid_ohlc_count": invalid_ohlc_count,
        "invalid_basis_count": invalid_basis_count,
        "order_violation_count": order_violation_count,
        "extreme_return_count": extreme_return_count,
    }


@dataclass(frozen=True)
class PriceBasisSelection:
    path: Path
    basis: str
    status: str
    source: str
    reason: str


class PriceBasisRouter:
    def __init__(
        self,
        *,
        raw_path: str | Path,
        qfq_path: str | Path,
        status_path: str | Path,
        minimum_coverage_ratio: float = 0.95,
    ) -> None:
        self.raw_path = Path(raw_path)
        self.qfq_path = Path(qfq_path)
        self.status_path = Path(status_path)
        self.minimum_coverage_ratio = max(0.0, min(1.0, float(minimum_coverage_ratio)))

    def for_audit(self) -> PriceBasisSelection:
        return PriceBasisSelection(
            path=self.raw_path,
            basis="unadjusted",
            status="ready" if self.raw_path.exists() else "failed",
            source="canonical_full_market_cache",
            reason="Canonical unadjusted prices are used for audit and reconciliation.",
        )

    def for_calculation(self, *, expected_latest_date: str = "") -> PriceBasisSelection:
        manifest = _read_json(self.status_path)
        validation = validate_adjusted_prices(self.qfq_path, expected_latest_date=expected_latest_date)
        manifest_date = str(manifest.get("latest_date") or "")
        coverage = float(manifest.get("coverage_ratio") or 0.0)
        ready = (
            manifest.get("result") == "success"
            and validation.get("status") == "ok"
            and coverage >= self.minimum_coverage_ratio
            and (not expected_latest_date or manifest_date == expected_latest_date)
        )
        if ready:
            return PriceBasisSelection(
                path=self.qfq_path,
                basis="qfq",
                status="ready",
                source=str(validation.get("adjustment_source") or "baostock.adjustflag=2"),
                reason="Validated forward-adjusted calculation view.",
            )
        reasons = [
            str(validation.get("reason") or "QFQ validation did not pass."),
            f"manifest_result={manifest.get('result') or 'missing'}",
            f"coverage_ratio={coverage:.4f}",
        ]
        return PriceBasisSelection(
            path=self.raw_path,
            basis="unadjusted",
            status="degraded",
            source="canonical_full_market_cache",
            reason="QFQ unavailable; explicit unadjusted fallback. " + "; ".join(filter(None, reasons)),
        )


def expected_raw_latest_date(freshness_path: str | Path) -> str:
    payload = _read_json(Path(freshness_path))
    metadata = payload.get("full_market_cache") if isinstance(payload.get("full_market_cache"), dict) else {}
    return str(metadata.get("latest_trade_date") or payload.get("latest_trade_date") or "")[:10]


def create_price_basis_router() -> PriceBasisRouter:
    from qq_bot.config import (
        ADJUSTED_PRICE_CACHE_PATH,
        ADJUSTED_PRICE_MIN_COVERAGE_RATIO,
        ADJUSTED_PRICE_STATUS_PATH,
        MARKET_CACHE_PATH,
    )

    return PriceBasisRouter(
        raw_path=MARKET_CACHE_PATH,
        qfq_path=ADJUSTED_PRICE_CACHE_PATH,
        status_path=ADJUSTED_PRICE_STATUS_PATH,
        minimum_coverage_ratio=ADJUSTED_PRICE_MIN_COVERAGE_RATIO,
    )
