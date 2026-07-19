"""Realtime source adapter boundary for intraday alert V2."""

from __future__ import annotations

from datetime import datetime
import importlib
import io
import json
import math
from contextlib import redirect_stdout
import urllib.request
from typing import Protocol

from qq_bot.config import (
    A_STOCK_DATA_RETRY_ATTEMPTS,
    A_STOCK_DATA_STALE_SECONDS,
    A_STOCK_DATA_TIMEOUT_SECONDS,
    QQ_BOT_REALTIME_SOURCE,
)
from qq_bot import realtime_service
from qq_bot.trading_time import is_a_share_trading_time, is_quote_stale


class RealtimeAdapter(Protocol):
    def quote(self, codes: list[str]) -> dict:
        ...

    def sectors(self) -> dict:
        ...


class DisabledRealtimeAdapter:
    def quote(self, codes: list[str]) -> dict:
        return {"status": "disabled", "quotes": {}, "source": "disabled", "reason": "实时数据源未启用。"}

    def sectors(self) -> dict:
        return {"status": "disabled", "sectors": [], "source": "disabled", "reason": "实时板块数据源未启用。"}


class ExistingRealtimeAdapter:
    source = "qq_bot.realtime_service"

    def quote(self, codes: list[str]) -> dict:
        quotes: dict[str, dict] = {}
        try:
            for code in codes:
                data = realtime_service.query_stock_realtime(code)
                if data:
                    quotes[str(code)] = data
        except Exception as exc:
            return {"status": "failed", "quotes": {}, "source": self.source, "reason": str(exc)}
        return {
            "status": "ok" if quotes else "empty",
            "quotes": quotes,
            "source": self.source,
            "reason": "" if quotes else "实时行情返回为空。",
        }

    def sectors(self) -> dict:
        try:
            sectors = realtime_service.query_sector_realtime()
        except Exception as exc:
            return {"status": "failed", "sectors": [], "source": self.source, "reason": str(exc)}
        return {
            "status": "ok" if sectors else "empty",
            "sectors": sectors or [],
            "source": self.source,
            "reason": "" if sectors else "实时板块返回为空。",
        }


def _safe_float(value: object, default: float | None = None) -> float | None:
    try:
        if value is None:
            return default
        text = str(value).strip()
        if text in {"", "nan", "None", "--"}:
            return default
        number = float(text)
        return number if math.isfinite(number) else default
    except Exception:
        return default


def _safe_optional_int(value: object) -> int | None:
    number = _safe_float(value)
    return int(number) if number is not None else None


def _is_non_finite_number(value: object) -> bool:
    try:
        if value is None or str(value).strip() in {"", "--", "None"}:
            return False
        return not math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _norm_code(value: object) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[-6:].zfill(6) if digits else ""


def _first(row: dict, *keys: str) -> object:
    for key in keys:
        if key in row and row.get(key) not in (None, ""):
            return row.get(key)
    return None


def _amount_yuan(row: dict) -> float | None:
    amount = _safe_float(_first(row, "amount_yuan", "amount", "turnover"))
    if amount is not None:
        return amount
    amount_yi = _safe_float(_first(row, "amount_yi"))
    return amount_yi * 100_000_000 if amount_yi is not None else None


def _lead_names(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value or "").replace("，", ",").split(",") if item.strip()]


def _format_tencent_time(value: object) -> str:
    text = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(text) >= 14:
        return f"{text[0:4]}-{text[4:6]}-{text[6:8]} {text[8:10]}:{text[10:12]}:{text[12:14]}"
    return ""


