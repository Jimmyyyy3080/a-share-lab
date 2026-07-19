"""Vendor clients used by the hybrid A-share market-data layer."""

from __future__ import annotations

from datetime import datetime
import math
import socket
from typing import Any, Callable, Iterable
import urllib.request


DEFAULT_TDX_SERVERS: tuple[tuple[str, int], ...] = (
    ("119.97.185.59", 7709),
    ("124.70.133.119", 7709),
    ("116.205.183.150", 7709),
    ("123.60.73.44", 7709),
    ("116.205.163.254", 7709),
    ("121.36.225.169", 7709),
)


def normalize_code(value: object) -> str:
    digits = "".join(char for char in str(value or "") if char.isdigit())
    if len(digits) < 6:
        return ""
    code = digits[-6:]
    return code if code.startswith(("0", "3", "4", "6", "8", "9")) else ""


def safe_float(value: object, default: float | None = None) -> float | None:
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return default
        text = str(value).strip()
        if text in {"", "--", "None", "nan"}:
            return default
        return float(text)
    except (TypeError, ValueError):
        return default


def safe_int(value: object, default: int = 0) -> int:
    number = safe_float(value)
    return int(number) if number is not None else default


def format_tencent_time(value: object) -> str:
    digits = "".join(char for char in str(value or "") if char.isdigit())
    if len(digits) < 14:
        return ""
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]} {digits[8:10]}:{digits[10:12]}:{digits[12:14]}"


def _chunks(values: list[str], size: int) -> Iterable[list[str]]:
    for start in range(0, len(values), max(1, size)):
        yield values[start : start + max(1, size)]


