"""Daily push scheduler for the Phase 1 QQ bot."""

from __future__ import annotations

from datetime import date
import json
import logging
from pathlib import Path
from typing import Any, Callable

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
except ModuleNotFoundError:  # pragma: no cover - depends on optional runtime package
    class CronTrigger:  # type: ignore[no-redef]
        def __init__(self, *, hour: int, minute: int):
            self.hour = int(hour)
            self.minute = int(minute)

    class IntervalTrigger:  # type: ignore[no-redef]
        def __init__(self, *, seconds: int):
            self.seconds = int(seconds)

    class _FallbackJob:
        def __init__(self, job_id: str, trigger: CronTrigger):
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

        def add_job(self, func: Callable, trigger: CronTrigger, *, id: str, replace_existing: bool) -> None:
            if replace_existing or id not in self._jobs:
                self._jobs[id] = _FallbackJob(id, trigger)

        def start(self) -> None:
            self.running = True

        def shutdown(self, wait: bool = False) -> None:
            self.running = False

from qq_bot.compliance import finalize_paid_output
from qq_bot.config import DAILY_RESEARCH_LOOP_STATUS_PATH, OUTPUTS_DIR
from qq_bot.data_service import (
    query_close_review_snapshot,
    query_data_trust_status,
    query_market_index,
    query_rocket_candidates,
    query_sector_ranking,
)
from qq_bot.entitlements import EntitlementStore, load_entitlement_store, record_audit
from qq_bot.message_handler import send_message
from qq_bot.preferences import get_report_mode
from qq_bot.outbox import OutboxStore
from qq_bot.qq_message_renderer import (
    render_close_review as render_qq_close_review,
    render_midday_review as render_qq_midday_review,
)
from qq_bot.trading_calendar import get_trading_calendar
from qq_bot.response_templates import (
    format_close_review,
    format_data_trust_status,
    format_midday_review,
    format_premarket_review,
    format_report_missing,
)


MessageSender = Callable[..., bool]
LOGGER = logging.getLogger(__name__)


