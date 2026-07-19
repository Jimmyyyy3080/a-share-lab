"""Two-layer full-market discovery and priority rocket confirmation."""

from __future__ import annotations

from datetime import datetime, timedelta

from qq_bot.alert_detectors import classify_rocket
from qq_bot.rocket_state import RollingQuoteStore


class TwoLayerRocketScanner:
    def __init__(
        self,
        *,
        universe: list[str],
        active_ttl_seconds: int,
        cooldown_seconds: int = 600,
        batch_size: int = 150,
        state: RollingQuoteStore | None = None,
    ) -> None:
        self.universe = sorted(set(str(code) for code in universe if str(code)))
        self.active_ttl_seconds = max(60, int(active_ttl_seconds))
        self.cooldown_seconds = max(60, int(cooldown_seconds))
        self.batch_size = min(200, max(100, int(batch_size)))
        self.state = state or RollingQuoteStore()
        self.active_until: dict[str, datetime] = {}
        self.last_emitted: dict[str, tuple[datetime, float]] = {}
        self.last_full_coverage = 0.0

    def full_market_batches(self) -> list[list[str]]:
        return [
            self.universe[index : index + self.batch_size]
            for index in range(0, len(self.universe), self.batch_size)
        ]

    def promote(self, code: str, *, now: datetime) -> None:
        self.active_until[str(code)] = now + timedelta(seconds=self.active_ttl_seconds)

    def record_full_market(self, quotes: dict[str, dict], *, now: datetime) -> list[str]:
        self.state.add_quotes(quotes, fetched_at=now)
        self.last_full_coverage = len(quotes) / len(self.universe) if self.universe else 0.0
        promoted: list[str] = []
        for code in sorted(quotes):
            metrics = self.state.metrics(code, now=now)
            discovery_move = (metrics.return_1m_pct or 0) >= 0.6 or (metrics.return_3m_pct or 0) >= 1.0
            if metrics.sample_count >= 3 and discovery_move:
                self.promote(code, now=now)
                promoted.append(code)
        return promoted

    def priority_codes(self, watch_codes: list[str], *, now: datetime) -> list[str]:
        self.active_until = {
            code: expires for code, expires in self.active_until.items() if expires >= now
        }
        return sorted(set(str(code) for code in watch_codes if str(code)) | set(self.active_until))

    def repeat_allowed(self, code: str, *, price: float, now: datetime) -> bool:
        previous = self.last_emitted.get(str(code))
        if previous is None:
            return True
        emitted_at, emitted_price = previous
        return (
            now >= emitted_at + timedelta(seconds=self.cooldown_seconds)
            and price >= emitted_price * 1.008
        )

    def evaluate_priority(
        self,
        quotes: dict[str, dict],
        watch_codes: set[str],
        *,
        now: datetime,
    ) -> list[dict]:
        self.state.add_quotes(quotes, fetched_at=now)
        events: list[dict] = []
        for code, quote in quotes.items():
            tier = "watch_pool" if code in watch_codes else "full_market"
            decision = classify_rocket(self.state.metrics(code, now=now), tier=tier)
            if decision is None:
                continue
            try:
                price = float(quote.get("price") or 0)
            except (TypeError, ValueError):
                price = 0.0
            if price <= 0 or not self.repeat_allowed(code, price=price, now=now):
                continue
            self.last_emitted[code] = (now, price)
            name = str(quote.get("name") or code)
            events.append(
                {
                    "event_type": "rocket_launch",
                    "target": f"{name}({code})",
                    "event_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "latest_trade_time": str(quote.get("latest_quote_time") or ""),
                    "source": str(quote.get("source") or "unknown"),
                    "severity": "high",
                    "reason": (
                        f"{decision.window} 价格加速 {decision.price_move_pct:+.2f}%，"
                        f"1分钟新增成交额 {decision.amount_delta_yuan / 100_000_000:.2f} 亿元"
                    ),
                    "cooldown_key": f"rocket_launch:{code}",
                    "evidence": {
                        "code": code,
                        "window": decision.window,
                        "price_move_pct": decision.price_move_pct,
                        "amount_delta_yuan": decision.amount_delta_yuan,
                        "amount_burst_ratio": decision.burst_ratio,
                        "breakout_5m": decision.breakout_5m,
                        "price": quote.get("price"),
                        "daily_change_pct": quote.get("change_pct"),
                        "stale": bool(quote.get("stale")),
                        "scan_tier": tier,
                    },
                }
            )
        return events