class _TencentAStockDataProvider:
    """Fallback implementation based on the local a-stock-data skill's Tencent recipe."""

    def __init__(self, *, urlopen: object | None = None, now_fn: object | None = None):
        self.urlopen = urlopen or urllib.request.urlopen
        self.now_fn = now_fn or datetime.now

    @staticmethod
    def _prefix(code: str) -> str:
        normalized = _norm_code(code)
        if normalized.startswith(("6", "9")):
            return f"sh{normalized}"
        if normalized.startswith("8"):
            return f"bj{normalized}"
        return f"sz{normalized}"

    def quote(self, codes: list[str], timeout: float) -> list[dict]:
        prefixed = [self._prefix(code) for code in codes if _norm_code(code)]
        if not prefixed:
            return []
        url = "https://qt.gtimg.cn/q=" + ",".join(prefixed)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        response = self.urlopen(request, timeout=timeout)
        text = response.read().decode("gbk", errors="ignore")
        rows: list[dict] = []
        for line in text.strip().split(";"):
            if not line.strip() or "=" not in line or '"' not in line:
                continue
            vals = line.split('"')[1].split("~")
            if len(vals) < 53:
                continue
            numeric_values = (vals[3], vals[32], vals[36], vals[37])
            invalid_numeric = any(_is_non_finite_number(value) for value in numeric_values)
            amount = _safe_float(vals[37])
            rows.append(
                {
                    "code": vals[2],
                    "name": vals[1],
                    "price": _safe_float(vals[3]),
                    "change_pct": _safe_float(vals[32]),
                    "amount": amount * 10000 if amount is not None else None,
                    "volume": _safe_optional_int(vals[36]),
                    "latest_quote_time": _format_tencent_time(vals[30]),
                    "source": "a-stock-data/tencent",
                    "quality_flags": ["invalid_numeric"] if invalid_numeric else [],
                }
            )
        return rows

    def sectors(self, timeout: float) -> list[dict]:
        rows = self._eastmoney_push2delay_sectors(timeout=timeout)
        if rows:
            return rows
        try:
            from qq_bot.realtime_service import query_sector_realtime

            with redirect_stdout(io.StringIO()):
                rows = query_sector_realtime(top_n=50)
        except Exception:
            rows = []
        if not rows:
            try:
                from qq_bot.data_service import query_sector_ranking

                rows = [
                    {
                        "name": item.get("name"),
                        "change_pct": item.get("change_pct"),
                        "breadth": item.get("stock_count"),
                        "lead_names": [item.get("lead_stock")] if item.get("lead_stock") else [],
                        "latest_quote_time": "",
                        "source": "a-stock-data/local-sector-cache",
                    }
                    for item in query_sector_ranking(50)
                ]
            except Exception:
                rows = []
        current = self.now_fn().strftime("%Y-%m-%d %H:%M:%S")
        normalized = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            up_count = _safe_optional_int(item.get("up_count"))
            down_count = _safe_optional_int(item.get("down_count"))
            flat_count = _safe_optional_int(item.get("flat_count"))
            breadth = _safe_optional_int(_first(item, "breadth", "stock_count"))
            if breadth is None and all(value is not None for value in (up_count, down_count, flat_count)):
                breadth = sum(value for value in (up_count, down_count, flat_count) if value is not None)
            numeric_values = (
                item.get("change_pct"),
                item.get("up_count"),
                item.get("down_count"),
                item.get("flat_count"),
                _first(item, "breadth", "stock_count"),
                item.get("leader_change_pct"),
            )
            invalid_numeric = any(_is_non_finite_number(value) for value in numeric_values)
            normalized.append(
                {
                    "name": item.get("name"),
                    "change_pct": _safe_float(item.get("change_pct")),
                    "up_count": up_count,
                    "down_count": down_count,
                    "flat_count": flat_count,
                    "breadth": breadth,
                    "lead_names": _lead_names(item.get("lead_names")),
                    "leader_change_pct": _safe_float(item.get("leader_change_pct")),
                    "latest_quote_time": str(
                        _first(item, "latest_quote_time", "quote_time", "time", "datetime", "trade_time") or ""
                    ),
                    "fetch_time": str(_first(item, "fetch_time", "fetched_at") or current),
                    "source": item.get("source") or "a-stock-data/eastmoney-sector",
                    "quality_flags": ["invalid_numeric"] if invalid_numeric else [],
                }
            )
        return normalized

    def _eastmoney_push2delay_sectors(self, *, timeout: float) -> list[dict]:
        url = (
            "https://push2delay.eastmoney.com/api/qt/clist/get"
            "?pn=1&pz=50&po=1&np=1"
            "&ut=bd1d9ddb04089700cf9c27f6f7426281"
            "&fltt=2&invt=2&fid=f3&fs=m:90+t:2"
            "&fields=f2,f3,f4,f12,f13,f14,f62,f104,f105,f106,f128,f136,f140"
        )
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Referer": "https://quote.eastmoney.com/center/boardlist.html",
                },
            )
            response = self.urlopen(request, timeout=timeout)
            payload = json.loads(response.read().decode("utf-8", errors="ignore"))
        except Exception:
            return []
        rows = ((payload.get("data") or {}).get("diff") or []) if isinstance(payload, dict) else []
        current = self.now_fn().strftime("%Y-%m-%d %H:%M:%S")
        normalized: list[dict] = []
        for item in rows:
            if not isinstance(item, dict) or not item.get("f14"):
                continue
            up_count = _safe_optional_int(item.get("f104"))
            down_count = _safe_optional_int(item.get("f105"))
            flat_count = _safe_optional_int(item.get("f106"))
            counts = (up_count, down_count, flat_count)
            breadth = (
                sum(value for value in counts if value is not None)
                if all(value is not None for value in counts)
                else None
            )
            lead_name = str(item.get("f140") or item.get("f128") or "").strip()
            numeric_values = (
                item.get("f3"),
                item.get("f104"),
                item.get("f105"),
                item.get("f106"),
                item.get("f136"),
            )
            invalid_numeric = any(_is_non_finite_number(value) for value in numeric_values)
            normalized.append(
                {
                    "name": item.get("f14"),
                    "change_pct": _safe_float(item.get("f3")),
                    "up_count": up_count,
                    "down_count": down_count,
                    "flat_count": flat_count,
                    "breadth": breadth,
                    "lead_names": [lead_name] if lead_name else [],
                    "leader_change_pct": _safe_float(item.get("f136")),
                    "latest_quote_time": "",
                    "fetch_time": current,
                    "source": "a-stock-data/eastmoney-sector",
                    "quality_flags": ["invalid_numeric"] if invalid_numeric else [],
                }
            )
        return normalized


