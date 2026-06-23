#!/usr/bin/env python3
"""Unified backend workflow for the A-Share Lab research agent.

This runner orchestrates existing local scripts and writes one backend status
file. It only prepares research data, signal pools, evidence artifacts, and
validation reports. It does not place orders or connect to broker accounts.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agent_backend_config import config_meta, load_agent_backend_config


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
LOGS = ROOT / "logs"
STATUS_PATH = OUTPUTS / "agent_backend_status.json"


@dataclass(frozen=True)
class WorkflowStep:
    """One executable workflow step."""

    name: str
    command: list[str]
    description: str
    critical: bool = True
    env: dict[str, str] | None = None
    skip_reason: str = ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the unified A-Share Lab agent backend workflow.")
    parser.add_argument("--skip-update", action="store_true", help="跳过行情更新，只使用现有本地缓存。")
    parser.add_argument("--update-days", type=int, default=3, help="日常行情增量更新自然日窗口，默认 3。")
    parser.add_argument("--auto-repair", action="store_true", help="价格校验前先运行保守行情缓存修复。")
    parser.add_argument("--skip-sequoia", action="store_true", help="跳过 Sequoia-X 离线候选池。")
    parser.add_argument("--skip-backtests", action="store_true", help="跳过 forward return 与本地组合回测。")
    parser.add_argument("--full-backtests", action="store_true", help="运行更重的 AKQ 组合/历史验证回测。")
    parser.add_argument("--with-report", action="store_true", help="额外生成 Markdown/Word 日报；需要 Hermes 可用。")
    parser.add_argument("--with-rqalpha", action="store_true", help="额外运行 RQAlpha adapter；缺 bundle 时不会作为关键失败。")
    parser.add_argument("--no-visual-data", action="store_true", help="跳过构建 web/assets 可视化数据。")
    parser.add_argument("--continue-on-critical-failure", action="store_true", help="关键步骤失败后仍继续跑后续步骤。")
    parser.add_argument("--step-timeout", type=int, default=1800, help="单个步骤最长运行秒数，默认 1800。")
    parser.add_argument("--status-output", default=str(STATUS_PATH), help="总状态 JSON 输出路径。")
    return parser.parse_args()


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"_read_error": f"{type(exc).__name__}: {exc}"}


def row_count(path: Path) -> int | None:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8-sig", errors="ignore") as file:
            return max(sum(1 for _ in file) - 1, 0)
    except Exception:
        return None


def file_info(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "path": str(path)}
    stat = path.stat()
    payload: dict[str, Any] = {
        "exists": True,
        "path": str(path),
        "size_bytes": stat.st_size,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }
    if path.suffix.lower() == ".csv":
        payload["row_count"] = row_count(path)
    return payload


def compact_status_snapshot() -> dict[str, Any]:
    freshness = read_json(OUTPUTS / "data_freshness.json")
    full_cache = freshness.get("full_market_cache") or {}
    akq = read_json(OUTPUTS / "akquant_factor_status.json")
    strategy = read_json(OUTPUTS / "daily_strategy_observation.json")
    local_backtest = read_json(OUTPUTS / "local_signal_portfolio_backtest_status.json")
    dashboard = read_json(OUTPUTS / "visual_dashboard_data.json")
    market = dashboard.get("market", {}) if isinstance(dashboard, dict) else {}
    screener = read_json(OUTPUTS / "visual_screener_data.json")
    screener_meta = screener.get("meta", {}) if isinstance(screener, dict) else {}

    return {
        "price_cache": {
            "latest_trade_date": full_cache.get("latest_trade_date"),
            "stock_count": full_cache.get("stock_count"),
            "latest_trade_date_stock_count": full_cache.get("latest_trade_date_stock_count"),
            "coverage_ratio": full_cache.get("coverage_ratio"),
            "is_fresh": full_cache.get("is_fresh"),
            "stale_days": full_cache.get("stale_days"),
        },
        "market": {
            "latest_trade_date": market.get("latest_trade_date"),
            "regime": market.get("regime"),
            "temperature": market.get("temperature"),
            "above_ma20_ratio": market.get("above_ma20_ratio"),
            "median_return_5d": market.get("median_return_5d"),
        },
        "akquant": {
            "success": akq.get("success"),
            "latest_factor_date": akq.get("latest_factor_date"),
            "akq_a_count": (akq.get("cross_validation") or {}).get("akq_a_count"),
            "akq_ab_professional_ab_overlap": (akq.get("cross_validation") or {}).get("akq_ab_professional_ab_overlap"),
        },
        "strategy_observation": {
            "success": strategy.get("success"),
            "latest_date": (strategy.get("market") or {}).get("latest_date"),
            "market_regime": (strategy.get("market") or {}).get("market_regime"),
            "observation_count": strategy.get("observation_count"),
            "simulated_position_count": strategy.get("simulated_position_count"),
            "paper_trading_rows": strategy.get("paper_trading_rows"),
        },
        "backtest": {
            "local_success": local_backtest.get("success"),
            "local_reason": local_backtest.get("reason"),
        },
        "visual_data": {
            "dashboard_market_date": market.get("latest_trade_date"),
            "screener_date": screener_meta.get("latest_trade_date"),
            "screener_rows": screener_meta.get("row_count"),
            "kline_file_count": screener_meta.get("kline_file_count"),
        },
        "key_files": {
            "full_market_recent_price_cache": file_info(OUTPUTS / "full_market_recent_price_cache.csv"),
            "professional_signals": file_info(OUTPUTS / "professional_signals.csv"),
            "akquant_factor_scores": file_info(OUTPUTS / "akquant_factor_scores.csv"),
            "unified_watchlist": file_info(OUTPUTS / "unified_watchlist.csv"),
            "agent_stock_pool": file_info(OUTPUTS / "agent_stock_pool.csv"),
            "paper_trading_signals": file_info(OUTPUTS / "paper_trading_signals.csv"),
            "visual_dashboard_data": file_info(OUTPUTS / "visual_dashboard_data.json"),
            "visual_screener_data": file_info(OUTPUTS / "visual_screener_data.json"),
        },
    }


def build_steps(args: argparse.Namespace, python_bin: str) -> list[WorkflowStep]:
    steps: list[WorkflowStep] = []
    if args.skip_update:
        steps.append(WorkflowStep("market_update", [], "行情增量更新", skip_reason="--skip-update"))
    else:
        steps.append(
            WorkflowStep(
                "market_update",
                [
                    python_bin,
                    str(ROOT / "scripts" / "update_market_daily_fast.py"),
                    "--source",
                    "auto",
                    "--days",
                    str(args.update_days),
                    "--resume",
                ],
                "行情增量更新",
            )
        )

    if args.auto_repair:
        steps.append(
            WorkflowStep(
                "price_repair",
                [python_bin, str(ROOT / "scripts" / "repair_price_cache_abnormal_rows.py")],
                "保守修复行情缓存异常行",
            )
        )
    else:
        steps.append(WorkflowStep("price_repair", [], "保守修复行情缓存异常行", critical=False, skip_reason="需要 --auto-repair"))

    steps.extend(
        [
            WorkflowStep("price_validation", [python_bin, str(ROOT / "scripts" / "validate_price_cache.py")], "价格缓存质量校验"),
            WorkflowStep("data_freshness", [python_bin, str(ROOT / "scripts" / "check_data_freshness.py")], "数据新鲜度与覆盖率检查"),
        ]
    )

    if args.skip_sequoia:
        steps.append(WorkflowStep("sequoia_candidates", [], "Sequoia-X 离线候选池", critical=False, skip_reason="--skip-sequoia"))
    else:
        steps.append(
            WorkflowStep(
                "sequoia_candidates",
                [python_bin, str(ROOT / "scripts" / "run_sequoia_safe.py"), "--offline"],
                "Sequoia-X 离线候选池",
                critical=False,
            )
        )

    steps.extend(
        [
            WorkflowStep("technical_factors", [python_bin, str(ROOT / "scripts" / "enhanced_technical_factors.py")], "候选池技术因子"),
            WorkflowStep("chan_structure", [python_bin, str(ROOT / "scripts" / "chan_structure_analyzer.py")], "缠论近似结构"),
            WorkflowStep("cache_candidates", [python_bin, str(ROOT / "scripts" / "cache_based_candidate_scanner.py")], "全市场缓存补充候选池"),
            WorkflowStep("professional_signals", [python_bin, str(ROOT / "scripts" / "professional_signal_engine.py")], "professional 专业触发信号"),
            WorkflowStep("akquant_factors", [python_bin, str(ROOT / "scripts" / "akquant_factor_adapter.py")], "AKQuant 独立因子评分"),
            WorkflowStep("strategy_observation", [python_bin, str(ROOT / "scripts" / "daily_strategy_observation.py")], "每日策略观察与 paper trading"),
        ]
    )

    if args.skip_backtests:
        steps.append(WorkflowStep("akq_forward_return", [], "AKQ forward return 验证", critical=False, skip_reason="--skip-backtests"))
        steps.append(WorkflowStep("local_portfolio_backtest", [], "本地组合回测", critical=False, skip_reason="--skip-backtests"))
    else:
        steps.append(
            WorkflowStep(
                "akq_forward_return",
                [python_bin, str(ROOT / "scripts" / "backtest_akquant_factors.py")],
                "AKQ forward return 验证",
                critical=False,
            )
        )
        if args.full_backtests:
            steps.append(
                WorkflowStep(
                    "akq_portfolio_backtest",
                    [python_bin, str(ROOT / "scripts" / "backtest_akquant_factors.py"), "--portfolio-backtest", "--historical-professional-backtest", "--market-timing"],
                    "AKQ 组合/历史/择时验证",
                    critical=False,
                )
            )
        steps.append(
            WorkflowStep(
                "local_portfolio_backtest",
                [python_bin, str(ROOT / "scripts" / "local_signal_portfolio_backtest.py")],
                "本地 professional 信号组合回测",
                critical=False,
            )
        )

    if args.with_rqalpha:
        steps.append(
            WorkflowStep(
                "rqalpha_adapter",
                [python_bin, str(ROOT / "scripts" / "rqalpha_signal_backtest_adapter.py")],
                "RQAlpha 回测适配器",
                critical=False,
            )
        )

    if args.no_visual_data:
        steps.append(WorkflowStep("visual_data", [], "可视化数据构建", critical=False, skip_reason="--no-visual-data"))
    else:
        steps.append(
            WorkflowStep(
                "visual_data",
                [python_bin, str(ROOT / "scripts" / "build_visual_dashboard_data.py")],
                "构建工作台 JSON/JS 数据",
                critical=False,
            )
        )

    steps.append(
        WorkflowStep(
            "agent_stock_pool",
            [python_bin, str(ROOT / "scripts" / "build_agent_stock_pool.py")],
            "智能体标准股票池输出",
            critical=False,
        )
    )

    if args.with_report:
        report_env = {"SKIP_TELEGRAM": "1", "SEQUOIA_SAFE_ARGS": "--offline"}
        steps.append(
            WorkflowStep(
                "daily_report",
                [str(ROOT / "scripts" / "daily_a_share_report.sh")],
                "生成 Markdown/Word 日报",
                critical=False,
                env=report_env,
            )
        )
    else:
        steps.append(WorkflowStep("daily_report", [], "生成 Markdown/Word 日报", critical=False, skip_reason="需要 --with-report"))

    return steps


def run_step(step: WorkflowStep, base_env: dict[str, str], log_file: Path, timeout_sec: int) -> dict[str, Any]:
    started = time.time()
    if step.skip_reason:
        return {
            "name": step.name,
            "description": step.description,
            "critical": step.critical,
            "status": "skipped",
            "reason": step.skip_reason,
            "started_at": now_text(),
            "finished_at": now_text(),
            "duration_sec": 0,
            "command": step.command,
        }

    env = dict(base_env)
    if step.env:
        env.update(step.env)
    started_at = now_text()
    output_tail: list[str] = []
    returncode = 1
    timed_out = False
    interrupted = False
    with log_file.open("a", encoding="utf-8") as log:
        log.write(f"\n[{started_at}] START {step.name}: {step.description}\n")
        log.write(f"COMMAND: {' '.join(step.command)}\n")
        log.flush()
        process = subprocess.Popen(
            step.command,
            cwd=str(ROOT),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
        )
        try:
            assert process.stdout is not None
            while True:
                if process.poll() is not None:
                    remaining = process.stdout.read()
                    if remaining:
                        log.write(remaining)
                        output_tail.append(remaining)
                    break
                line = process.stdout.readline()
                if line:
                    log.write(line)
                    output_tail.append(line)
                    if len(output_tail) > 200:
                        output_tail = output_tail[-200:]
                    log.flush()
                if time.time() - started > timeout_sec:
                    timed_out = True
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    break
            returncode = process.wait()
        except KeyboardInterrupt:
            interrupted = True
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
            raise
        finally:
            if interrupted:
                log.write(f"\n[{now_text()}] INTERRUPTED {step.name}\n")
            if timed_out:
                log.write(f"\n[{now_text()}] TIMEOUT {step.name}: exceeded {timeout_sec} sec\n")
            log.flush()
        finished_at = now_text()
        log.write(f"[{finished_at}] END {step.name}: returncode={returncode}\n")

    duration = round(time.time() - started, 3)
    status = "success" if returncode == 0 and not timed_out else "failed"
    return {
        "name": step.name,
        "description": step.description,
        "critical": step.critical,
        "status": status,
        "returncode": returncode,
        "timed_out": timed_out,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_sec": duration,
        "command": step.command,
        "output_tail": "".join(output_tail)[-4000:],
    }


def write_status(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()
    backend_config = load_agent_backend_config()
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    log_file = LOGS / f"agent_backend_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.log"
    status_path = Path(args.status_output)
    python_bin = sys.executable

    base_env = os.environ.copy()
    base_env.setdefault("PYTHONUNBUFFERED", "1")
    steps = build_steps(args, python_bin)
    started_at = now_text()
    print(f"[{started_at}] A-Share agent backend workflow started.")
    print(f"Log: {log_file}")
    print(f"Status: {status_path}")
    print(f"Config: {config_meta()['path']}")

    step_results: list[dict[str, Any]] = []
    overall_status = "success"
    failure_reason = ""

    try:
        for index, step in enumerate(steps, start=1):
            print(f"[{now_text()}] Step {index}/{len(steps)} {step.name}: {step.description}", flush=True)
            result = run_step(step, base_env, log_file, args.step_timeout)
            step_results.append(result)
            print(f"[{now_text()}] -> {result['status']}", flush=True)
            if result["status"] == "failed" and step.critical:
                overall_status = "failed"
                failure_reason = f"critical step failed: {step.name}"
                if not args.continue_on_critical_failure:
                    break
            elif result["status"] == "failed" and overall_status == "success":
                overall_status = "success_with_warnings"
    except KeyboardInterrupt:
        overall_status = "interrupted"
        failure_reason = "interrupted by user"

    if any(item["status"] == "failed" and item.get("critical") for item in step_results):
        overall_status = "failed"
    elif any(item["status"] == "failed" for item in step_results):
        overall_status = "success_with_warnings"

    finished_at = now_text()
    payload = {
        "generated_at": finished_at,
        "started_at": started_at,
        "finished_at": finished_at,
        "status": overall_status,
        "reason": failure_reason,
        "python": python_bin,
        "python_version": sys.version.split()[0],
        "backend_config": {
            "path": config_meta()["path"],
            "exists": config_meta()["exists"],
            "resolved": backend_config,
        },
        "hermes_available": bool(shutil.which("hermes")),
        "log_file": str(log_file),
        "steps": step_results,
        "snapshot": compact_status_snapshot(),
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
            "telegram": False,
            "report_generation_optional": True,
        },
    }
    write_status(status_path, payload)

    print(f"[{finished_at}] Backend workflow finished: {overall_status}")
    print(f"Status written: {status_path}")
    print("Boundary: research data only; no auto trading; no live orders.")
    return 0 if overall_status in {"success", "success_with_warnings"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
