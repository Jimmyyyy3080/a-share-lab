"""Idempotent post-close synchronization for the full-market daily cache."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable, Iterator

import pandas as pd

from qq_bot.market_data_clients import BaoStockDailyClient, MootdxMarketClient, TencentQuoteClient, normalize_code, safe_float
from qq_bot.partition_ledger import PartitionLedger, PartitionTrustRecord
from qq_bot.security_master import SecurityMaster
from qq_bot.trading_calendar import TradingCalendarService, get_trading_calendar


CACHE_COLUMNS = [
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
]


def load_stock_universe(cache_path: str | Path, basic_paths: list[str | Path] | None = None) -> list[str]:
    codes: set[str] = set()
    cache = Path(cache_path)
    if cache.exists() and cache.stat().st_size:
        try:
            with pd.read_csv(cache, usecols=["stock_code"], dtype={"stock_code": str}, chunksize=250_000) as reader:
                for chunk in reader:
                    codes.update(code for code in map(normalize_code, chunk["stock_code"]) if code)
        except (ValueError, OSError, pd.errors.ParserError):
            pass
    for value in basic_paths or []:
        path = Path(value)
        if not path.exists() or not path.stat().st_size:
            continue
        try:
            frame = pd.read_csv(path, usecols=["stock_code"], dtype={"stock_code": str})
        except (ValueError, OSError, pd.errors.ParserError):
            continue
        codes.update(code for code in map(normalize_code, frame["stock_code"]) if code)
    return sorted(codes)


def classify_missing_symbols(
    codes: list[str],
    master: SecurityMaster,
    *,
    target_date: str,
    previous_close_dates: dict[str, str] | None = None,
    observed_no_trade_codes: set[str] | None = None,
) -> dict[str, Any]:
    previous = previous_close_dates or {}
    observed_no_trade = {normalize_code(code) for code in observed_no_trade_codes or set()}
    suspended: list[dict[str, str]] = []
    inactive: list[dict[str, str]] = []
    pre_listing: list[dict[str, str]] = []
    delisted: list[dict[str, str]] = []
    transitions: list[dict[str, str]] = []
    unexplained: list[str] = []
    for raw_code in codes:
        code = normalize_code(raw_code)
        resolution = master.resolve(code)
        record = resolution.record if resolution.status == "resolved" else None
        base = {
            "code": code,
            "name": record.name if record is not None else "",
            "previous_close_date": previous.get(code, ""),
            "target_date": target_date,
        }
        if record is not None and record.code != code:
            transitions.append({**base, "current_code": record.code, "reason": "code_transition"})
        elif record is not None and (
            (record.list_date and record.list_date > target_date)
            or (record.listing_status == "pre_listing" and not record.list_date)
        ):
            item = {**base, "listing_status": "pre_listing"}
            inactive.append(item)
            pre_listing.append(item)
        elif record is not None and (
            (record.delist_date and record.delist_date <= target_date)
            or (record.listing_status == "delisted" and not record.delist_date)
        ):
            item = {**base, "listing_status": "delisted"}
            inactive.append(item)
            delisted.append(item)
        elif code in observed_no_trade or (record is not None and record.trading_status == "suspended"):
            suspended.append({**base, "reason": "no_trade_quote" if code in observed_no_trade else "suspended"})
        else:
            unexplained.append(code)
    explained_count = len(suspended) + len(inactive) + len(transitions)
    return {
        "suspended": suspended,
        "suspended_count": len(suspended),
        "not_listed_or_delisted": inactive,
        "not_listed_or_delisted_count": len(inactive),
        "pre_listing": pre_listing,
        "pre_listing_count": len(pre_listing),
        "delisted": delisted,
        "delisted_count": len(delisted),
        "code_transition": transitions,
        "code_transition_count": len(transitions),
        "explained_missing_count": explained_count,
        "unexplained_missing": unexplained,
        "unexplained_missing_count": len(unexplained),
        "unknown_count": len(unexplained),
        "source_failure_count": 0,
    }


def _previous_close_dates(cache_path: Path, codes: list[str]) -> dict[str, str]:
    wanted = set(codes)
    latest: dict[str, str] = {}
    if not wanted or not cache_path.exists() or not cache_path.stat().st_size:
        return latest
    try:
        with pd.read_csv(cache_path, usecols=["stock_code", "date"], dtype={"stock_code": str}, chunksize=250_000) as reader:
            for chunk in reader:
                chunk["stock_code"] = chunk["stock_code"].map(normalize_code)
                subset = chunk.loc[chunk["stock_code"].isin(wanted)]
                for code, value in subset.groupby("stock_code")["date"].max().items():
                    latest[str(code)] = max(latest.get(str(code), ""), str(value)[:10])
    except (ValueError, OSError, pd.errors.ParserError):
        return {}
    return latest


def load_valid_target_rows(
    cache_path: str | Path,
    target_date: str,
    codes: list[str],
) -> dict[str, dict[str, Any]]:
    """Load already-verified target-date rows for symbols missed by live sources."""
    path = Path(cache_path)
    wanted = {normalize_code(code) for code in codes if normalize_code(code)}
    valid: dict[str, dict[str, Any]] = {}
    if not wanted or not path.exists() or not path.stat().st_size:
        return valid
    try:
        with pd.read_csv(path, dtype={"stock_code": str}, chunksize=250_000) as reader:
            for chunk in reader:
                if "stock_code" not in chunk or "date" not in chunk:
                    return {}
                chunk["stock_code"] = chunk["stock_code"].map(normalize_code)
                subset = chunk.loc[
                    chunk["stock_code"].isin(wanted)
                    & chunk["date"].astype(str).str.slice(0, 10).eq(target_date)
                ]
                for raw in subset.to_dict(orient="records"):
                    source = str(raw.get("source") or "").strip()
                    if not source:
                        continue
                    row, _ = bar_to_daily_row(
                        raw,
                        target_date,
                        updated_at=str(raw.get("updated_at") or ""),
                    )
                    if row:
                        valid[row["stock_code"]] = row
    except (ValueError, OSError, pd.errors.ParserError):
        return {}
    return valid


def resolve_target_date(
    now: datetime,
    explicit: str = "",
    *,
    calendar_service: TradingCalendarService | Any | None = None,
) -> str:
    if explicit:
        try:
            return datetime.strptime(explicit, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return ""
    calendar = calendar_service or get_trading_calendar()
    return now.date().isoformat() if calendar.is_session(now.date()) else ""


def _valid_ohlc(open_value: float, high: float, low: float, close: float) -> bool:
    return low <= min(open_value, close) <= max(open_value, close) <= high and low <= high


def _is_no_trade_quote(quote: dict[str, Any]) -> bool:
    volume = safe_float(quote.get("volume"), 0.0) or 0.0
    amount = safe_float(quote.get("amount"), 0.0) or 0.0
    ohlc = [safe_float(quote.get(key)) for key in ("open", "high", "low")]
    return volume == 0 and amount == 0 and all(value is None or value <= 0 for value in ohlc)


def quote_to_daily_row(quote: dict[str, Any], target_date: str, *, updated_at: str = "") -> tuple[dict[str, Any] | None, str]:
    code = normalize_code(quote.get("code"))
    quote_time = str(quote.get("latest_quote_time") or "")
    if not code:
        return None, "invalid_code"
    if quote_time[:10] != target_date:
        return None, "quote_date_mismatch"
    open_value = safe_float(quote.get("open"))
    high = safe_float(quote.get("high"))
    low = safe_float(quote.get("low"))
    close = safe_float(quote.get("price") if quote.get("price") is not None else quote.get("close"))
    if any(value is None or value <= 0 for value in (open_value, high, low, close)):
        return None, "invalid_price"
    assert open_value is not None and high is not None and low is not None and close is not None
    if not _valid_ohlc(open_value, high, low, close):
        return None, "invalid_ohlc"
    volume = safe_float(quote.get("volume"), 0.0) or 0.0
    amount = safe_float(quote.get("amount"), 0.0) or 0.0
    if volume < 0 or amount < 0:
        return None, "invalid_volume_or_amount"
    return {
        "stock_code": code,
        "date": target_date,
        "open": open_value,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "amount": amount,
        "adjust_flag": "unadjusted",
        "source": str(quote.get("source") or "a-stock-data/tencent"),
        "updated_at": updated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }, ""


def bar_to_daily_row(bar: dict[str, Any], target_date: str, *, updated_at: str = "") -> tuple[dict[str, Any] | None, str]:
    return quote_to_daily_row(
        {
            "code": bar.get("stock_code") or bar.get("code"),
            "open": bar.get("open"),
            "high": bar.get("high"),
            "low": bar.get("low"),
            "close": bar.get("close"),
            "volume": bar.get("volume"),
            "amount": bar.get("amount"),
            "latest_quote_time": f"{bar.get('date')} 15:00:00",
            "source": bar.get("source") or "a-stock-data/mootdx",
        },
        target_date,
        updated_at=updated_at,
    )


@contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class MarketEODSync:
    def __init__(
        self,
        *,
        cache_path: str | Path,
        status_path: str | Path,
        lock_path: str | Path,
        ledger_path: str | Path | None = None,
        basic_paths: list[str | Path] | None = None,
        security_master_path: str | Path | None = None,
        tencent: Any | None = None,
        mootdx: Any | None = None,
        baostock: Any | None = None,
        min_coverage_ratio: float = 0.85,
        min_coverage_count: int = 3000,
        now_fn: Callable[[], datetime] | None = None,
        calendar_service: TradingCalendarService | Any | None = None,
    ) -> None:
        self.cache_path = Path(cache_path)
        self.status_path = Path(status_path)
        self.lock_path = Path(lock_path)
        self.ledger_path = Path(ledger_path) if ledger_path else None
        self.basic_paths = list(basic_paths or [])
        self.security_master_path = Path(security_master_path) if security_master_path else None
        self.tencent = tencent or TencentQuoteClient()
        self.mootdx = mootdx or MootdxMarketClient()
        self.baostock = baostock
        self.min_coverage_ratio = max(0.0, min(1.0, float(min_coverage_ratio)))
        self.min_coverage_count = max(1, int(min_coverage_count))
        self.now_fn = now_fn or datetime.now
        self.calendar_service = calendar_service or get_trading_calendar()

    @classmethod
    def from_config(cls) -> "MarketEODSync":
        from qq_bot.config import (
            DAILY_PARTITION_LEDGER_PATH,
            DATA_DIR,
            MARKET_CACHE_PATH,
            MARKET_SYNC_LOCK_PATH,
            MARKET_SYNC_MIN_COVERAGE_COUNT,
            MARKET_SYNC_MIN_COVERAGE_RATIO,
            MARKET_SYNC_STATUS_PATH,
            OUTPUTS_DIR,
            SECURITY_MASTER_PATH,
        )
        from qq_bot.hybrid_market_data import create_hybrid_market_data_service

        service = create_hybrid_market_data_service()
        return cls(
            cache_path=MARKET_CACHE_PATH,
            status_path=MARKET_SYNC_STATUS_PATH,
            lock_path=MARKET_SYNC_LOCK_PATH,
            ledger_path=DAILY_PARTITION_LEDGER_PATH,
            basic_paths=[DATA_DIR / "stock_basic_cache.csv", OUTPUTS_DIR / "stock_basic_cache.csv"],
            security_master_path=SECURITY_MASTER_PATH,
            tencent=service.tencent,
            mootdx=service.mootdx,
            baostock=BaoStockDailyClient(),
            min_coverage_ratio=MARKET_SYNC_MIN_COVERAGE_RATIO,
            min_coverage_count=MARKET_SYNC_MIN_COVERAGE_COUNT,
        )

    def _write_status(self, payload: dict[str, Any]) -> None:
        self.status_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.status_path.with_suffix(self.status_path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.status_path)

    def _record_partition(self, payload: dict[str, Any]) -> None:
        if self.ledger_path is None or not str(payload.get("target_date") or ""):
            return
        PartitionLedger(self.ledger_path).upsert(PartitionTrustRecord.from_sync_result(payload))

    def _atomic_merge(self, target_date: str, rows: list[dict[str, Any]]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=f".{self.cache_path.name}.", suffix=".tmp", dir=self.cache_path.parent)
        os.close(descriptor)
        temporary = Path(temporary_name)
        wrote_header = False
        try:
            if self.cache_path.exists() and self.cache_path.stat().st_size:
                with pd.read_csv(self.cache_path, dtype={"stock_code": str}, chunksize=250_000) as reader:
                    for chunk in reader:
                        for column in CACHE_COLUMNS:
                            if column not in chunk.columns:
                                chunk[column] = ""
                        filtered = chunk.loc[chunk["date"].astype(str) != target_date, CACHE_COLUMNS]
                        filtered.to_csv(temporary, mode="a", index=False, header=not wrote_header)
                        wrote_header = True
            new_frame = pd.DataFrame(rows, columns=CACHE_COLUMNS).drop_duplicates(["stock_code", "date"], keep="last")
            new_frame = new_frame.sort_values(["stock_code", "date"])
            new_frame.to_csv(temporary, mode="a", index=False, header=not wrote_header)
            with temporary.open("rb") as handle:
                os.fsync(handle.fileno())
            os.replace(temporary, self.cache_path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def run(
        self,
        *,
        target_date: str = "",
        dry_run: bool = False,
        retry_missing: bool = True,
        max_retry_symbols: int = 300,
        historical_mode: bool = False,
        history_offset: int = 30,
        batch_size: int = 300,
    ) -> dict[str, Any]:
        started = time.monotonic()
        current = self.now_fn()
        target = resolve_target_date(current, explicit=target_date, calendar_service=self.calendar_service)
        base = {
            "generated_at": current.isoformat(timespec="seconds"),
            "target_date": target,
            "cache_path": str(self.cache_path),
            "calendar": self.calendar_service.health(),
        }
        if not target:
            calendar_reason = str(self.calendar_service.health().get("reason") or "")
            reason = "交易日历不可用，自动同步已关闭。" if calendar_reason else "当前不是交易所交易日，未指定目标交易日。"
            payload = {**base, "result": "skipped_non_trading_day", "reason": reason}
            self._write_status(payload)
            return payload

        with exclusive_lock(self.lock_path):
            universe = load_stock_universe(self.cache_path, self.basic_paths)
            if not universe:
                payload = {**base, "result": "failed", "reason": "股票代码池为空。", "universe_count": 0}
                self._write_status(payload)
                self._record_partition(payload)
                return payload

            updated_at = current.strftime("%Y-%m-%d %H:%M:%S")
            failures: list[dict[str, str]] = []
            quote_rows: list[dict[str, Any]] = []
            if not historical_mode:
                try:
                    quote_rows = list(self.tencent.quote(universe) or [])
                except Exception as exc:  # noqa: BLE001
                    failures.append({"source": "tencent", "reason": str(exc)})
            observed_no_trade = {
                normalize_code(quote.get("code"))
                for quote in quote_rows
                if normalize_code(quote.get("code")) and _is_no_trade_quote(quote)
            }

            valid: dict[str, dict[str, Any]] = {}
            historical_no_trade: set[str] = set()
            for quote in quote_rows:
                row, reason = quote_to_daily_row(quote, target, updated_at=updated_at)
                if row:
                    valid[row["stock_code"]] = row
                elif reason:
                    failures.append({"code": normalize_code(quote.get("code")), "source": "tencent", "reason": reason})

            tencent_count = len(valid)
            missing = [code for code in universe if code not in valid]
            mootdx_count = 0
            baostock_count = 0
            retry_limit = max(0, int(max_retry_symbols))
            retry_codes = missing[:retry_limit] if retry_missing else []
            retry_skipped_count = max(0, len(missing) - len(retry_codes)) if retry_missing else len(missing)
            retry_batch_count = 0
            if retry_codes:
                size = max(1, int(batch_size or 1))
                offset = max(5, int(history_offset or 5)) if historical_mode else 5
                for start in range(0, len(retry_codes), size):
                    batch = retry_codes[start : start + size]
                    retry_batch_count += 1
                    try:
                        bar_map = self.mootdx.daily_bars(batch, offset=offset)
                    except Exception as exc:  # noqa: BLE001
                        failures.append({"source": "mootdx", "reason": str(exc)})
                        continue
                    for code in batch:
                        candidates = [bar for bar in bar_map.get(code, []) if str(bar.get("date")) == target]
                        if not candidates:
                            available_dates = sorted(
                                str(bar.get("date"))[:10]
                                for bar in bar_map.get(code, [])
                                if str(bar.get("date"))[:10]
                            )
                            if any(value < target for value in available_dates) and any(
                                value > target for value in available_dates
                            ):
                                historical_no_trade.add(code)
                            continue
                        row, reason = bar_to_daily_row(candidates[-1], target, updated_at=updated_at)
                        if row:
                            valid[code] = row
                            mootdx_count += 1
                        elif reason:
                            failures.append({"code": code, "source": "mootdx", "reason": reason})

            if historical_mode and self.baostock is not None:
                remaining = [code for code in universe if code not in valid and code not in historical_no_trade]
                if remaining:
                    try:
                        fallback_map = self.baostock.daily_bars(remaining, target_date=target)
                    except Exception as exc:  # noqa: BLE001 - preserve the primary-source result.
                        failures.append({"source": "baostock", "reason": str(exc)})
                        fallback_map = {}
                    for code in remaining:
                        candidates = [bar for bar in fallback_map.get(code, []) if str(bar.get("date")) == target]
                        if not candidates:
                            continue
                        row, reason = bar_to_daily_row(candidates[-1], target, updated_at=updated_at)
                        if row:
                            valid[code] = row
                            baostock_count += 1
                        elif reason:
                            failures.append({"code": code, "source": "baostock", "reason": reason})

            missing = [code for code in universe if code not in valid]
            existing_rows = load_valid_target_rows(self.cache_path, target, missing)
            for code, row in existing_rows.items():
                if code not in valid:
                    valid[code] = row
            existing_cache_count = len(existing_rows)

            unresolved = [code for code in universe if code not in valid]
            master = SecurityMaster.load(self.security_master_path) if self.security_master_path else SecurityMaster(())
            gap_status = classify_missing_symbols(
                unresolved,
                master,
                target_date=target,
                previous_close_dates=_previous_close_dates(self.cache_path, unresolved),
                observed_no_trade_codes=observed_no_trade | historical_no_trade,
            )
            count = len(valid)
            eligible_count = max(0, len(universe) - int(gap_status["explained_missing_count"]))
            coverage_ratio = count / eligible_count if eligible_count else 1.0
            threshold = min(self.min_coverage_count, max(1, int(eligible_count * self.min_coverage_ratio))) if eligible_count else 0
            coverage_ok = (
                not gap_status["unexplained_missing_count"]
                and count >= threshold
                and (eligible_count == 0 or coverage_ratio >= min(self.min_coverage_ratio, threshold / eligible_count))
            )
            if dry_run:
                result = "dry_run"
            elif not valid:
                result = "failed"
            elif not coverage_ok:
                result = "degraded"
            else:
                self._atomic_merge(target, list(valid.values()))
                result = "success"

            payload = {
                **base,
                "result": result,
                "reason": "" if result in {"success", "dry_run"} else ("未取得有效行情。" if not valid else "当日覆盖未达到阈值。"),
                "universe_count": len(universe),
                "eligible_universe_count": eligible_count,
                "tencent_count": tencent_count,
                "mootdx_fill_count": mootdx_count,
                "baostock_fill_count": baostock_count,
                "mootdx_retry_requested_count": len(retry_codes),
                "mootdx_retry_skipped_count": retry_skipped_count,
                "mootdx_retry_batch_count": retry_batch_count,
                "historical_mode": bool(historical_mode),
                "history_offset": max(5, int(history_offset or 5)) if historical_mode else 5,
                "existing_cache_fill_count": existing_cache_count,
                "final_count": count,
                "sources": sorted(
                    {
                        source
                        for source, used in (
                            ("a-stock-data/tencent", tencent_count),
                            ("a-stock-data/mootdx", mootdx_count),
                            ("baostock/query_history_k_data_plus", baostock_count),
                            ("full_market_recent_price_cache", existing_cache_count),
                        )
                        if used
                    }
                ),
                "coverage_ratio": round(coverage_ratio, 6),
                "coverage_threshold": threshold,
                "coverage_ok": coverage_ok,
                "missing_count": len(unresolved),
                "missing_codes": unresolved[:200],
                **gap_status,
                "validation_failure_count": len(failures),
                "validation_failures": failures[:200],
                "duration_seconds": round(time.monotonic() - started, 3),
            }
            self._write_status(payload)
            self._record_partition(payload)
            return payload
