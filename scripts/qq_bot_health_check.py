#!/usr/bin/env python3
"""Read-only health check for the QQ bot runtime."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _check(ok: bool, status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    result = {"ok": bool(ok), "status": status, "detail": detail}
    result.update(extra)
    return result


def check_daily_report(
    outputs_dir: str | Path,
    *,
    calendar_service: Any,
    now: datetime | None = None,
) -> dict[str, Any]:
    report_date = calendar_service.latest_completed_session(now or datetime.now())
    if report_date is None:
        return _check(False, "failed", "latest completed exchange session unavailable", report_date="")
    target = report_date.isoformat()
    root = Path(outputs_dir)
    candidates = [
        root / f"a_share_daily_report_full_{target}.md",
        root / f"a_share_daily_report_{target}.md",
    ]
    found = next((path for path in candidates if path.exists()), None)
    return _check(
        found is not None,
        "healthy" if found else "degraded",
        found.name if found else f"report for {target} not found",
        report_date=target,
    )


def run_health_check(
    *,
    entitlements_path: str | Path | None = None,
    audit_log_path: str | Path | None = None,
) -> dict[str, Any]:
    checks: dict[str, dict[str, Any]] = {}

    try:
        from qq_bot.config import (
            ALERT_EVALUATION_DIR,
            DAILY_RESEARCH_LOOP_STATUS_PATH,
            ENTITY_MAPPING_STATUS_PATH,
            OUTPUTS_DIR,
            QQ_BOT_AUDIT_LOG_PATH,
            QQ_BOT_ENTITLEMENTS_PATH,
            QQ_BOT_OUTBOX_PATH,
            QQ_BOT_SNAPSHOT_DIR,
            QQ_BOT_LLM_ENABLED,
            QQ_BOT_LLM_PROVIDER,
        )
        from qq_bot.data_service import query_data_trust_status, query_market_sync_status
        from qq_bot.market_watcher import MarketWatcher
        from qq_bot.push_scheduler import PushScheduler
        from qq_bot.outbox import OutboxStore
        from qq_bot.alert_evaluation import AlertEvaluationStore
        from qq_bot.trading_calendar import get_trading_calendar
        from qq_bot.realtime_validation import validate_realtime_source
        from qq_bot.claim_verifier import verify_research_result
        from qq_bot.entitlements import record_audit
        from qq_bot.runtime_info import runtime_status

        checks["imports"] = _check(True, "healthy", "QQ bot modules imported")
    except Exception as exc:
        return {
            "status": "failed",
            "checks": {"imports": _check(False, "failed", str(exc))},
        }

    try:
        scheduler = PushScheduler([100000001], debug=True)
        scheduler.start()
        job_ids = sorted(job.id for job in scheduler.scheduler.get_jobs())
        scheduler.stop()
        checks["push_scheduler"] = _check(bool(job_ids), "healthy", "push jobs registered", jobs=job_ids)
        checks["scheduled_push"] = _check(bool(job_ids), "healthy", "scheduled push jobs registered", jobs=job_ids)
    except Exception as exc:
        checks["push_scheduler"] = _check(False, "failed", str(exc))
        checks["scheduled_push"] = _check(False, "failed", str(exc))

    watcher_job_ids: list[str] = []
    try:
        watcher = MarketWatcher(debug=True)
        watcher.start([100000001])
        watcher_job_ids = sorted(job.id for job in watcher.scheduler.get_jobs())
        watcher.stop()
        checks["market_watcher"] = _check(
            bool(watcher_job_ids), "healthy", "watch jobs registered", jobs=watcher_job_ids
        )
    except Exception as exc:
        checks["market_watcher"] = _check(False, "failed", str(exc))

    try:
        runtime = runtime_status()
        build = str(runtime.get("build_version") or "unknown")
        checks["runtime_version"] = _check(
            build != "unknown",
            "healthy" if build != "unknown" else "degraded",
            f"build={build} research_v2={runtime.get('research_v2_rollout')}",
            **runtime,
        )
    except Exception as exc:
        checks["runtime_version"] = _check(False, "failed", str(exc))

    for check_name, job_id, label in (
        ("rocket_full_market", "rocket_full_market_discovery", "full-market discovery"),
        ("rocket_priority", "rocket_priority_confirmation", "priority confirmation"),
    ):
        registered = job_id in watcher_job_ids
        checks[check_name] = _check(
            registered,
            "healthy" if registered else "degraded",
            f"{label} job registered" if registered else f"{label} job missing",
            job_id=job_id,
        )

    try:
        trust = query_data_trust_status()
        status = str(trust.get("status") or "unknown")
        checks["data_trust"] = _check(
            status not in {"failed", "unknown"},
            "healthy" if status == "fresh" else "degraded",
            str(trust.get("reason") or ""),
            data_status=status,
            latest_trade_date=trust.get("latest_trade_date"),
        )
    except Exception as exc:
        checks["data_trust"] = _check(False, "failed", str(exc))

    try:
        sync = query_market_sync_status()
        result = str(sync.get("result") or "missing")
        available = bool(sync.get("available"))
        healthy = available and result == "success" and bool(sync.get("coverage_ok", True))
        checks["market_sync"] = _check(
            healthy,
            "healthy" if healthy else "degraded",
            str(sync.get("reason") or (f"last result: {result}" if available else "no market sync status")),
            sync_result=result,
            target_date=sync.get("target_date"),
            final_count=sync.get("final_count"),
            missing_count=sync.get("missing_count"),
            coverage_ratio=sync.get("coverage_ratio"),
        )
    except Exception as exc:
        checks["market_sync"] = _check(False, "failed", str(exc))

    try:
        mapping_path = Path(ENTITY_MAPPING_STATUS_PATH)
        mapping = json.loads(mapping_path.read_text(encoding="utf-8")) if mapping_path.exists() else {}
        mapping_status = str(mapping.get("status") or "missing")
        checks["entity_mapping"] = _check(
            mapping_status in {"healthy", "degraded"},
            "healthy" if mapping_status == "healthy" else "degraded",
            "；".join(mapping.get("reasons") or []) or mapping_status,
            mapping_status=mapping_status,
            stock_count=mapping.get("stock_count"),
            industry_coverage_ratio=mapping.get("industry_coverage_ratio"),
            concept_join_coverage_ratio=mapping.get("concept_join_coverage_ratio"),
            effective_time=mapping.get("effective_time"),
        )
    except Exception as exc:
        checks["entity_mapping"] = _check(False, "degraded", str(exc))

    try:
        calendar = get_trading_calendar().health()
        available = bool(calendar.get("available"))
        checks["trading_calendar"] = _check(
            available,
            "healthy" if available else "failed",
            str(calendar.get("reason") or calendar.get("source") or ""),
            source=calendar.get("source"),
            override_count=calendar.get("override_count"),
        )
    except Exception as exc:
        checks["trading_calendar"] = _check(False, "failed", str(exc))

    try:
        pipeline_path = Path(DAILY_RESEARCH_LOOP_STATUS_PATH)
        payload = json.loads(pipeline_path.read_text(encoding="utf-8")) if pipeline_path.exists() else {}
        result = str(payload.get("result") or "missing")
        checks["daily_research_loop"] = _check(
            result == "success",
            "healthy" if result == "success" else "degraded",
            str(payload.get("failed_step") or ("no daily loop status" if not payload else result)),
            target_date=payload.get("target_date"),
            failed_step=payload.get("failed_step"),
        )
    except Exception as exc:
        checks["daily_research_loop"] = _check(False, "failed", str(exc))

    try:
        backlog = OutboxStore(QQ_BOT_OUTBOX_PATH).backlog_count()
        checks["official_outbox"] = _check(
            backlog == 0,
            "healthy" if backlog == 0 else "degraded",
            f"pending notifications: {backlog}",
            backlog=backlog,
        )
    except Exception as exc:
        checks["official_outbox"] = _check(False, "failed", str(exc))

    try:
        evaluation = AlertEvaluationStore(ALERT_EVALUATION_DIR).daily_summary()
        poll_count = int(evaluation.get("poll_count") or 0)
        session_expected = get_trading_calendar().is_session(date.today())
        healthy = poll_count > 0 or not session_expected
        detail = f"polls={poll_count}, emitted={int(evaluation.get('emitted_count') or 0)}"
        if not session_expected and poll_count == 0:
            detail = "non-trading day; live polling not expected"
        checks["intraday_evaluation"] = _check(
            healthy,
            "healthy" if healthy else "degraded",
            detail,
            poll_count=poll_count,
            stock_source_switches=evaluation.get("stock_source_switches"),
            sector_source_switches=evaluation.get("sector_source_switches"),
        )
    except Exception as exc:
        checks["intraday_evaluation"] = _check(False, "failed", str(exc))

    try:
        checks["daily_report"] = check_daily_report(
            OUTPUTS_DIR,
            calendar_service=get_trading_calendar(),
        )
    except Exception as exc:
        checks["daily_report"] = _check(False, "failed", str(exc))

    entitlement_file = Path(entitlements_path or QQ_BOT_ENTITLEMENTS_PATH)
    try:
        checks["entitlements"] = _check(
            entitlement_file.exists(),
            "healthy" if entitlement_file.exists() else "degraded",
            str(entitlement_file),
        )
    except Exception as exc:
        checks["entitlements"] = _check(False, "failed", str(exc))

    audit_file = Path(audit_log_path or QQ_BOT_AUDIT_LOG_PATH)
    try:
        record_audit(
            target_type="health_check",
            target_id=0,
            feature_name="runtime_health",
            tier="internal",
            data_status="probe",
            send_result=False,
            audit_log_path=audit_file,
        )
        checks["audit_log"] = _check(True, "healthy", str(audit_file))
    except Exception as exc:
        checks["audit_log"] = _check(False, "failed", str(exc))

    try:
        snapshot_dir = Path(QQ_BOT_SNAPSHOT_DIR)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        probe = snapshot_dir / ".healthcheck.tmp"
        probe.write_text("{}", encoding="utf-8")
        json.loads(probe.read_text(encoding="utf-8"))
        probe.unlink(missing_ok=True)
        snapshots = sorted(snapshot_dir.rglob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        latest_ok = True
        latest_name = "no snapshots yet"
        if snapshots:
            latest_name = snapshots[0].name
            latest_ok = isinstance(json.loads(snapshots[0].read_text(encoding="utf-8")), dict)
        checks["trusted_snapshots"] = _check(
            latest_ok,
            "healthy" if snapshots and latest_ok else "degraded",
            latest_name,
            snapshot_count=len(snapshots),
        )
    except Exception as exc:
        checks["trusted_snapshots"] = _check(False, "failed", str(exc))

    try:
        credential_present = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
        configured = QQ_BOT_LLM_ENABLED and QQ_BOT_LLM_PROVIDER == "deepseek"
        healthy = not configured or credential_present
        checks["research_reasoner"] = _check(
            healthy,
            "healthy" if healthy else "degraded",
            "provider configured" if configured else "provider disabled",
            provider=QQ_BOT_LLM_PROVIDER,
            enabled=QQ_BOT_LLM_ENABLED,
            credentials_configured=credential_present,
        )
    except Exception as exc:
        checks["research_reasoner"] = _check(False, "failed", str(exc))

    try:
        verified = verify_research_result(
            {
                "summary": "",
                "confirmed_facts": [],
                "interpretations": [],
                "hypotheses": [],
                "additional_tool_requests": [],
            },
            {"evidence_items": [], "metrics": {}},
        )
        action = str(verified.get("verification_action") or "unknown")
        checks["claim_verifier"] = _check(
            action in {"allow", "rewrite"},
            "healthy" if action in {"allow", "rewrite"} else "failed",
            f"local verification action: {action}",
            action=action,
        )
    except Exception as exc:
        checks["claim_verifier"] = _check(False, "failed", str(exc))

    try:
        payload = validate_realtime_source()
        adapter_status = str(payload.get("status") or "unknown")
        checks["realtime_adapter"] = _check(
            adapter_status != "failed",
            "healthy" if adapter_status == "healthy" else "degraded",
            str(payload.get("reason") or adapter_status),
            source=payload.get("source"),
            adapter_status=adapter_status,
            quote_status=payload.get("quote_status"),
            sector_status=payload.get("sector_status"),
            latest_quote_time=payload.get("latest_quote_time"),
            trading_time=payload.get("trading_time"),
        )
    except Exception as exc:
        checks["realtime_adapter"] = _check(False, "failed", str(exc))

    critical_failed = any(
        not item.get("ok") and item.get("status") == "failed"
        for key, item in checks.items()
        if key in {
            "imports",
            "push_scheduler",
            "scheduled_push",
            "market_watcher",
            "audit_log",
            "trading_calendar",
            "trusted_snapshots",
            "claim_verifier",
        }
    )
    any_degraded = any(item.get("status") == "degraded" for item in checks.values())
    status = "failed" if critical_failed else "degraded" if any_degraded else "healthy"
    return {"status": status, "checks": checks}


def format_text(result: dict[str, Any]) -> str:
    lines = [f"QQ Bot Health: {result.get('status')}"]
    for name, item in (result.get("checks") or {}).items():
        lines.append(f"- {name}: {item.get('status')} - {item.get('detail')}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check QQ bot local runtime health.")
    parser.add_argument("--text", action="store_true", help="print human-readable text instead of JSON")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / "config" / "qq_bot.env"), help="local env file")
    parser.add_argument(
        "--no-env-file",
        action="store_true",
        help="use environment variables already supplied by the process supervisor",
    )
    args = parser.parse_args(argv)
    from qq_bot.env_loader import load_env_file

    if not args.no_env_file:
        load_env_file(args.env_file)
    result = run_health_check()
    if args.text:
        print(format_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 2 if result.get("status") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
