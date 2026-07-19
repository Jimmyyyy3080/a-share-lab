"""Market polling engine for the Phase 1 QQ bot."""

from __future__ import annotations

from datetime import datetime, time, timedelta
import threading
import time as time_module
from typing import Any, Callable, Iterable

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.interval import IntervalTrigger
except ModuleNotFoundError:  # pragma: no cover - depends on optional runtime package
    class _FallbackInterval:
        def __init__(self, seconds: int):
            self._seconds = int(seconds)

        def total_seconds(self) -> int:
            return self._seconds


    class IntervalTrigger:  # type: ignore[no-redef]
        def __init__(self, *, seconds: int):
            self.seconds = seconds
            self.interval = _FallbackInterval(seconds)


    class _FallbackJob:
        def __init__(self, job_id: str, trigger: IntervalTrigger):
            self.id = job_id
            self.trigger = trigger

    class BackgroundScheduler:  # type: ignore[no-redef]
        running = False

        def __init__(self):
            self._jobs: dict[str, _FallbackJob] = {}

        def get_job(self, job_id: str) -> object | None:
            return self._jobs.get(job_id)

        def get_jobs(self) -> list[object]:
            return list(self._jobs.values())

        def add_job(self, func: Callable, trigger: IntervalTrigger, *, id: str, kwargs: dict, replace_existing: bool) -> None:
            if replace_existing or id not in self._jobs:
                self._jobs[id] = _FallbackJob(id, trigger)

        def start(self) -> None:
            self.running = True

        def shutdown(self, wait: bool = False) -> None:
            self.running = False

from qq_bot.alert_aggregator import AlertAggregator
from qq_bot.alert_detectors import detect_sector_lifts, detect_stock_movements
import qq_bot.config as bot_config
from qq_bot.config import WATCH_INTERVAL_SECONDS
from qq_bot.data_service import query_data_trust_status, query_rocket_candidates
from qq_bot.entitlements import EntitlementStore, load_entitlement_store, record_audit
from qq_bot.message_handler import send_message
from qq_bot.realtime_adapters import RealtimeAdapter, create_realtime_adapter
from qq_bot.rocket_scanner import TwoLayerRocketScanner
from qq_bot.security_master import SecurityMaster
from qq_bot.response_templates import format_intraday_alert
from qq_bot.runtime_state import append_alert_event
from qq_bot.source_health import SourceHealthMonitor
from qq_bot.watch_pool_snapshot import load_watch_pool_snapshot
from qq_bot.trading_calendar import TradingCalendarService, get_trading_calendar
from qq_bot.alert_evaluation import AlertEvaluationStore, ThresholdManager, ensure_event_id
from qq_bot.config import ALERT_EVALUATION_DIR, ALERT_THRESHOLD_STATE_PATH
from qq_bot.trading_time import parse_quote_time


AlertEvent = dict[str, object]
CandidateProvider = Callable[[], Iterable[dict[str, object]]]


class DebounceCache:
    """Prevent repeated pushes for the same event during a cooldown window."""

    def __init__(self, cooldown_seconds: int = 1800):
        self._cache: dict[str, datetime] = {}
        self.cooldown = timedelta(seconds=cooldown_seconds)

    def should_push(self, key: str, *, now: datetime | None = None) -> bool:
        current = now or datetime.now()
        last_push = self._cache.get(key)
        if last_push and current - last_push < self.cooldown:
            return False
        self._cache[key] = current
        return True


def is_trading_time(
    now: datetime | None = None,
    *,
    calendar_service: TradingCalendarService | object | None = None,
) -> bool:
    """Return whether the local time is within the Phase 1 trading window."""
    current = now or datetime.now()
    calendar = calendar_service or get_trading_calendar()
    return calendar.session_state(current) == "open"


def _format_event_time(value: datetime | str | None) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value or "")


def build_intraday_alert_event(
    *,
    event_type: str,
    target: str,
    severity: str,
    reason: str,
    source: str,
    cooldown_key: str,
    latest_trade_time: datetime | str | None = None,
    now: datetime | None = None,
) -> AlertEvent:
    """Build the stable Phase 04 intraday alert contract."""
    current = now or datetime.now()
    return {
        "event_type": str(event_type or "intraday"),
        "target": str(target or "盘中事件"),
        "severity": str(severity or "info"),
        "event_time": _format_event_time(current),
        "latest_trade_time": _format_event_time(latest_trade_time),
        "reason": str(reason or "触发本地观察条件"),
        "source": str(source or "local_cache"),
        "cooldown_key": str(cooldown_key or f"intraday:{target}"),
    }


