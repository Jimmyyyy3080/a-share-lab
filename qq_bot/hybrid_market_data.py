"""Primary/fallback orchestration for realtime and K-line market data."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from qq_bot.market_data_clients import MootdxMarketClient, TencentQuoteClient, normalize_code
from qq_bot.trading_time import is_a_share_trading_time, is_quote_stale


class HybridMarketDataService:
    def __init__(
        self,
        *,
        tencent: Any | None = None,
        mootdx: Any | None = None,
        now_fn: Callable[[], datetime] | None = None,
        stale_seconds: int = 180,
    ) -> None:
        self.tencent = tencent or TencentQuoteClient()
        self.mootdx = mootdx or MootdxMarketClient()
        self.now_fn = now_fn or datetime.now
        self.stale_seconds = max(0, int(stale_seconds))

    def quotes(self, codes: list[str]) -> dict[str, Any]:
        requested = list(dict.fromkeys(code for code in map(normalize_code, codes) if code))
        quotes: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        try:
            primary_rows = self.tencent.quote(requested)
        except Exception as exc:  # noqa: BLE001 - primary source must fail closed.
            primary_rows = []
            errors.append(str(exc))
        for row in primary_rows:
            code = normalize_code(row.get("code"))
            if code:
                quotes[code] = {**row, "fallback_used": False}

        missing = [code for code in requested if code not in quotes]
        if missing:
            try:
                fallback_rows = self.mootdx.quote(missing)
            except Exception as exc:  # noqa: BLE001 - expose source failure as data.
                fallback_rows = []
                errors.append(str(exc))
            for row in fallback_rows:
                code = normalize_code(row.get("code"))
                if code and code not in quotes:
                    quotes[code] = {**row, "fallback_used": True}

        current = self.now_fn()
        market_session = "open" if is_a_share_trading_time(current) else "market_closed"
        for quote in quotes.values():
            quote["stale"] = is_quote_stale(
                quote.get("latest_quote_time"),
                now=current,
                max_delay_seconds=self.stale_seconds,
            )
            quote["market_session"] = market_session

        unresolved = [code for code in requested if code not in quotes]
        if not quotes:
            return {
                "status": "failed" if errors else "empty",
                "quotes": {},
                "source": "a-stock-data/hybrid",
                "reason": "; ".join(dict.fromkeys(errors)) or "实时行情返回为空。",
                "missing_codes": unresolved,
                "market_session": market_session,
            }
        all_stale = all(bool(quote.get("stale")) for quote in quotes.values())
        status = "stale" if market_session == "open" and all_stale else ("degraded" if unresolved else "ok")
        return {
            "status": status,
            "quotes": quotes,
            "source": "a-stock-data/hybrid",
            "reason": "实时行情时间滞后。" if status == "stale" else (f"缺少 {len(unresolved)} 只行情。" if unresolved else ""),
            "missing_codes": unresolved,
            "market_session": market_session,
        }

    def daily_bars(self, codes: list[str], *, offset: int = 10) -> dict[str, list[dict[str, Any]]]:
        return self.mootdx.daily_bars(codes, offset=offset)

    def order_book(self, code: str) -> dict[str, Any]:
        try:
            return self.mootdx.order_book(code)
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "failed",
                "code": normalize_code(code),
                "source": "a-stock-data/mootdx",
                "reason": str(exc),
                "bid_levels": [],
                "ask_levels": [],
            }

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "source": "a-stock-data/hybrid",
            "providers": {
                "tencent": self.tencent.health(),
                "mootdx": self.mootdx.health(),
            },
        }


def create_hybrid_market_data_service() -> HybridMarketDataService:
    from qq_bot.config import (
        A_STOCK_DATA_RETRY_ATTEMPTS,
        A_STOCK_DATA_STALE_SECONDS,
        A_STOCK_DATA_TIMEOUT_SECONDS,
        MOOTDX_SERVERS,
        MOOTDX_TIMEOUT_SECONDS,
        QQ_BOT_REALTIME_BATCH_SIZE,
    )

    servers: list[tuple[str, int]] = []
    for item in MOOTDX_SERVERS:
        host, separator, raw_port = item.rpartition(":")
        if separator and raw_port.isdigit():
            servers.append((host, int(raw_port)))
    return HybridMarketDataService(
        tencent=TencentQuoteClient(
            timeout=A_STOCK_DATA_TIMEOUT_SECONDS,
            retries=A_STOCK_DATA_RETRY_ATTEMPTS,
            batch_size=QQ_BOT_REALTIME_BATCH_SIZE,
        ),
        mootdx=MootdxMarketClient(
            servers=servers or None,
            timeout=MOOTDX_TIMEOUT_SECONDS,
        ),
        stale_seconds=A_STOCK_DATA_STALE_SECONDS,
    )