class _ProviderRows(list[dict]):
    """List-compatible provider result that preserves upstream status metadata."""

    def __init__(
        self,
        rows: list[dict],
        *,
        status: str = "",
        source: str = "",
        reason: str = "",
        missing_codes: list[str] | None = None,
    ) -> None:
        super().__init__(rows)
        self.status = status
        self.source = source
        self.reason = reason
        self.missing_codes = list(missing_codes or [])


class _ImportAStockDataProvider:
    """Best-effort provider wrapper, kept isolated from business logic."""

    def __init__(self):
        try:
            self.module = importlib.import_module("a_stock_data")
        except ModuleNotFoundError:
            self.module = None
            self.fallback = _TencentAStockDataProvider()
            from qq_bot.hybrid_market_data import create_hybrid_market_data_service

            self.hybrid = create_hybrid_market_data_service()
        else:
            self.fallback = None
            self.hybrid = None

    def quote(self, codes: list[str], timeout: float) -> list[dict]:
        if self.hybrid is not None:
            result = self.hybrid.quotes(codes)
            return _ProviderRows(
                list((result.get("quotes") or {}).values()),
                status=str(result.get("status") or ""),
                source=str(result.get("source") or ""),
                reason=str(result.get("reason") or ""),
                missing_codes=[str(code) for code in result.get("missing_codes") or []],
            )
        for method_name in ("quote", "quotes", "get_realtime_quotes", "get_quotes"):
            method = getattr(self.module, method_name, None)
            if callable(method):
                return list(method(codes, timeout=timeout) or [])
        raise RuntimeError("a-stock-data quote API not found")

    def sectors(self, timeout: float) -> list[dict]:
        if self.fallback is not None:
            return self.fallback.sectors(timeout=timeout)
        for method_name in ("sectors", "get_realtime_sectors", "get_sectors"):
            method = getattr(self.module, method_name, None)
            if callable(method):
                return list(method(timeout=timeout) or [])
        raise RuntimeError("a-stock-data sector API not found")