def _severity_from_candidate(item: dict[str, object]) -> str:
    explicit = str(item.get("severity") or "").strip()
    if explicit:
        return explicit
    for key in ("pct_20d", "change_pct", "pct"):
        try:
            value = float(item.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value >= 8:
            return "high"
        if value >= 3:
            return "medium"
    try:
        score = float(item.get("score") or item.get("final_score") or 0)
    except (TypeError, ValueError):
        score = 0
    if score >= 85:
        return "high"
    if score >= 70:
        return "medium"
    return "info"


def _candidate_reason(item: dict[str, object], event_type: str) -> str:
    explicit = str(item.get("reason") or item.get("entry_reason") or "").strip()
    if explicit:
        return explicit[:160]
    pct = item.get("pct_20d", item.get("change_pct", item.get("pct")))
    if pct is not None:
        try:
            pct_text = f"{float(pct):+.2f}%"
        except (TypeError, ValueError):
            pct_text = str(pct)
        if event_type in {"sector_lift", "concept_lift"}:
            return f"板块/概念本地摘要涨幅达到 {pct_text}"
        return f"观察池个股近20日涨幅达到 {pct_text}"
    return "触发本地观察条件"


def _event_from_candidate(item: dict[str, object], *, now: datetime | None = None) -> AlertEvent:
    raw_type = str(item.get("event_type") or "").strip()
    event_type = raw_type or ("sector_lift" if item.get("board") or item.get("concept") else "watch_pool_stock")
    code = str(item.get("code") or item.get("stock_code") or "").strip()
    name = str(item.get("name") or item.get("stock_name") or item.get("target") or "").strip()
    target = str(item.get("target") or "").strip()
    if not target:
        target = f"{name}({code})" if code else name
    if not target:
        target = "盘中事件"
    cooldown_key = str(item.get("cooldown_key") or "").strip()
    if not cooldown_key:
        cooldown_key = f"{event_type}:{code or target}"
    event = build_intraday_alert_event(
        event_type=event_type,
        target=target,
        severity=_severity_from_candidate(item),
        reason=_candidate_reason(item, event_type),
        source=str(item.get("source") or "professional_signals"),
        cooldown_key=cooldown_key,
        latest_trade_time=item.get("latest_trade_time") or item.get("trade_time") or item.get("date"),
        now=now,
    )
    if code:
        event["code"] = code
    if name:
        event["name"] = name
    return event


class MarketWatcher:
    """APScheduler-backed market watcher."""

    def __init__(
        self,
        *,
        debug: bool = True,
        cooldown_seconds: int = 1800,
        max_alerts_per_check: int = 5,
        evaluation_store: AlertEvaluationStore | None = None,
        threshold_manager: ThresholdManager | None = None,
        message_sender: Callable[..., bool] | None = None,
        entitlement_store: EntitlementStore | None = None,
        rocket_scanner: TwoLayerRocketScanner | None = None,
        realtime_adapter: RealtimeAdapter | None = None,
        research_registry: Any | None = None,
    ):
        self.debug = debug
        self.scheduler = BackgroundScheduler()
        self.debounce = DebounceCache(cooldown_seconds=cooldown_seconds)
        self.max_alerts_per_check = max(1, int(max_alerts_per_check))
        self.groups: list[int] = []
        self.v2_aggregator = AlertAggregator(cooldown_seconds=cooldown_seconds, max_events=self.max_alerts_per_check)
        self.source_health = SourceHealthMonitor(failure_threshold=3, empty_threshold=3, stale_threshold=3)
        self.evaluation_store = evaluation_store or AlertEvaluationStore(ALERT_EVALUATION_DIR)
        self.threshold_manager = threshold_manager or ThresholdManager(
            ALERT_THRESHOLD_STATE_PATH,
            evaluation_store=self.evaluation_store,
        )
        self.message_sender = message_sender
        self.entitlement_store = entitlement_store
        self.rocket_scanner = rocket_scanner
        self.realtime_adapter = realtime_adapter
        self.research_registry = research_registry
        self.rocket_aggregator = AlertAggregator(
            cooldown_seconds=bot_config.ROCKET_COOLDOWN_SECONDS,
            max_events=self.max_alerts_per_check,
        )
        self._rocket_full_lock = threading.Lock()
        self._rocket_priority_lock = threading.Lock()
        self._sector_v2_lock = threading.Lock()

    def _load_snapshot(self):
        return load_watch_pool_snapshot()

    def _trust_status(self) -> dict:
        return query_data_trust_status()

    def _rocket_scanner(self) -> TwoLayerRocketScanner:
        if self.rocket_scanner is None:
            master = SecurityMaster.load(bot_config.SECURITY_MASTER_PATH)
            universe = [
                item.code
                for item in master.records
                if item.listing_status == "listed" and item.trading_status == "active"
            ]
            self.rocket_scanner = TwoLayerRocketScanner(
                universe=universe,
                active_ttl_seconds=bot_config.ROCKET_ACTIVE_TTL_SECONDS,
                cooldown_seconds=bot_config.ROCKET_COOLDOWN_SECONDS,
                batch_size=bot_config.ROCKET_FULL_MARKET_BATCH_SIZE,
            )
        return self.rocket_scanner

    def _realtime_adapter(self) -> RealtimeAdapter:
        if self.realtime_adapter is None:
            self.realtime_adapter = create_realtime_adapter()
        return self.realtime_adapter

    @staticmethod
    def _watch_codes(snapshot: object) -> list[str]:
        items = getattr(snapshot, "items", {}) or {}
        if isinstance(items, dict):
            return sorted(str(code) for code in items)
        return sorted(
            str(getattr(item, "code", ""))
            for item in items
            if str(getattr(item, "code", ""))
        )

    def _push_health_events(self, groups: list[int], events: list[AlertEvent], trust: dict) -> None:
        for event in events:
            self._push_alert_event(groups, ensure_event_id(event), trust)

    def _scan_allowed(
        self,
        groups: list[int],
        *,
        current: datetime,
        require_trading_time: bool,
    ) -> tuple[bool, dict]:
        if not groups or (require_trading_time and not is_trading_time(current)):
            return False, {}
        trust = self._trust_status()
        if trust.get("status") in {"failed", "stale"} or not trust.get("official_push_allowed", False):
            event = self._blocked_data_event(trust, now=current)
            if self.debounce.should_push(str(event["cooldown_key"]), now=current):
                self._push_alert_event(groups, event, trust)
            return False, trust
        return True, trust

    def _run_rocket_full_market(
        self,
        target_groups: list[int] | None = None,
        *,
        require_trading_time: bool = True,
        now: datetime | None = None,
    ) -> list[dict]:
        if not self._rocket_full_lock.acquire(blocking=False):
            return []
        try:
            groups = target_groups if target_groups is not None else self.groups
            current = now or datetime.now()
            allowed, trust = self._scan_allowed(
                groups, current=current, require_trading_time=require_trading_time
            )
            if not allowed:
                return []
            scanner = self._rocket_scanner()
            health_events: list[AlertEvent] = []
            tracked = _HealthTrackingAdapter(
                self._realtime_adapter(), self.source_health, health_events, current
            )
            quotes: dict[str, dict] = {}
            failed = False
            for batch in scanner.full_market_batches():
                payload = tracked.quote(batch)
                failed = failed or str(payload.get("status") or "") in {
                    "failed",
                    "disabled",
                    "empty",
                    "stale",
                }
                rows = payload.get("quotes") or {}
                if isinstance(rows, dict):
                    quotes.update(rows)
            self._push_health_events(groups, health_events, trust)
            if not quotes and failed and bot_config.QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED:
                return self.check_intraday_alerts(
                    groups,
                    require_trading_time=False,
                    now=current,
                    emit_data_status_on_block=False,
                )
            return [
                {"code": code, "event_type": "rocket_candidate"}
                for code in scanner.record_full_market(quotes, now=current)
            ]
        finally:
            self._rocket_full_lock.release()

    def _run_rocket_priority(
        self,
        target_groups: list[int] | None = None,
        *,
        require_trading_time: bool = True,
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        if not self._rocket_priority_lock.acquire(blocking=False):
            return []
        try:
            groups = target_groups if target_groups is not None else self.groups
            current = now or datetime.now()
            allowed, trust = self._scan_allowed(
                groups, current=current, require_trading_time=require_trading_time
            )
            if not allowed:
                return []
            scanner = self._rocket_scanner()
            watch_codes = self._watch_codes(self._load_snapshot())
            codes = scanner.priority_codes(watch_codes, now=current)
            if not codes:
                return []
            health_events: list[AlertEvent] = []
            tracked = _HealthTrackingAdapter(
                self._realtime_adapter(), self.source_health, health_events, current
            )
            payload = tracked.quote(codes)
            self._push_health_events(groups, health_events, trust)
            if str(payload.get("status") or "") in {"failed", "disabled", "empty", "stale"}:
                if bot_config.QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED:
                    return self.check_intraday_alerts(
                        groups,
                        require_trading_time=False,
                        now=current,
                        emit_data_status_on_block=False,
                    )
                return []
            quotes = payload.get("quotes") or {}
            raw_events = scanner.evaluate_priority(
                quotes if isinstance(quotes, dict) else {}, set(watch_codes), now=current
            )
            events = [
                ensure_event_id(event)
                for event in self.rocket_aggregator.filter(raw_events, now=current)
            ]
            for event in events:
                self._push_alert_event(groups, event, trust)
            return events
        finally:
            self._rocket_priority_lock.release()

    def _run_intraday_sector(
        self,
        target_groups: list[int] | None = None,
        *,
        require_trading_time: bool = True,
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        if not self._sector_v2_lock.acquire(blocking=False):
            return []
        try:
            groups = target_groups if target_groups is not None else self.groups
            current = now or datetime.now()
            allowed, trust = self._scan_allowed(
                groups, current=current, require_trading_time=require_trading_time
            )
            if not allowed:
                return []
            health_events: list[AlertEvent] = []
            tracked = _HealthTrackingAdapter(
                self._realtime_adapter(), self.source_health, health_events, current
            )
            thresholds = self.threshold_manager.active()
            try:
                raw_events = detect_sector_lifts(
                    tracked,
                    now=current,
                    change_threshold_pct=float(thresholds["sector_change_pct"]),
                    breadth_threshold=int(thresholds["sector_breadth"]),
                )
            except Exception as exc:  # noqa: BLE001
                raw_events = [self._source_fault_event("realtime_sector", exc, now=current)]
            raw_events.extend(health_events)
            events = [
                ensure_event_id(event)
                for event in self.v2_aggregator.filter(raw_events, now=current)
            ]
            for event in events:
                self._push_alert_event(groups, event, trust)
            return events
        finally:
            self._sector_v2_lock.release()

    def _push_alert_event(self, groups: list[int], event: AlertEvent, trust: dict) -> None:
        target_date = str(event.get("event_time") or "")[:10] or str(trust.get("latest_trade_date") or "")
        self._attach_sentiment(event, target_date)
        ensure_event_id(event)
        self.evaluation_store.record_alert(event)
        append_alert_event(event, trust)
        self.push_to_groups(groups, format_intraday_alert(event, trust))

    def _attach_sentiment(self, event: AlertEvent, target_date: str) -> None:
        if str(event.get("event_type") or "") not in {"alert_digest", "sector_lift", "concept_lift"}:
            return
        if self.research_registry is None:
            try:
                from qq_bot.tools import create_default_registry

                self.research_registry = create_default_registry()
            except Exception:
                return
        try:
            result = self.research_registry.run("limit_up_sentiment", target_date)
        except Exception:
            return
        if str(getattr(result, "status", "")) not in {"ok", "degraded"}:
            return
        data = getattr(result, "data", {})
        if isinstance(data, dict) and data:
            event["sentiment"] = dict(data)

    def _blocked_data_event(self, trust: dict, *, now: datetime | None = None) -> AlertEvent:
        status = str(trust.get("status") or "unknown")
        latest = str(trust.get("latest_trade_date") or "")
        reason = str(trust.get("reason") or "数据未达到正式盘中预警标准")
        severity = "critical" if status == "failed" else "warning"
        return build_intraday_alert_event(
            event_type="data_status",
            target="数据可信系统",
            severity=severity,
            reason=f"数据状态为 {status}，暂停盘中预警：{reason}",
            source="data_trust_status",
            cooldown_key=f"data_status:{status}:{latest}",
            latest_trade_time=latest,
            now=now,
        )

    def _source_fault_event(self, source_name: str, error: Exception, *, now: datetime | None = None) -> AlertEvent:
        return build_intraday_alert_event(
            event_type="source_fault",
            target="盘中预警数据源",
            severity="warning",
            reason=f"数据源异常：{error}",
            source=source_name,
            cooldown_key=f"source_fault:{source_name}:{type(error).__name__}",
            now=now,
        )

    def check_intraday_alerts(
        self,
        target_groups: list[int] | None = None,
        *,
        require_trading_time: bool = True,
        now: datetime | None = None,
        candidate_provider: CandidateProvider | None = None,
        source_name: str = "professional_signals",
        emit_data_status_on_block: bool = True,
    ) -> list[AlertEvent]:
        """Check controlled intraday alerts with trust gate and cooldown."""
        groups = target_groups if target_groups is not None else self.groups
        if not groups:
            return []
        current = now or datetime.now()
        if require_trading_time and not is_trading_time(current):
            return []

        trust = self._trust_status()
        if trust.get("status") in {"failed", "stale"} or not trust.get("official_push_allowed", False):
            if not emit_data_status_on_block:
                return []
            event = self._blocked_data_event(trust, now=current)
            if self.debounce.should_push(str(event["cooldown_key"]), now=current):
                self._push_alert_event(groups, event, trust)
                return [event]
            return []

        provider = candidate_provider or query_rocket_candidates
        try:
            candidates = list(provider() or [])
        except Exception as exc:
            event = self._source_fault_event(source_name, exc, now=current)
            if self.debounce.should_push(str(event["cooldown_key"]), now=current):
                self._push_alert_event(groups, event, trust)
                return [event]
            return []

        pushed: list[AlertEvent] = []
        for item in candidates:
            if len(pushed) >= self.max_alerts_per_check:
                break
            event = _event_from_candidate(dict(item), now=current)
            if not self.debounce.should_push(str(event["cooldown_key"]), now=current):
                continue
            self._push_alert_event(groups, event, trust)
            pushed.append(event)
        return pushed

    def check_rockets(self, target_groups: list[int] | None = None, *, require_trading_time: bool = True) -> list[dict]:
        """Compatibility wrapper for the previous Phase 1 rocket watcher."""
        return self.check_intraday_alerts(
            target_groups,
            require_trading_time=require_trading_time,
            emit_data_status_on_block=False,
        )

    def check_intraday_alerts_v2(
        self,
        target_groups: list[int] | None = None,
        *,
        require_trading_time: bool = True,
        now: datetime | None = None,
        adapter: RealtimeAdapter | None = None,
    ) -> list[AlertEvent]:
        """Run V2 realtime detectors through trust gate, aggregation, and formatting."""
        groups = target_groups if target_groups is not None else self.groups
        if not groups:
            return []
        current = now or datetime.now()
        if require_trading_time and not is_trading_time(current):
            return []

        trust = self._trust_status()
        if trust.get("status") in {"failed", "stale"} or not trust.get("official_push_allowed", False):
            event = self._blocked_data_event(trust, now=current)
            if self.debounce.should_push(str(event["cooldown_key"]), now=current):
                self._push_alert_event(groups, event, trust)
                return [event]
            return []

        started = time_module.monotonic()
        realtime = adapter or create_realtime_adapter()
        health_events: list[AlertEvent] = []
        realtime = _HealthTrackingAdapter(realtime, self.source_health, health_events, current)
        snapshot = self._load_snapshot()
        thresholds = self.threshold_manager.active()
        raw_events: list[AlertEvent] = []
        try:
            raw_events.extend(
                detect_stock_movements(
                    snapshot,
                    realtime,
                    now=current,
                    change_threshold_pct=float(thresholds["stock_change_pct"]),
                    amount_ratio_threshold=float(thresholds["stock_amount_ratio"]),
                )
            )
        except Exception as exc:  # noqa: BLE001
            raw_events.append(self._source_fault_event("realtime_stock", exc, now=current))
        try:
            raw_events.extend(
                detect_sector_lifts(
                    realtime,
                    now=current,
                    change_threshold_pct=float(thresholds["sector_change_pct"]),
                    breadth_threshold=int(thresholds["sector_breadth"]),
                )
            )
        except Exception as exc:  # noqa: BLE001
            raw_events.append(self._source_fault_event("realtime_sector", exc, now=current))
        raw_events.extend(health_events)
        stock_status = str(realtime.last_quote_payload.get("status") or "failed")
        if bot_config.QQ_BOT_INTRADAY_V2_FALLBACK_ENABLED and stock_status in {"failed", "disabled", "empty", "stale"}:
            raw_events.extend(
                self.check_intraday_alerts(
                    groups,
                    require_trading_time=False,
                    now=current,
                    emit_data_status_on_block=False,
                )
            )
        raw_events = [ensure_event_id(event) for event in raw_events]
        events = [ensure_event_id(event) for event in self.v2_aggregator.filter(raw_events, now=current)]
        for event in events:
            self._push_alert_event(groups, event, trust)
        quote_payload = realtime.last_quote_payload
        sector_payload = realtime.last_sector_payload
        quotes = quote_payload.get("quotes") or {}
        first_quote = next(iter(quotes.values()), {}) if isinstance(quotes, dict) else {}
        quote_time = parse_quote_time(first_quote.get("latest_quote_time") or first_quote.get("latest_trade_time"))
        quote_age = max(0.0, (current - quote_time).total_seconds()) if quote_time else 0.0
        try:
            self.evaluation_store.record_poll(
                {
                    "stock_source": quote_payload.get("source") or first_quote.get("source"),
                    "sector_source": sector_payload.get("source"),
                    "watched_count": len(snapshot.items),
                    "emitted_count": len(events),
                    "suppressed_count": max(0, len(raw_events) - len(events)),
                    "fallback_count": sum(1 for event in events if event.get("fallback_used")),
                    "source_failure_count": sum(
                        1 for event in raw_events if event.get("event_type") in {"source_fault", "source_health_fault", "source_stale"}
                    ),
                    "processing_latency_ms": (time_module.monotonic() - started) * 1000,
                    "quote_age_seconds": quote_age,
                },
                now=current,
            )
        except Exception:
            pass
        return events

    def push_to_groups(self, groups: list[int], message: str) -> None:
        """Push a message to every configured group."""
        store = self.entitlement_store or load_entitlement_store()
        for group_id in groups:
            tier = store.tier_for("group", group_id)
            if not store.is_allowed("group", group_id, "intraday_alert"):
                record_audit(
                    target_type="group",
                    target_id=int(group_id),
                    feature_name="intraday_alert",
                    tier=tier,
                    data_status="fresh",
                    send_result=False,
                )
                continue
            sender = self.message_sender or send_message
            sender(
                "group",
                int(group_id),
                message,
                debug=self.debug,
                feature_name="intraday_alert",
                tier=tier,
                data_status="fresh",
            )

    def start(self, groups: list[int]) -> None:
        """Start the interval watcher."""
        self.groups = [int(group_id) for group_id in groups]
        if bot_config.QQ_BOT_INTRADAY_V2_ENABLED:
            jobs = (
                (
                    "rocket_full_market_discovery",
                    self._run_rocket_full_market,
                    bot_config.ROCKET_FULL_MARKET_INTERVAL_SECONDS,
                ),
                (
                    "rocket_priority_confirmation",
                    self._run_rocket_priority,
                    bot_config.ROCKET_PRIORITY_INTERVAL_SECONDS,
                ),
                ("intraday_v2_sector_watch", self._run_intraday_sector, WATCH_INTERVAL_SECONDS),
            )
        else:
            jobs = (("rocket_watch", self.check_intraday_alerts, WATCH_INTERVAL_SECONDS),)
        for job_id, job_func, interval_seconds in jobs:
            if not self.scheduler.get_job(job_id):
                self.scheduler.add_job(
                    job_func,
                    IntervalTrigger(seconds=interval_seconds),
                    id=job_id,
                    kwargs={"target_groups": self.groups},
                    replace_existing=True,
                )
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the watcher if running."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)


class _HealthTrackingAdapter:
    def __init__(
        self,
        adapter: RealtimeAdapter,
        monitor: SourceHealthMonitor,
        health_events: list[AlertEvent],
        now: datetime,
    ):
        self.adapter = adapter
        self.monitor = monitor
        self.health_events = health_events
        self.now = now
        self.last_quote_payload: dict = {}
        self.last_sector_payload: dict = {}

    def quote(self, codes: list[str]) -> dict:
        payload = self.adapter.quote(codes)
        self.last_quote_payload = payload if isinstance(payload, dict) else {}
        observed = dict(self.last_quote_payload)
        observed["source"] = f"stock:{observed.get('source') or 'unknown'}"
        event = self.monitor.observe(observed, now=self.now)
        if event:
            self.health_events.append(event)
        return payload

    def sectors(self) -> dict:
        payload = self.adapter.sectors()
        self.last_sector_payload = payload if isinstance(payload, dict) else {}
        observed = dict(self.last_sector_payload)
        observed["source"] = f"sector:{observed.get('source') or 'unknown'}"
        event = self.monitor.observe(observed, now=self.now)
        if event:
            self.health_events.append(event)
        return payload
