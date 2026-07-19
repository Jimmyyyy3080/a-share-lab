"""Durable, trust-gated daily research workflow."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
from uuid import uuid4

from qq_bot.outbox import OutboxStore
from qq_bot.trading_calendar import TradingCalendarService, get_trading_calendar


StepCallable = Callable[[str], dict[str, Any]]


@dataclass(frozen=True)
class PipelineStep:
    name: str
    run: StepCallable
    max_attempts: int = 2
    retry_delay_seconds: float = 2.0


def _safe_error(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"(?i)(token|secret|password|api[_-]?key)\s*[=:]\s*\S+", r"\1=[redacted]", text)
    return text[:500]


class DailyResearchPipeline:
    def __init__(
        self,
        *,
        status_path: str | Path,
        outbox: OutboxStore,
        target_groups: list[int],
        calendar: TradingCalendarService | Any | None = None,
        steps: list[PipelineStep] | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.status_path = Path(status_path)
        self.outbox = outbox
        self.target_groups = [int(value) for value in target_groups]
        self.calendar = calendar or get_trading_calendar()
        self.steps = list(steps or [])
        self.now_fn = now_fn or datetime.now

    def _read_status(self) -> dict[str, Any]:
        if not self.status_path.exists():
            return {}
        try:
            payload = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _write_status(self, payload: dict[str, Any]) -> None:
        self.status_path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=f".{self.status_path.name}.", suffix=".tmp", dir=self.status_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.status_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _artifacts_exist(record: dict[str, Any]) -> bool:
        artifacts = record.get("artifacts") or []
        return all(Path(str(path)).exists() for path in artifacts)

    def _enqueue(self, *, target_date: str, kind: str, message: str, data_status: str) -> int:
        count = 0
        for group_id in self.target_groups:
            self.outbox.enqueue(
                notification_key=f"daily_loop:{kind}:{target_date}:{group_id}",
                target_type="group",
                target_id=group_id,
                message=message,
                feature_name="daily_report",
                data_status=data_status,
            )
            count += 1
        return count

    def run(self, *, target_date: str = "", resume: bool = True, force: bool = False) -> dict[str, Any]:
        now = self.now_fn()
        if not target_date:
            completed = self.calendar.latest_completed_session(now)
            target_date = completed.isoformat() if completed else ""
        previous = self._read_status()
        prior_steps = previous.get("steps") if previous.get("target_date") == target_date else {}
        manifest: dict[str, Any] = {
            "run_id": uuid4().hex,
            "target_date": target_date,
            "generated_at": now.isoformat(timespec="seconds"),
            "calendar": self.calendar.health(),
            "result": "running",
            "failed_step": "",
            "steps": {},
            "notification_count": 0,
        }
        if not target_date or not self.calendar.health().get("available"):
            manifest["result"] = "blocked"
            manifest["failed_step"] = "calendar"
            manifest["notification_count"] = self._enqueue(
                target_date=target_date or now.date().isoformat(),
                kind="fault",
                message="每日研究流水线未运行：交易日历不可用或无法确定目标交易日。仅供运维检查。",
                data_status="failed",
            )
            self._write_status(manifest)
            return manifest

        trust_output: dict[str, Any] = {}
        for step in self.steps:
            old = (prior_steps or {}).get(step.name) or {}
            if resume and not force and step.name != "trust" and old.get("status") == "success" and self._artifacts_exist(old):
                manifest["steps"][step.name] = {**old, "status": "skipped", "resumed_from_success": True}
                continue
            record: dict[str, Any] = {
                "status": "running",
                "attempts": 0,
                "started_at": datetime.now().isoformat(timespec="seconds"),
                "finished_at": "",
                "duration_seconds": 0.0,
                "detail": "",
                "artifacts": [],
                "error": "",
            }
            manifest["steps"][step.name] = record
            self._write_status(manifest)
            started = time.monotonic()
            output: dict[str, Any] = {}
            for attempt in range(1, max(1, int(step.max_attempts)) + 1):
                record["attempts"] = attempt
                try:
                    output = step.run(target_date) or {}
                    if output.get("ok"):
                        break
                    record["error"] = _safe_error(output.get("detail") or "step returned ok=false")
                    if output.get("retryable") is False:
                        break
                except Exception as exc:  # noqa: BLE001
                    record["error"] = _safe_error(f"{type(exc).__name__}: {exc}")
                if attempt < max(1, int(step.max_attempts)) and step.retry_delay_seconds:
                    time.sleep(max(0.0, float(step.retry_delay_seconds)))
            success = bool(output.get("ok"))
            record["status"] = "success" if success else "failed"
            record["detail"] = str(output.get("detail") or "")[:500]
            record["artifacts"] = [str(path) for path in output.get("artifacts") or []]
            record["finished_at"] = datetime.now().isoformat(timespec="seconds")
            record["duration_seconds"] = round(time.monotonic() - started, 3)
            if step.name == "trust":
                trust_output = dict(output)
            self._write_status(manifest)
            if not success:
                manifest["result"] = "failed"
                manifest["failed_step"] = step.name
                manifest["notification_count"] = self._enqueue(
                    target_date=target_date,
                    kind="fault",
                    message=(
                        f"每日研究流水线失败\n目标交易日：{target_date}\n失败步骤：{step.name}\n"
                        f"原因：{record['error'] or record['detail'] or '未知'}\n"
                        "已保留运行状态，可安全重试；不构成投资建议。"
                    ),
                    data_status="failed",
                )
                self._write_status(manifest)
                return manifest

        if trust_output and not trust_output.get("official_push_allowed", False):
            manifest["result"] = "blocked"
            manifest["failed_step"] = "trust"
            manifest["notification_count"] = self._enqueue(
                target_date=target_date,
                kind="trust_block",
                message=(
                    f"每日报告未通过可信门禁\n目标交易日：{target_date}\n"
                    f"原因：{trust_output.get('detail') or '数据或报告未达到正式推送标准'}\n"
                    "本次不发送观察结论。"
                ),
                data_status=str(trust_output.get("status") or "degraded"),
            )
        else:
            manifest["result"] = "success"
            report_excerpt = ""
            report_record = manifest["steps"].get("report") or {}
            for artifact in report_record.get("artifacts") or []:
                path = Path(str(artifact))
                if path.suffix.lower() == ".md" and path.exists():
                    report_excerpt = path.read_text(encoding="utf-8", errors="ignore")[:1400].strip()
                    break
            manifest["notification_count"] = self._enqueue(
                target_date=target_date,
                kind="success",
                message=(
                    f"A股每日研究报告已完成\n数据截止日：{target_date}\n"
                    "行情同步、专业信号、报告和可信检查均已完成。\n"
                    + (f"\n{report_excerpt}\n" if report_excerpt else "")
                    + "仅供研究观察，不构成投资建议，不做自动交易或实盘下单。"
                ),
                data_status="fresh",
            )
        manifest["finished_at"] = datetime.now().isoformat(timespec="seconds")
        self._write_status(manifest)
        return manifest


def _run_command(command: list[str], *, cwd: Path, timeout_seconds: int, env: dict[str, str] | None = None) -> dict[str, Any]:
    child_env = {**os.environ, **(env or {})}
    existing_pythonpath = str(child_env.get("PYTHONPATH") or "").strip()
    child_env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(cwd.resolve()), existing_pythonpath) if part
    )
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            env=child_env,
            text=True,
            capture_output=True,
            timeout=max(1, int(timeout_seconds)),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "retryable": True, "detail": f"command timed out after {timeout_seconds}s"}
    detail = (completed.stdout or completed.stderr or "").strip()[-500:]
    return {"ok": completed.returncode == 0, "retryable": completed.returncode in {75, 124}, "detail": detail}


def build_default_steps(*, project_root: str | Path, python_bin: str | None = None) -> list[PipelineStep]:
    root = Path(project_root)
    outputs = root / "outputs"
    executable = python_bin or sys.executable

    def sync_validation(target: str) -> dict[str, Any]:
        path = outputs / "market_sync_status.json"
        if not path.exists():
            return {"ok": False, "retryable": False, "detail": "market_sync_status.json missing"}
        try:
            status = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ok": False, "retryable": False, "detail": f"sync manifest unreadable: {exc}"}
        ok = status.get("target_date") == target and status.get("result") == "success" and bool(status.get("coverage_ok", True))
        return {
            "ok": ok,
            "retryable": False,
            "detail": f"result={status.get('result')}, coverage={status.get('coverage_ratio')}",
            "artifacts": [str(path)],
        }

    def freshness(target: str) -> dict[str, Any]:
        result = _run_command([executable, "scripts/check_data_freshness.py"], cwd=root, timeout_seconds=900)
        result["artifacts"] = [str(outputs / "data_freshness.json")]
        return result

    def selection(target: str) -> dict[str, Any]:
        result = _run_command(
            [executable, "scripts/cache_based_candidate_scanner.py"],
            cwd=root,
            timeout_seconds=1800,
            env={"PROFESSIONAL_SIGNAL_MAX_TRADE_DATES": os.environ.get("PROFESSIONAL_SIGNAL_MAX_TRADE_DATES", "260")},
        )
        result["artifacts"] = [str(outputs / "cache_based_candidates.csv"), str(outputs / "final_watchlist.csv")]
        return result

    def signals(target: str) -> dict[str, Any]:
        result = _run_command(
            [executable, "scripts/professional_signal_engine.py"],
            cwd=root,
            timeout_seconds=1800,
            env={"PROFESSIONAL_SIGNAL_MAX_TRADE_DATES": os.environ.get("PROFESSIONAL_SIGNAL_MAX_TRADE_DATES", "260")},
        )
        signal_path = outputs / "professional_signals.csv"
        result["artifacts"] = [str(signal_path), str(outputs / "professional_signals.md")]
        if result.get("ok") and signal_path.exists():
            try:
                import pandas as pd

                dates = pd.read_csv(signal_path, usecols=["data_date"])["data_date"].dropna().astype(str).str[:10]
                if dates.empty or str(dates.max()) != target:
                    return {**result, "ok": False, "retryable": False, "detail": "professional signal data_date mismatch"}
            except Exception as exc:  # noqa: BLE001
                return {**result, "ok": False, "retryable": False, "detail": f"signal validation failed: {exc}"}
        return result

    def report(target: str) -> dict[str, Any]:
        path = outputs / f"a_share_daily_report_{target}.md"
        result = _run_command(
            [executable, "scripts/generate_compact_daily_report.py", "--date", target, "--output", str(path)],
            cwd=root,
            timeout_seconds=900,
        )
        result["artifacts"] = [str(path)]
        if result.get("ok") and (not path.exists() or target not in path.read_text(encoding="utf-8", errors="ignore")[:2000]):
            return {**result, "ok": False, "retryable": False, "detail": "report target date missing"}
        return result

    def trust(target: str) -> dict[str, Any]:
        from qq_bot.data_service import query_data_trust_status

        current = datetime.strptime(f"{target} 20:00:00", "%Y-%m-%d %H:%M:%S")
        status = query_data_trust_status(now=current)
        return {
            "ok": True,
            "official_push_allowed": bool(status.get("official_push_allowed")),
            "status": str(status.get("status") or "unknown"),
            "detail": str(status.get("reason") or ""),
        }

    return [
        PipelineStep("sync_validation", sync_validation, max_attempts=1),
        PipelineStep("freshness", freshness, max_attempts=2, retry_delay_seconds=5),
        PipelineStep("selection", selection, max_attempts=2, retry_delay_seconds=10),
        PipelineStep("signals", signals, max_attempts=2, retry_delay_seconds=10),
        PipelineStep("report", report, max_attempts=2, retry_delay_seconds=5),
        PipelineStep("trust", trust, max_attempts=1),
    ]