class PushScheduler:
    """Register and run daily scheduled pushes."""

    def __init__(
        self,
        target_groups: list[int],
        *,
        debug: bool = True,
        entitlement_store: EntitlementStore | None = None,
        message_sender: MessageSender | None = None,
        outbox_drainer: Any | None = None,
        outbox_store: OutboxStore | None = None,
        trading_calendar: Any | None = None,
        research_status_path: str | Path | None = None,
        research_registry: Any | None = None,
    ):
        self.scheduler = BackgroundScheduler()
        self.groups = [int(group_id) for group_id in target_groups]
        self.debug = debug
        self.entitlement_store = entitlement_store
        self.message_sender = message_sender
        self.outbox_drainer = outbox_drainer
        self.outbox_store = outbox_store
        self.trading_calendar = trading_calendar or get_trading_calendar()
        self.research_status_path = Path(research_status_path or DAILY_RESEARCH_LOOP_STATUS_PATH)
        self.research_registry = research_registry
        if self.research_registry is None and not self.debug:
            try:
                from qq_bot.tools import create_default_registry

                self.research_registry = create_default_registry()
            except Exception:
                self.research_registry = None

    def start(self) -> None:
        """Register all daily jobs and start the scheduler."""
        jobs = [
            ("premarket_push", self._push_premarket, 8, 45),
            ("midday_push", self._push_midday, 11, 30),
            ("close_review_push", self._push_close_review, 17, 30),
            ("daily_report_push", self._push_daily_report, 20, 0),
        ]
        for job_id, func, hour, minute in jobs:
            if not self.scheduler.get_job(job_id):
                self.scheduler.add_job(
                    lambda push=func: self._run_scheduled_push(push),
                    CronTrigger(hour=hour, minute=minute),
                    id=job_id,
                    replace_existing=True,
                )
        if self.outbox_drainer is not None and not self.scheduler.get_job("outbox_drain"):
            self.scheduler.add_job(
                self.outbox_drainer.drain_once,
                IntervalTrigger(seconds=60),
                id="outbox_drain",
                replace_existing=True,
            )
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the scheduler if running."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def _store(self) -> EntitlementStore:
        return self.entitlement_store or load_entitlement_store()

    def _run_scheduled_push(self, push: Callable[[], str]) -> str:
        try:
            if not self.trading_calendar.is_session(date.today()):
                return ""
        except Exception:
            return ""
        return push()

    def _push_to_groups(
        self,
        message: str,
        *,
        feature_name: str = "daily_report",
        data_trust_status: dict[str, Any] | None = None,
    ) -> str:
        """Finalize and push a message to all target groups."""
        if not message:
            return ""
        final_message = finalize_paid_output(message)
        data_status = str((data_trust_status or {}).get("status") or "")
        store = self._store()
        for group_id in self.groups:
            tier = store.tier_for("group", group_id)
            if not store.is_allowed("group", group_id, feature_name):
                record_audit(
                    target_type="group",
                    target_id=group_id,
                    feature_name=feature_name,
                    tier=tier,
                    data_status=data_status,
                    send_result=False,
                )
                continue
            sender = self.message_sender or send_message
            sender(
                "group",
                group_id,
                final_message,
                debug=self.debug,
                feature_name=feature_name,
                tier=tier,
                data_status=data_status,
            )
        return final_message

    def _review_payload(
        self,
        signal_summary: str,
        *,
        title: str,
        report_type: str,
        picks: list[dict[str, Any]] | None = None,
        data_trust_status: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        market = query_market_index()
        trust = data_trust_status or query_data_trust_status()
        return {
            "title": title,
            "report_type": report_type,
            "latest_trade_date": market.get("latest_trade_date"),
            "market": market,
            "sectors": query_sector_ranking(3),
            "picks": picks or query_rocket_candidates()[:3],
            "signal_summary": signal_summary,
            "data_trust_status": trust,
        }

    def _blocked_push_message(self, title: str, trust: dict[str, Any]) -> str:
        if trust.get("status") == "failed":
            note = "暂停正式推送：关键数据缺失或不可判定，请先检查本地日报流水线和 data_freshness.json。"
        else:
            note = "仅做离线研究回顾：数据未达到正式今日复盘标准，暂不发送观察池清单。"
        return "\n".join([f"📋 【{title}】", format_data_trust_status(trust), note])

    def _render_guarded_review(self, title: str, report_type: str, signal_summary: str) -> str:
        trust = query_data_trust_status()
        status = trust.get("status")
        if status in {"failed", "stale"}:
            return self._blocked_push_message(title, trust)
        payload = self._review_payload(
            signal_summary,
            title=title,
            report_type=report_type,
            data_trust_status=trust,
        )
        if status == "degraded":
            payload["signal_summary"] = f"{signal_summary} 数据处于降级状态，仅供研究观察。"
        if report_type == "premarket":
            return format_premarket_review(payload)
        if report_type == "midday":
            return format_midday_review(payload)
        return format_close_review(payload)

    def _push_premarket(self) -> str:
        trust = query_data_trust_status()
        message = self._render_guarded_review("早盘前瞻", "premarket", "开盘前瞻：以本地标准股票池和市场闸门为准。")
        return self._push_to_groups(message, feature_name="daily_premarket", data_trust_status=trust)

    def _push_midday(self) -> str:
        trust = query_data_trust_status()
        if trust.get("status") in {"failed", "stale"}:
            message = self._blocked_push_message("午间复盘", trust)
        else:
            payload = self._review_payload(
                "上午盘面以本地市场状态和标准观察池为准。",
                title="午间复盘",
                report_type="midday",
                data_trust_status=trust,
            )
            market = payload.get("market") or {}
            stocks = [
                {
                    "name": item.get("name") or item.get("stock_name"),
                    "reason": item.get("reason")
                    or item.get("entry_reason")
                    or (f"量化评分 {item.get('score')}，等待盘面确认" if item.get("score") is not None else "进入观察范围"),
                }
                for item in payload.get("picks") or []
                if isinstance(item, dict)
            ]
            message = render_qq_midday_review(
                {
                    "regime": market.get("regime"),
                    "market_summary": market.get("reason") or "上午市场以结构性轮动为主。",
                    "hot_sectors": payload.get("sectors") or [],
                    "stocks": stocks,
                    "afternoon_watch": ["热门方向能否继续扩散", "指数成交额与市场承接"],
                    "judgment": "午后重点看量能是否配合，以及前排方向能否保持稳定。",
                }
            )
        return self._push_to_groups(message, feature_name="daily_midday", data_trust_status=trust)

    @staticmethod
    def _tool_records(data: dict[str, Any]) -> list[dict[str, Any]]:
        records = data.get("records") or []
        return [dict(item) for item in records if isinstance(item, dict)] if isinstance(records, list) else []

    def _research_data(self, tool_name: str, target: str = "") -> dict[str, Any]:
        if self.research_registry is None:
            return {}
        try:
            result = self.research_registry.run(tool_name, target)
        except Exception:
            return {}
        if str(getattr(result, "status", "")) not in {"ok", "degraded"}:
            return {}
        data = getattr(result, "data", {})
        return dict(data) if isinstance(data, dict) else {}

    def _close_review_context(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        review_date = str(snapshot.get("data_date") or "")
        regime = str(snapshot.get("market_regime") or "neutral")
        regime_text = {
            "risk_off": "市场承接偏弱，防守特征仍较明显。",
            "risk_on": "风险偏好回升，结构性机会有所增加。",
            "neutral": "多空相对均衡，主线仍需继续确认。",
        }.get(regime, "市场分化仍在，主线持续性需要继续确认。")

        strong_data = self._research_data("strong_stocks", review_date)
        strong_stocks = self._tool_records(strong_data)
        if not strong_stocks:
            strong_stocks = [
                {
                    "name": item.get("name"),
                    "theme": item.get("theme") or item.get("sector") or "量化观察池",
                    "reason": (
                        f"当日量化评分 {item.get('score')}，强势原因待事件数据复核"
                        if item.get("score") is not None
                        else "进入当日观察范围，强势原因待复核"
                    ),
                }
                for item in snapshot.get("picks") or []
                if isinstance(item, dict)
            ]

        northbound_records = self._tool_records(self._research_data("northbound_flow", review_date))
        northbound_text = ""
        if northbound_records:
            net_yuan = float(northbound_records[-1].get("net_yuan") or 0.0)
            direction = "净流入" if net_yuan >= 0 else "净流出"
            northbound_text = f"{direction} {abs(net_yuan) / 100_000_000:.2f} 亿元"

        sector_records = self._tool_records(self._research_data("sector_flow"))
        sector_flows = [
            {
                "name": item.get("sector") or item.get("name"),
                "main_flow_1d_yi": float(item.get("main_net_yuan") or 0.0) / 100_000_000,
            }
            for item in sector_records[:8]
        ]

        dragon_records = self._tool_records(self._research_data("dragon_tiger", review_date))
        dragon_tiger = [
            {
                "name": item.get("name"),
                "net_buy_yi": float(item.get("net_buy_yuan") or 0.0) / 100_000_000,
                "reason": item.get("reason"),
            }
            for item in dragon_records[:8]
        ]
        sentiment = self._research_data("limit_up_sentiment", review_date)
        if not sentiment:
            sentiment = self._research_data("market_sentiment")

        return {
            "as_of": review_date,
            "market_summary": regime_text,
            "strong_stocks": strong_stocks,
            "northbound_text": northbound_text,
            "sector_flows": sector_flows,
            "dragon_tiger": dragon_tiger,
            "sentiment": sentiment,
            "judgment": f"{regime_text} 重点判断资金是否围绕前排方向形成持续合力。",
            "watch_points": ["观察连板高度与炸板变化", "观察主线板块资金持续性"],
        }

    def _research_status(self) -> dict[str, Any]:
        if not self.research_status_path.exists():
            return {}
        try:
            payload = json.loads(self.research_status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _close_review_readiness(
        self,
        trust: dict[str, Any],
        snapshot: dict[str, Any],
    ) -> tuple[bool, str]:
        if trust.get("status") != "fresh" or not trust.get("official_push_allowed", False):
            return False, f"data trust is {trust.get('status') or 'unknown'}"
        daily = trust.get("daily_cache") or {}
        report = trust.get("report") or {}
        if daily.get("status") != "fresh" or report.get("status") != "fresh":
            return False, "daily cache or report is not fresh"
        expected = str(daily.get("expected_trade_date") or "")
        aligned_dates = {
            expected,
            str(daily.get("effective_trade_date") or ""),
            str(trust.get("latest_trade_date") or ""),
            str(trust.get("report_date") or ""),
            str(snapshot.get("data_date") or ""),
        }
        if not expected or "" in aligned_dates or len(aligned_dates) != 1:
            return False, f"closing data dates are not aligned: {sorted(aligned_dates)}"
        research = self._research_status()
        if research.get("result") != "success" or str(research.get("target_date") or "") != expected:
            return False, "daily research loop is incomplete or targets another date"
        return True, ""

    def _push_close_review(self) -> str:
        trust = query_data_trust_status()
        snapshot = query_close_review_snapshot()
        ready, reason = self._close_review_readiness(trust, snapshot)
        if not ready:
            LOGGER.warning("17:30 close review skipped: %s", reason)
            return ""
        message = render_qq_close_review(self._close_review_context(snapshot))
        return self._push_to_groups(message, feature_name="daily_close", data_trust_status=trust)

    def _daily_report_path(self, today: date | None = None) -> Path | None:
        current = today or date.today()
        candidates = [
            OUTPUTS_DIR / f"a_share_daily_report_full_{current.isoformat()}.md",
            OUTPUTS_DIR / f"a_share_daily_report_{current.isoformat()}.md",
        ]
        return next((path for path in candidates if path.exists()), None)

    def _daily_loop_delivery_done(self, group_id: int, target_date: str) -> bool:
        if self.outbox_store is None:
            return False
        key = f"daily_loop:success:{target_date}:{int(group_id)}"
        return any(
            item.get("notification_key") == key and item.get("status") == "delivered"
            for item in self.outbox_store.items()
        )

    def _push_daily_report(self) -> str:
        trust = query_data_trust_status()
        path = self._daily_report_path()
        if not path:
            return self._push_to_groups(format_report_missing(trust), feature_name="daily_report", data_trust_status=trust)
        try:
            body = path.read_text(encoding="utf-8")
        except Exception:
            return self._push_to_groups(
                "📋 【完整日报】\n完整日报读取失败，请检查本地报告文件权限或内容。",
                feature_name="daily_report",
                data_trust_status=trust,
            )
        store = self._store()
        data_status = str(trust.get("status") or "")
        last_message = ""
        for group_id in self.groups:
            report_date = path.stem.rsplit("_", 1)[-1]
            if self._daily_loop_delivery_done(group_id, report_date):
                continue
            tier = store.tier_for("group", group_id)
            if not store.is_allowed("group", group_id, "daily_report"):
                record_audit(
                    target_type="group",
                    target_id=group_id,
                    feature_name="daily_report",
                    tier=tier,
                    data_status=data_status,
                    send_result=False,
                )
                continue
            mode = get_report_mode("group", group_id)
            title = f"📋 【{'日报摘要' if mode == 'summary' else '完整日报'}】{path.name}"
            limit = 700 if mode == "summary" else 1800
            message = f"{title}\n────────────────\n{format_data_trust_status(trust)}\n────────────────\n{body[:limit]}"
            final_message = finalize_paid_output(message)
            sender = self.message_sender or send_message
            sender(
                "group",
                group_id,
                final_message,
                debug=self.debug,
                feature_name="daily_report",
                tier=tier,
                data_status=data_status,
            )
            last_message = final_message
        return last_message
