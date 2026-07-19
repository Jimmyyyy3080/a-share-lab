"""Bounded rolling quote state for deterministic intraday acceleration metrics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import math
from statistics import median


@dataclass(frozen=True)
class QuoteSample:
    code: str
    quote_time: datetime
    price: float
    amount_yuan: float | None
    source: str
    stale: bool = False


@dataclass(frozen=True)
class RocketMetrics:
    return_1m_pct: float | None
    return_3m_pct: float | None
    return_5m_pct: float | None
    amount_delta_1m_yuan: float | None
    amount_burst_ratio: float | None
    breakout_5m: bool
    amount_valid: bool
    sample_count: int


EMPTY_METRICS = RocketMetrics(None, None, None, None, None, False, False, 0)


class RollingQuoteWindow:
    def __init__(self, *, max_age_seconds: int = 600, max_samples: int = 60):
        self.max_age_seconds = max(60, int(max_age_seconds))
        self.max_samples = max(3, int(max_samples))
        self.samples: list[QuoteSample] = []
        self.amount_reset_at: datetime | None = None

    @property
    def latest_time(self) -> datetime | None:
        return self.samples[-1].quote_time if self.samples else None

    def add(self, sample: QuoteSample) -> None:
        if sample.stale or sample.price <= 0 or not math.isfinite(sample.price):
            return
        if self.samples and sample.quote_time <= self.samples[-1].quote_time:
            return
        previous_amount = self.samples[-1].amount_yuan if self.samples else None
        if previous_amount is not None and sample.amount_yuan is not None and sample.amount_yuan < previous_amount:
            self.amount_reset_at = sample.quote_time
        self.samples.append(sample)
        cutoff = sample.quote_time - timedelta(seconds=self.max_age_seconds)
        self.samples = [item for item in self.samples if item.quote_time >= cutoff][-self.max_samples :]

    def _at_or_before(self, boundary: datetime) -> QuoteSample | None:
        candidates = [item for item in self.samples if item.quote_time <= boundary]
        return candidates[-1] if candidates else None

    @staticmethod
    def _return_pct(current: QuoteSample, previous: QuoteSample | None) -> float | None:
        if previous is None or previous.price <= 0:
            return None
        return (current.price / previous.price - 1) * 100

    def _amount_delta(self, newer: QuoteSample | None, older: QuoteSample | None) -> float | None:
        if newer is None or older is None or newer.amount_yuan is None or older.amount_yuan is None:
            return None
        if self.amount_reset_at and self.amount_reset_at > older.quote_time:
            return None
        value = newer.amount_yuan - older.amount_yuan
        return value if value >= 0 else None

    def metrics(self, now: datetime) -> RocketMetrics:
        current = self._at_or_before(now)
        if current is None:
            return EMPTY_METRICS
        one = self._at_or_before(now - timedelta(minutes=1))
        three = self._at_or_before(now - timedelta(minutes=3))
        five = self._at_or_before(now - timedelta(minutes=5))
        current_delta = self._amount_delta(current, one)
        prior_deltas: list[float] = []
        for older_minutes in (5, 4, 3, 2):
            older = self._at_or_before(now - timedelta(minutes=older_minutes))
            newer = self._at_or_before(now - timedelta(minutes=older_minutes - 1))
            value = self._amount_delta(newer, older)
            if value is not None and value > 0:
                prior_deltas.append(value)
        baseline = median(prior_deltas) if prior_deltas else None
        burst = current_delta / baseline if current_delta is not None and baseline else None
        prior_prices = [
            item.price
            for item in self.samples
            if now - timedelta(minutes=5) <= item.quote_time < current.quote_time
        ]
        return RocketMetrics(
            self._return_pct(current, one),
            self._return_pct(current, three),
            self._return_pct(current, five),
            current_delta,
            burst,
            bool(prior_prices and current.price > max(prior_prices)),
            current_delta is not None and len(self.samples) >= 3,
            len(self.samples),
        )


class RollingQuoteStore:
    def __init__(self, *, max_age_seconds: int = 600, max_samples: int = 60):
        self.max_age_seconds = max_age_seconds
        self.max_samples = max_samples
        self.windows: dict[str, RollingQuoteWindow] = {}

    def add_quotes(self, quotes: dict[str, dict], *, fetched_at: datetime) -> None:
        for code, row in quotes.items():
            try:
                quote_time = datetime.fromisoformat(str(row.get("latest_quote_time") or ""))
                price = float(row.get("price"))
            except (TypeError, ValueError):
                continue
            amount = row.get("amount_yuan")
            amount_yuan = float(amount) if amount is not None else None
            window = self.windows.setdefault(
                str(code),
                RollingQuoteWindow(max_age_seconds=self.max_age_seconds, max_samples=self.max_samples),
            )
            window.add(
                QuoteSample(
                    str(code),
                    quote_time,
                    price,
                    amount_yuan,
                    str(row.get("source") or "unknown"),
                    bool(row.get("stale")),
                )
            )
        self.prune(now=fetched_at)

    def metrics(self, code: str, *, now: datetime) -> RocketMetrics:
        window = self.windows.get(str(code))
        return window.metrics(now) if window else EMPTY_METRICS

    def prune(self, *, now: datetime) -> None:
        cutoff = now - timedelta(seconds=self.max_age_seconds)
        self.windows = {
            code: window
            for code, window in self.windows.items()
            if window.latest_time is not None and window.latest_time >= cutoff
        }