class AStockDataAdapter(DisabledRealtimeAdapter):
    source = "a-stock-data"

    def __init__(
        self,
        provider: object | None = None,
        *,
        timeout_seconds: float = A_STOCK_DATA_TIMEOUT_SECONDS,
        retry_attempts: int = A_STOCK_DATA_RETRY_ATTEMPTS,
        stale_seconds: int = A_STOCK_DATA_STALE_SECONDS,
        now_fn: object | None = None,
    ):
        self.provider = provider
        self.timeout_seconds = float(timeout_seconds)
        self.retry_attempts = max(1, int(retry_attempts))
        self.stale_seconds = max(0, int(stale_seconds))
        self.now_fn = now_fn or datetime.now

    def _provider(self) -> object:
        if self.provider is None:
            self.provider = _ImportAStockDataProvider()
        return self.provider

    def _call(self, method_name: str, *args: object) -> tuple[list[dict], str, dict]:
        last_error = ""
        for _ in range(self.retry_attempts):
            try:
                method = getattr(self._provider(), method_name)
                result = method(*args, timeout=self.timeout_seconds)
                metadata = {
                    "status": str(getattr(result, "status", "") or ""),
                    "source": str(getattr(result, "source", "") or ""),
                    "reason": str(getattr(result, "reason", "") or ""),
                    "missing_codes": list(getattr(result, "missing_codes", []) or []),
                }
                return list(result or []), "", metadata
            except Exception as exc:
                last_error = str(exc)
        return [], last_error or f"{method_name} failed", {}

    def quote(self, codes: list[str]) -> dict:
        rows, error, upstream = self._call("quote", [str(code) for code in codes])
        if error:
            return {"status": "failed", "quotes": {}, "source": self.source, "reason": error}
        upstream_status = str(upstream.get("status") or "").casefold()
        upstream_source = str(upstream.get("source") or self.source)
        upstream_reason = str(upstream.get("reason") or "")
        missing_codes = [str(code) for code in upstream.get("missing_codes") or []]
        if upstream_status in {"failed", "disabled"}:
            return {
                "status": "failed",
                "quotes": {},
                "source": upstream_source,
                "reason": upstream_reason or "a-stock-data 实时行情失败。",
                "missing_codes": missing_codes,
            }
        if not rows:
            return {
                "status": "empty",
                "quotes": {},
                "source": upstream_source,
                "reason": upstream_reason or "a-stock-data 实时行情返回为空。",
                "missing_codes": missing_codes,
            }

        current = self.now_fn()
        quotes: dict[str, dict] = {}
        invalid_numeric = False
        missing_quote_time = False
        for row in rows:
            if not isinstance(row, dict):
                continue
            code = _norm_code(_first(row, "code", "stock_code", "symbol", "ts_code"))
            if not code:
                continue
            latest_time = str(_first(row, "latest_quote_time", "quote_time", "time", "datetime", "trade_time") or "")
            stale = is_quote_stale(latest_time, now=current, max_delay_seconds=self.stale_seconds)
            numeric_values = [
                _first(row, "price", "last", "close", "latest"),
                _first(row, "change_pct", "pct_chg", "pct", "percent"),
                _first(row, "amount_yuan", "amount", "turnover", "amount_yi"),
                _first(row, "volume", "vol"),
            ]
            row_invalid_numeric = any(_is_non_finite_number(value) for value in numeric_values) or (
                "invalid_numeric" in (row.get("quality_flags") or [])
            )
            invalid_numeric = invalid_numeric or row_invalid_numeric
            row_missing_quote_time = not latest_time
            missing_quote_time = missing_quote_time or row_missing_quote_time
            amount_yuan = _amount_yuan(row)
            quotes[code] = {
                "code": code,
                "name": str(_first(row, "name", "stock_name", "security_name") or ""),
                "price": _safe_float(_first(row, "price", "last", "close", "latest")),
                "change_pct": _safe_float(_first(row, "change_pct", "pct_chg", "pct", "percent")),
                "amount": amount_yuan,
                "amount_yuan": amount_yuan,
                "amount_yi": amount_yuan / 100_000_000 if amount_yuan is not None else None,
                "volume": _safe_optional_int(_first(row, "volume", "vol")),
                "latest_quote_time": latest_time,
                "fetch_time": str(_first(row, "fetch_time", "fetched_at") or current.strftime("%Y-%m-%d %H:%M:%S")),
                "source": str(_first(row, "source") or self.source),
                "stale": stale,
                "quality_flags": [
                    flag
                    for flag, present in (
                        ("invalid_numeric", row_invalid_numeric),
                        ("missing_quote_time", row_missing_quote_time),
                    )
                    if present
                ],
            }
        if not quotes:
            return {"status": "empty", "quotes": {}, "source": self.source, "reason": "a-stock-data 实时行情缺少可识别代码。"}
        all_stale = all(item.get("stale") for item in quotes.values())
        unknown_upstream = upstream_status not in {"", "ok", "empty", "stale", "degraded"}
        if upstream_status == "stale" or (all_stale and is_a_share_trading_time(current)):
            status = "stale"
        elif (
            upstream_status == "degraded"
            or missing_codes
            or invalid_numeric
            or missing_quote_time
            or unknown_upstream
        ):
            status = "degraded"
        else:
            status = "ok"
        reason = "实时行情时间滞后。" if status == "stale" else upstream_reason
        actual_source = str(next(iter(quotes.values())).get("source") or self.source)
        result = {
            "status": status,
            "quotes": quotes,
            "source": actual_source,
            "reason": reason,
            "quality_flags": [
                flag
                for flag, present in (
                    ("invalid_numeric", invalid_numeric),
                    ("missing_quote_time", missing_quote_time),
                )
                if present
            ],
        }
        if missing_codes:
            result["missing_codes"] = missing_codes
        return result

    def sectors(self) -> dict:
        rows, error, upstream = self._call("sectors")
        if error:
            return {"status": "failed", "sectors": [], "source": self.source, "reason": error}
        upstream_status = str(upstream.get("status") or "").casefold()
        upstream_source = str(upstream.get("source") or self.source)
        upstream_reason = str(upstream.get("reason") or "")
        if upstream_status in {"failed", "disabled"}:
            return {
                "status": "failed",
                "sectors": [],
                "source": upstream_source,
                "reason": upstream_reason or "a-stock-data 实时板块失败。",
            }
        if not rows:
            return {
                "status": "empty",
                "sectors": [],
                "source": upstream_source,
                "reason": upstream_reason or "a-stock-data 实时板块返回为空。",
            }

        current = self.now_fn()
        sectors = []
        invalid_numeric = False
        missing_quote_time = False
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = str(_first(row, "name", "sector_name", "board_name", "concept_name") or "").strip()
            if not name:
                continue
            latest_time = str(_first(row, "latest_quote_time", "quote_time", "time", "datetime", "trade_time") or "")
            stale = is_quote_stale(latest_time, now=current, max_delay_seconds=self.stale_seconds)
            numeric_values = [
                _first(row, "change_pct", "pct_chg", "pct", "board_change_pct"),
                _first(row, "up_count", "rising_count"),
                _first(row, "down_count", "falling_count"),
                _first(row, "flat_count", "unchanged_count"),
                _first(row, "breadth", "stock_count", "constituent_count"),
                _first(row, "leader_change_pct", "lead_change_pct"),
            ]
            row_invalid_numeric = any(_is_non_finite_number(value) for value in numeric_values) or (
                "invalid_numeric" in (row.get("quality_flags") or [])
            )
            invalid_numeric = invalid_numeric or row_invalid_numeric
            row_missing_quote_time = not latest_time
            missing_quote_time = missing_quote_time or row_missing_quote_time
            up_count = _safe_optional_int(_first(row, "up_count", "rising_count"))
            down_count = _safe_optional_int(_first(row, "down_count", "falling_count"))
            flat_count = _safe_optional_int(_first(row, "flat_count", "unchanged_count"))
            breadth = _safe_optional_int(_first(row, "breadth", "stock_count", "constituent_count"))
            if breadth is None and all(value is not None for value in (up_count, down_count, flat_count)):
                breadth = sum(value for value in (up_count, down_count, flat_count) if value is not None)
            sectors.append(
                {
                    "name": name,
                    "change_pct": _safe_float(_first(row, "change_pct", "pct_chg", "pct", "board_change_pct")),
                    "up_count": up_count,
                    "down_count": down_count,
                    "flat_count": flat_count,
                    "breadth": breadth,
                    "lead_names": _lead_names(_first(row, "lead_names", "lead_stock", "leaders")),
                    "leader_change_pct": _safe_float(_first(row, "leader_change_pct", "lead_change_pct")),
                    "latest_quote_time": latest_time,
                    "fetch_time": str(
                        _first(row, "fetch_time", "fetched_at") or current.strftime("%Y-%m-%d %H:%M:%S")
                    ),
                    "source": str(_first(row, "source") or upstream_source),
                    "stale": stale,
                    "quality_flags": [
                        flag
                        for flag, present in (
                            ("invalid_numeric", row_invalid_numeric),
                            ("missing_quote_time", row_missing_quote_time),
                        )
                        if present
                    ],
                }
            )
        if not sectors:
            return {
                "status": "empty",
                "sectors": [],
                "source": upstream_source,
                "reason": upstream_reason or "a-stock-data 实时板块缺少可识别名称。",
            }
        all_stale = all(item.get("stale") for item in sectors)
        locally_stale = all_stale and is_a_share_trading_time(current)
        unknown_upstream = upstream_status not in {"", "ok", "empty", "stale", "degraded"}
        if upstream_status == "stale" or locally_stale:
            status = "stale"
        elif upstream_status == "degraded" or invalid_numeric or missing_quote_time or unknown_upstream:
            status = "degraded"
        else:
            status = "ok"
        if status == "stale":
            reason = upstream_reason if upstream_status == "stale" and upstream_reason else "实时板块时间滞后。"
        else:
            reason = upstream_reason
        actual_source = str(sectors[0].get("source") or self.source)
        quality_flags = [
            flag
            for flag, present in (
                ("invalid_numeric", invalid_numeric),
                ("missing_quote_time", missing_quote_time),
            )
            if present
        ]
        return {
            "status": status,
            "sectors": sectors,
            "source": actual_source,
            "reason": reason,
            "quality_flags": quality_flags,
        }


def create_realtime_adapter() -> RealtimeAdapter:
    if QQ_BOT_REALTIME_SOURCE == "existing":
        return ExistingRealtimeAdapter()
    if QQ_BOT_REALTIME_SOURCE == "a-stock-data":
        return AStockDataAdapter()
    return DisabledRealtimeAdapter()