class TencentQuoteClient:
    source = "a-stock-data/tencent"

    def __init__(
        self,
        *,
        urlopen: Callable[..., Any] | None = None,
        timeout: float = 3.0,
        retries: int = 2,
        batch_size: int = 50,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.urlopen = urlopen or urllib.request.urlopen
        self.timeout = float(timeout)
        self.retries = max(1, int(retries))
        self.batch_size = max(1, int(batch_size))
        self.now_fn = now_fn or datetime.now
        self.last_error = ""

    @staticmethod
    def _prefix(code: str) -> str:
        if code.startswith(("6", "9")):
            return f"sh{code}"
        if code.startswith("8"):
            return f"bj{code}"
        return f"sz{code}"

    def _request(self, codes: list[str]) -> str:
        url = "https://qt.gtimg.cn/q=" + ",".join(self._prefix(code) for code in codes)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        last_error = ""
        for _ in range(self.retries):
            try:
                response = self.urlopen(request, timeout=self.timeout)
                return response.read().decode("gbk", errors="ignore")
            except Exception as exc:  # noqa: BLE001 - vendor failures are normalized.
                last_error = str(exc)
        self.last_error = last_error or "Tencent quote request failed"
        return ""

    def quote(self, codes: list[str]) -> list[dict[str, Any]]:
        normalized = list(dict.fromkeys(code for code in map(normalize_code, codes) if code))
        rows: list[dict[str, Any]] = []
        fetched_at = self.now_fn().strftime("%Y-%m-%d %H:%M:%S")
        for batch in _chunks(normalized, self.batch_size):
            text = self._request(batch)
            for line in text.split(";"):
                if "=" not in line or '"' not in line:
                    continue
                values = line.split('"', 2)[1].split("~")
                if len(values) < 53:
                    continue
                code = normalize_code(values[2])
                if not code:
                    continue
                rows.append(
                    {
                        "code": code,
                        "name": values[1],
                        "price": safe_float(values[3]),
                        "last_close": safe_float(values[4]),
                        "open": safe_float(values[5]),
                        "change_amount": safe_float(values[31]),
                        "change_pct": safe_float(values[32]),
                        "high": safe_float(values[33]),
                        "low": safe_float(values[34]),
                        "volume": safe_int(values[36]),
                        "amount": (safe_float(values[37], 0.0) or 0.0) * 10_000,
                        "turnover_pct": safe_float(values[38]),
                        "pe_ttm": safe_float(values[39]),
                        "amplitude_pct": safe_float(values[43]),
                        "market_cap": (safe_float(values[44], 0.0) or 0.0) * 100_000_000,
                        "float_market_cap": (safe_float(values[45], 0.0) or 0.0) * 100_000_000,
                        "pb": safe_float(values[46]),
                        "limit_up": safe_float(values[47]),
                        "limit_down": safe_float(values[48]),
                        "volume_ratio": safe_float(values[49]),
                        "pe_static": safe_float(values[52]),
                        "latest_quote_time": format_tencent_time(values[30]),
                        "fetched_at": fetched_at,
                        "source": self.source,
                        "quality_flags": [],
                    }
                )
        return rows

    def health(self) -> dict[str, Any]:
        return {
            "status": "failed" if self.last_error else "ok",
            "source": self.source,
            "reason": self.last_error,
        }


class MootdxMarketClient:
    source = "a-stock-data/mootdx"

    def __init__(
        self,
        *,
        servers: list[tuple[str, int]] | tuple[tuple[str, int], ...] | None = None,
        timeout: float = 2.0,
        socket_create_connection: Callable[..., Any] | None = None,
        quotes_factory: Callable[..., Any] | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.servers = list(servers or DEFAULT_TDX_SERVERS)
        self.timeout = float(timeout)
        self.socket_create_connection = socket_create_connection or socket.create_connection
        self.quotes_factory = quotes_factory
        self.now_fn = now_fn or datetime.now
        self._connected_client: Any | None = None
        self._connected_server: tuple[str, int] | None = None
        self._dynamic_client_active = False
        self._bars_cache: dict[tuple[str, int], list[dict[str, Any]]] = {}
        self.last_error = ""

    def _factory(self) -> Callable[..., Any]:
        if self.quotes_factory is not None:
            return self.quotes_factory
        from mootdx.quotes import Quotes

        return Quotes.factory

    def _client(self) -> Any:
        if self._connected_client is not None:
            return self._connected_client
        errors: list[str] = []
        for server in self.servers:
            try:
                with self.socket_create_connection(server, timeout=self.timeout):
                    pass
                client = self._factory()(
                    market="std",
                    server=server,
                    timeout=self.timeout,
                    auto_retry=False,
                    raise_exception=True,
                )
                self._connected_client = client
                self._connected_server = server
                self._dynamic_client_active = False
                self.last_error = ""
                return client
            except Exception as exc:  # noqa: BLE001 - fail over to the next TDX server.
                errors.append(f"{server[0]}:{server[1]} {exc}")
        self.last_error = "; ".join(errors) or "mootdx has no configured server"
        raise RuntimeError(self.last_error)

    def _dynamic_client(self, reason: Exception) -> Any:
        """Let mootdx probe a working server after a reachable endpoint rejects data calls."""
        self.last_error = str(reason)
        client = self._factory()(
            market="std",
            timeout=self.timeout,
            auto_retry=True,
            raise_exception=False,
        )
        self._connected_client = client
        self._connected_server = None
        self._dynamic_client_active = True
        return client

    @staticmethod
    def _records(frame: Any) -> list[dict[str, Any]]:
        if frame is None:
            return []
        if hasattr(frame, "to_dict"):
            return list(frame.to_dict(orient="records"))
        return list(frame) if isinstance(frame, list) else []

    def quote(self, codes: list[str]) -> list[dict[str, Any]]:
        normalized = list(dict.fromkeys(code for code in map(normalize_code, codes) if code))
        if not normalized:
            return []
        fetched_at = self.now_fn().strftime("%Y-%m-%d %H:%M:%S")
        frame = self._client().quotes(symbol=normalized)
        rows: list[dict[str, Any]] = []
        for raw in self._records(frame):
            code = normalize_code(raw.get("code") or raw.get("symbol"))
            if not code:
                continue
            rows.append(
                {
                    "code": code,
                    "name": str(raw.get("name") or ""),
                    "price": safe_float(raw.get("price")),
                    "last_close": safe_float(raw.get("last_close")),
                    "open": safe_float(raw.get("open")),
                    "high": safe_float(raw.get("high")),
                    "low": safe_float(raw.get("low")),
                    "volume": safe_int(raw.get("vol") or raw.get("volume")),
                    "amount": safe_float(raw.get("amount")),
                    "latest_quote_time": str(raw.get("servertime") or raw.get("datetime") or ""),
                    "fetched_at": fetched_at,
                    "source": self.source,
                    "quality_flags": [],
                }
            )
        return rows

    def daily_bars(self, codes: list[str], *, offset: int = 10) -> dict[str, list[dict[str, Any]]]:
        result: dict[str, list[dict[str, Any]]] = {}
        fetched_at = self.now_fn().strftime("%Y-%m-%d %H:%M:%S")
        client = self._client()
        for value in codes:
            code = normalize_code(value)
            if not code:
                continue
            requested_offset = max(1, int(offset))
            cache_key = (code, requested_offset)
            if cache_key in self._bars_cache:
                result[code] = [dict(row) for row in self._bars_cache[cache_key]]
                continue
            try:
                frame = client.bars(symbol=code, category=4, offset=requested_offset)
            except Exception as exc:  # noqa: BLE001 - a TCP-open TDX server can still reject data calls.
                if self._dynamic_client_active:
                    raise
                client = self._dynamic_client(exc)
                frame = client.bars(symbol=code, category=4, offset=requested_offset)
            rows: list[dict[str, Any]] = []
            for raw in self._records(frame):
                timestamp = str(raw.get("datetime") or raw.get("date") or "")
                rows.append(
                    {
                        "stock_code": code,
                        "date": timestamp[:10],
                        "open": safe_float(raw.get("open")),
                        "high": safe_float(raw.get("high")),
                        "low": safe_float(raw.get("low")),
                        "close": safe_float(raw.get("close")),
                        "volume": safe_float(raw.get("vol") or raw.get("volume")),
                        "amount": safe_float(raw.get("amount")),
                        "latest_quote_time": timestamp,
                        "fetched_at": fetched_at,
                        "source": self.source,
                    }
                )
            self._bars_cache[cache_key] = [dict(row) for row in rows]
            result[code] = rows
        return result

    def order_book(self, code: str) -> dict[str, Any]:
        normalized = normalize_code(code)
        frame = self._client().quotes(symbol=[normalized])
        records = self._records(frame)
        if not records:
            return {"status": "empty", "code": normalized, "source": self.source, "bid_levels": [], "ask_levels": []}
        raw = records[0]
        bids = [
            {"price": safe_float(raw.get(f"bid{level}")), "volume": safe_int(raw.get(f"bid_vol{level}"))}
            for level in range(1, 6)
            if safe_float(raw.get(f"bid{level}")) is not None
        ]
        asks = [
            {"price": safe_float(raw.get(f"ask{level}")), "volume": safe_int(raw.get(f"ask_vol{level}"))}
            for level in range(1, 6)
            if safe_float(raw.get(f"ask{level}")) is not None
        ]
        return {
            "status": "ok",
            "code": normalized,
            "name": str(raw.get("name") or ""),
            "price": safe_float(raw.get("price")),
            "latest_quote_time": str(raw.get("servertime") or ""),
            "fetched_at": self.now_fn().strftime("%Y-%m-%d %H:%M:%S"),
            "source": self.source,
            "bid_levels": bids,
            "ask_levels": asks,
        }

    def health(self) -> dict[str, Any]:
        try:
            probe = self.daily_bars(["000001"], offset=1)
            if not probe.get("000001"):
                raise RuntimeError("mootdx daily-bar probe returned empty data")
        except Exception as exc:  # noqa: BLE001 - health is a structured boundary.
            return {"status": "failed", "source": self.source, "reason": str(exc), "server": ""}
        server = f"{self._connected_server[0]}:{self._connected_server[1]}" if self._connected_server else ""
        return {
            "status": "ok",
            "source": self.source,
            "reason": "",
            "server": server,
            "connection_mode": "dynamic" if self._dynamic_client_active else "configured",
        }


class BaoStockDailyClient:
    """Narrow historical fallback for rows no longer retained by TDX servers."""

    source = "baostock/query_history_k_data_plus"

    def __init__(self, module: Any | None = None) -> None:
        self.module = module
        self.last_error = ""

    @staticmethod
    def _vendor_code(code: str) -> str:
        if code.startswith(("5", "6", "9")):
            return f"sh.{code}"
        if code.startswith(("4", "8")):
            return f"bj.{code}"
        return f"sz.{code}"

    def daily_bars(self, codes: list[str], target_date: str) -> dict[str, list[dict[str, Any]]]:
        bs = self.module
        if bs is None:
            import baostock as bs  # type: ignore[no-redef]

        login = bs.login()
        if str(getattr(login, "error_code", "1")) != "0":
            self.last_error = str(getattr(login, "error_msg", "login failed"))
            raise RuntimeError(self.last_error)
        result: dict[str, list[dict[str, Any]]] = {}
        try:
            for value in codes:
                code = normalize_code(value)
                if not code:
                    continue
                query = bs.query_history_k_data_plus(
                    self._vendor_code(code),
                    "date,code,open,high,low,close,volume,amount",
                    start_date=target_date,
                    end_date=target_date,
                    frequency="d",
                    adjustflag="3",
                )
                if str(getattr(query, "error_code", "1")) != "0":
                    self.last_error = str(getattr(query, "error_msg", "query failed"))
                    result[code] = []
                    continue
                rows: list[dict[str, Any]] = []
                fields = list(getattr(query, "fields", ()) or ())
                while query.next():
                    raw = dict(zip(fields, query.get_row_data()))
                    if str(raw.get("date") or "")[:10] != target_date:
                        continue
                    rows.append(
                        {
                            "stock_code": code,
                            "date": target_date,
                            "open": safe_float(raw.get("open")),
                            "high": safe_float(raw.get("high")),
                            "low": safe_float(raw.get("low")),
                            "close": safe_float(raw.get("close")),
                            "volume": safe_float(raw.get("volume"), 0.0),
                            "amount": safe_float(raw.get("amount"), 0.0),
                            "source": self.source,
                        }
                    )
                result[code] = rows
            return result
        finally:
            try:
                bs.logout()
            except Exception:
                pass

    def health(self) -> dict[str, Any]:
        return {
            "status": "failed" if self.last_error else "ok",
            "source": self.source,
            "reason": self.last_error,
        }
