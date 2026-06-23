"""Daily push scheduler for the Phase 1 QQ bot."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from qq_bot.compliance import finalize_output
from qq_bot.config import OUTPUTS_DIR
from qq_bot.data_service import query_market_index, query_rocket_candidates, query_sector_ranking
from qq_bot.message_handler import send_message
from qq_bot.response_templates import format_daily_review, format_rocket_alert


class PushScheduler:
    """Register and run daily scheduled pushes."""

    def __init__(self, target_groups: list[int], *, debug: bool = True):
        self.scheduler = BackgroundScheduler()
        self.groups = [int(group_id) for group_id in target_groups]
        self.debug = debug

    def start(self) -> None:
        """Register all daily jobs and start the scheduler."""
        jobs = [
            ("premarket_push", self._push_premarket, 8, 45),
            ("midday_push", self._push_midday, 11, 30),
            ("close_alert_push", self._push_close_alert, 15, 0),
            ("signal_push", self._push_signal_summary, 15, 30),
            ("daily_report_push", self._push_daily_report, 20, 0),
        ]
        for job_id, func, hour, minute in jobs:
            if not self.scheduler.get_job(job_id):
                self.scheduler.add_job(func, CronTrigger(hour=hour, minute=minute), id=job_id, replace_existing=True)
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the scheduler if running."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def _push_to_groups(self, message: str) -> str:
        """Finalize and push a message to all target groups."""
        if not message:
            return ""
        final_message = finalize_output(message)
        for group_id in self.groups:
            send_message("group", group_id, final_message, debug=self.debug)
        return final_message

    def _review_payload(self, signal_summary: str, picks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        market = query_market_index()
        return {
            "latest_trade_date": market.get("latest_trade_date"),
            "market": market,
            "sectors": query_sector_ranking(3),
            "picks": picks or query_rocket_candidates()[:3],
            "signal_summary": signal_summary,
        }

    def _push_premarket(self) -> str:
        message = format_daily_review(self._review_payload("开盘前瞻：以本地标准股票池和市场闸门为准。"))
        return self._push_to_groups(message)

    def _push_midday(self) -> str:
        message = format_daily_review(self._review_payload("午间复盘：基于本地缓存市场状态和标准股票池。"))
        return self._push_to_groups(message)

    def _push_close_alert(self) -> str:
        candidates = query_rocket_candidates()
        if candidates:
            message = "\n\n".join(format_rocket_alert(item) for item in candidates[:3])
        else:
            message = format_rocket_alert({})
        return self._push_to_groups(message)

    def _push_signal_summary(self) -> str:
        message = format_daily_review(self._review_payload("量化信号摘要：仅作研究观察，等待人工复核。"))
        return self._push_to_groups(message)

    def _daily_report_path(self, today: date | None = None) -> Path | None:
        current = today or date.today()
        candidates = [
            OUTPUTS_DIR / f"a_share_daily_report_full_{current.isoformat()}.md",
            OUTPUTS_DIR / f"a_share_daily_report_{current.isoformat()}.md",
        ]
        return next((path for path in candidates if path.exists()), None)

    def _push_daily_report(self) -> str:
        path = self._daily_report_path()
        if not path:
            return ""
        try:
            body = path.read_text(encoding="utf-8")
        except Exception:
            return ""
        title = f"📋 【完整日报】{path.name}"
        message = f"{title}\n────────────────\n{body[:1800]}"
        return self._push_to_groups(message)
