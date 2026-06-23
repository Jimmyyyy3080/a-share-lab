#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RQAlpha 信号组合回测适配器。

本脚本只做本地历史回测适配，不接入自动交易，不做实盘下单，
不调用真实账户，不写入 Sequoia-X 数据库，也不修改 Sequoia-X 核心代码。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
SIGNALS_CSV = OUTPUT_DIR / "professional_signals.csv"
FULL_MARKET_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"

CONFIG_PATH = OUTPUT_DIR / "rqalpha_backtest_config.yml"
STRATEGY_PATH = OUTPUT_DIR / "rqalpha_signal_strategy.py"
REPORT_PATH = OUTPUT_DIR / "rqalpha_backtest_report.md"
STATUS_PATH = OUTPUT_DIR / "rqalpha_backtest_status.json"
RESULT_PICKLE_PATH = OUTPUT_DIR / "rqalpha_backtest_result.pkl"
RESULT_CSV_PATH = OUTPUT_DIR / "rqalpha_backtest_result.csv"
SUMMARY_JSON_PATH = OUTPUT_DIR / "rqalpha_backtest_summary.json"

INITIAL_CAPITAL = 1_000_000
MAX_HOLDINGS = 10
MIN_HOLDINGS_BEFORE_B_SUPPLEMENT = 5
REBALANCE_DAYS = 5
BENCHMARK = "000300.XSHG"
DEFAULT_BUNDLE_PATH = Path.home() / ".rqalpha" / "bundle"


@dataclass
class SelectedStock:
    """记录本次交给 RQAlpha 的股票池，便于生成策略和报告。"""

    stock_code: str
    rqalpha_code: str
    stock_name: str
    professional_score: float
    professional_level: str
    signal_types: str


@dataclass
class CommandResult:
    """统一保存外部命令结果，避免异常被静默吞掉。"""

    command: list[str]
    returncode: int | None
    stdout: str
    stderr: str
    error: str


def ensure_output_dir() -> None:
    """确保输出目录存在；本脚本只写 outputs 下的适配层产物。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def run_command(command: list[str], timeout: int = 60) -> CommandResult:
    """安全执行命令并捕捉输出，任何失败都返回结构化信息。"""

    try:
        proc = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(
            command=command,
            returncode=proc.returncode,
            stdout=proc.stdout[-5000:],
            stderr=proc.stderr[-5000:],
            error="",
        )
    except Exception as exc:  # noqa: BLE001 - 这里必须兜住环境异常，写入状态报告。
        return CommandResult(
            command=command,
            returncode=None,
            stdout="",
            stderr="",
            error=f"{type(exc).__name__}: {exc}",
        )


def normalize_stock_code(value: Any) -> str:
    """把 CSV 里的股票代码归一成 6 位数字字符串。"""

    match = re.search(r"\d{6}", str(value))
    return match.group(0) if match else ""


def to_rqalpha_code(stock_code: str) -> tuple[str | None, str]:
    """将 A 股代码转成 RQAlpha order_book_id；第一版跳过北交所。"""

    code = normalize_stock_code(stock_code)
    if not code:
        return None, "股票代码为空或无法识别"
    if code.startswith(("8", "4", "9")):
        return None, "北交所或暂不支持市场股票第一版暂不适配 RQAlpha，已跳过"
    if code.startswith(("600", "601", "603", "605", "688")):
        return f"{code}.XSHG", ""
    if code.startswith(("000", "001", "002", "003", "300", "301")):
        return f"{code}.XSHE", ""
    return None, "无法根据代码前缀判断交易所，已跳过"


def load_latest_market_snapshot() -> dict[str, Any]:
    """读取全市场缓存的最新日快照，用于过滤停牌或异常股票。"""

    if not FULL_MARKET_CACHE_CSV.exists():
        raise FileNotFoundError(f"未找到全市场行情缓存：{FULL_MARKET_CACHE_CSV}")

    usecols = ["stock_code", "date", "close", "high", "low", "volume", "amount"]
    df = pd.read_csv(FULL_MARKET_CACHE_CSV, usecols=usecols, dtype={"stock_code": str})
    df["stock_code"] = df["stock_code"].apply(normalize_stock_code)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ["close", "high", "low", "volume", "amount"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["stock_code", "date"]).sort_values(["stock_code", "date"])
    latest_date = df["date"].max()
    latest_rows = df.groupby("stock_code", as_index=False).tail(1)
    rows = {
        row["stock_code"]: {
            "date": row["date"].date().isoformat(),
            "close": safe_float(row.get("close")),
            "high": safe_float(row.get("high")),
            "low": safe_float(row.get("low")),
            "volume": safe_float(row.get("volume")),
            "amount": safe_float(row.get("amount")),
        }
        for _, row in latest_rows.iterrows()
    }
    return {
        "latest_date": latest_date.date().isoformat(),
        "min_date": df["date"].min().date().isoformat(),
        "stock_count": int(df["stock_code"].nunique()),
        "latest_date_stock_count": int((df["date"] == latest_date).sum()),
        "rows": rows,
    }


def safe_float(value: Any, default: float = 0.0) -> float:
    """把可能为空的数值转成 float，失败时返回默认值。"""

    try:
        if pd.isna(value):
            return default
        return float(value)
    except Exception:  # noqa: BLE001
        return default


def signal_filter_reason(row: pd.Series, snapshot: dict[str, Any]) -> str:
    """过滤 ST、停牌、无最新行情或明显异常的股票。"""

    code = normalize_stock_code(row.get("stock_code", ""))
    name = str(row.get("stock_name", ""))
    risk_flags = str(row.get("risk_flags", ""))
    upper_name = name.upper()
    if "ST" in upper_name or "*ST" in upper_name or "ST" in risk_flags.upper():
        return "ST/*ST 或风险标记包含 ST，已跳过"

    latest_row = snapshot["rows"].get(code)
    if not latest_row:
        return "全市场缓存中未找到该股票最新行情，已跳过"
    if latest_row["date"] != snapshot["latest_date"]:
        return f"最新行情停留在 {latest_row['date']}，疑似停牌或无最新交易，已跳过"

    close = latest_row["close"]
    high = latest_row["high"]
    low = latest_row["low"]
    volume = latest_row["volume"]
    amount = latest_row["amount"]
    if close <= 0 or high <= 0 or low <= 0 or high < low:
        return "最新 OHLC 价格异常，已跳过"
    if volume <= 0 or amount <= 0:
        return "最新成交量或成交额为 0，疑似停牌或不可交易，已跳过"
    if close < low * 0.8 or close > high * 1.2:
        return "最新收盘价明显偏离日内高低价，已跳过"
    return ""


def select_signal_pool() -> tuple[list[SelectedStock], list[dict[str, Any]], str]:
    """读取专业信号，优先选择 A 级；A 级不足 5 只时用 B 级补足。"""

    if not SIGNALS_CSV.exists():
        raise FileNotFoundError(f"未找到专业信号文件：{SIGNALS_CSV}")

    df = pd.read_csv(SIGNALS_CSV, dtype={"stock_code": str}).fillna("")
    required = {"stock_code", "stock_name", "professional_score", "professional_level", "signal_types", "risk_flags"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"professional_signals.csv 缺少必要字段：{missing}")

    df["stock_code"] = df["stock_code"].apply(normalize_stock_code)
    df["professional_score"] = pd.to_numeric(df["professional_score"], errors="coerce").fillna(0)
    snapshot = load_latest_market_snapshot()

    a_level = df[df["professional_level"] == "A 级重点观察"].copy()
    b_level = df[df["professional_level"] == "B 级普通观察"].copy()

    selected: list[SelectedStock] = []
    skipped: list[dict[str, Any]] = []
    used_codes: set[str] = set()

    def add_from_frame(frame: pd.DataFrame, level_source: str, target_count: int) -> None:
        """按评分从指定等级补充股票，遇到不支持标的就记录跳过原因。"""

        for _, row in frame.sort_values("professional_score", ascending=False).iterrows():
            if len(selected) >= target_count:
                break
            code = normalize_stock_code(row["stock_code"])
            if not code or code in used_codes:
                continue
            rqalpha_code, reason = to_rqalpha_code(code)
            if not rqalpha_code:
                skipped.append(
                    {
                        "stock_code": code,
                        "stock_name": row.get("stock_name", ""),
                        "professional_level": row.get("professional_level", ""),
                        "source": level_source,
                        "reason": reason,
                    }
                )
                continue
            filter_reason = signal_filter_reason(row, snapshot)
            if filter_reason:
                skipped.append(
                    {
                        "stock_code": code,
                        "stock_name": row.get("stock_name", ""),
                        "professional_level": row.get("professional_level", ""),
                        "source": level_source,
                        "reason": filter_reason,
                    }
                )
                continue
            selected.append(
                SelectedStock(
                    stock_code=code,
                    rqalpha_code=rqalpha_code,
                    stock_name=str(row.get("stock_name", "")),
                    professional_score=round(float(row.get("professional_score", 0)), 3),
                    professional_level=str(row.get("professional_level", "")),
                    signal_types=str(row.get("signal_types", "")),
                )
            )
            used_codes.add(code)

    add_from_frame(a_level, "A 级重点观察", MAX_HOLDINGS)
    if len(selected) < MIN_HOLDINGS_BEFORE_B_SUPPLEMENT:
        add_from_frame(b_level, "B 级普通观察补足", MAX_HOLDINGS)
        if a_level.empty:
            selection_source = "A 级为空，改用 B 级普通观察中 professional_score 前 10"
        else:
            selection_source = f"A 级可用股票不足 {MIN_HOLDINGS_BEFORE_B_SUPPLEMENT} 只，已用 B 级普通观察补足"
    else:
        selection_source = "A 级重点观察"

    return selected, skipped, selection_source


def derive_backtest_dates(selected: list[SelectedStock]) -> dict[str, Any]:
    """从全市场缓存推导最近 60 个自然日或可用最近区间。"""

    if not FULL_MARKET_CACHE_CSV.exists():
        raise FileNotFoundError(f"未找到全市场行情缓存：{FULL_MARKET_CACHE_CSV}")

    usecols = ["stock_code", "date"]
    df = pd.read_csv(FULL_MARKET_CACHE_CSV, usecols=usecols, dtype={"stock_code": str})
    df["stock_code"] = df["stock_code"].apply(normalize_stock_code)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["stock_code", "date"])

    end_date = df["date"].max().date()
    min_date = df["date"].min().date()
    start_candidate = end_date - timedelta(days=60)
    start_date = max(min_date, start_candidate)
    selected_codes = {item.stock_code for item in selected}
    selected_df = df[df["stock_code"].isin(selected_codes)] if selected_codes else pd.DataFrame()

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "cache_min_date": df["date"].min().date().isoformat(),
        "cache_max_date": df["date"].max().date().isoformat(),
        "selected_cache_min_date": selected_df["date"].min().date().isoformat() if not selected_df.empty else "",
        "selected_cache_max_date": selected_df["date"].max().date().isoformat() if not selected_df.empty else "",
        "date_source": "full_market_cache_latest_date",
    }


def quote_yaml(value: str) -> str:
    """写 YAML 时做最小必要转义，避免额外依赖 PyYAML。"""

    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def write_strategy(selected: list[SelectedStock]) -> None:
    """生成 RQAlpha 策略文件，策略只做历史回测等权调仓。"""

    pool_repr = json.dumps([item.rqalpha_code for item in selected], ensure_ascii=False, indent=4)
    strategy = f'''# -*- coding: utf-8 -*-
"""
本策略仅用于本地历史回测。
不构成投资建议。
不做自动交易。
不做实盘下单。

策略说明：
- 股票池来自 outputs/professional_signals.csv 的专业量化观察信号。
- 每 {REBALANCE_DAYS} 个交易日做一次等权调仓。
- 不使用未来函数，只读取当前 bar_dict 中的日线 bar。
"""

from rqalpha.apis import *


STOCK_POOL = {pool_repr}


def init(context):
    # 固定股票池由适配器生成，RQAlpha 回测期间不动态读取外部文件。
    context.stock_pool = STOCK_POOL
    context.rebalance_days = {REBALANCE_DAYS}
    context.day_count = 0
    update_universe(context.stock_pool)


def handle_bar(context, bar_dict):
    # 使用 bar 计数控制调仓频率，不读取未来价格或未来信号。
    context.day_count += 1
    if context.day_count == 1 or (context.day_count - 1) % context.rebalance_days == 0:
        rebalance(context, bar_dict)


def _is_tradable(order_book_id, bar_dict):
    # RQAlpha 日线 bar 的 is_trading 通常由 volume > 0 推导，停牌或无成交则跳过。
    try:
        bar = bar_dict[order_book_id]
    except Exception:
        return False
    if getattr(bar, "is_trading", True) is False:
        return False
    close_price = getattr(bar, "close", None)
    if close_price is None or close_price != close_price or close_price <= 0:
        return False
    volume = getattr(bar, "volume", None)
    if volume is not None and volume == volume and volume <= 0:
        return False

    # 涨跌停附近的股票可成交性较差，第一版回测样例中直接跳过本次调仓。
    limit_up = getattr(bar, "limit_up", None)
    limit_down = getattr(bar, "limit_down", None)
    if limit_up is not None and limit_up == limit_up and limit_up > 0 and close_price >= limit_up * 0.999:
        return False
    if limit_down is not None and limit_down == limit_down and limit_down > 0 and close_price <= limit_down * 1.001:
        return False
    return True


def rebalance(context, bar_dict):
    # 本策略仅做普通股票账户等权目标仓位，不做融资融券、不做 T+0。
    if not context.stock_pool:
        return

    tradable_pool = [order_book_id for order_book_id in context.stock_pool if _is_tradable(order_book_id, bar_dict)]
    if not tradable_pool:
        return

    target_weight = 1.0 / len(tradable_pool)

    # 清理不在当前股票池中的历史持仓，避免策略文件重生成后遗留仓位。
    current_positions = getattr(context.portfolio, "positions", {{}})
    for order_book_id in list(current_positions.keys()):
        if order_book_id not in context.stock_pool:
            order_target_percent(order_book_id, 0)

    # 对可交易股票做等权配置；不可交易股票保持原状，由下一次调仓再处理。
    for order_book_id in tradable_pool:
        order_target_percent(order_book_id, target_weight)
'''
    STRATEGY_PATH.write_text(strategy, encoding="utf-8")


def write_config(dates: dict[str, Any], bundle_path: Path) -> None:
    """生成 RQAlpha 配置文件，字段兼容当前 6.1.5 版本。"""

    config = f"""version: 0.1.6

base:
  data_bundle_path: {quote_yaml(str(bundle_path))}
  strategy_file: {quote_yaml(str(STRATEGY_PATH.relative_to(PROJECT_ROOT)))}
  start_date: {quote_yaml(dates["start_date"])}
  end_date: {quote_yaml(dates["end_date"])}
  frequency: 1d
  run_type: b
  benchmark: {quote_yaml(BENCHMARK)}
  margin_multiplier: 1
  accounts:
    stock: {INITIAL_CAPITAL}

extra:
  log_level: info

mod:
  sys_accounts:
    enabled: true
    stock_t1: true
    validate_stock_position: true
    financing_stocks_restriction_enabled: false
  sys_progress:
    enabled: true
    show: true
  sys_analyser:
    enabled: true
    benchmark: {quote_yaml(BENCHMARK)}
    record: true
    output_file: {quote_yaml(str(RESULT_PICKLE_PATH.relative_to(PROJECT_ROOT)))}
    report_save_path: null
    plot: false
"""
    CONFIG_PATH.write_text(config, encoding="utf-8")


def cleanup_result_outputs() -> None:
    """清理上一次 RQAlpha 结果，避免 bundle 缺失时误读旧结果。"""

    for path in [RESULT_PICKLE_PATH, RESULT_CSV_PATH, SUMMARY_JSON_PATH]:
        if path.exists():
            path.unlink()


def unique_existing_paths(paths: list[Path]) -> list[Path]:
    """去重并保留存在的可执行文件路径。"""

    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        text = str(path)
        if text in seen or not path.exists():
            continue
        seen.add(text)
        result.append(path)
    return result


def detect_rqalpha_environment() -> dict[str, Any]:
    """检测 RQAlpha import、CLI 和本地源码路径，不要求当前项目虚拟环境安装 RQAlpha。"""

    repo_candidates = [
        PROJECT_ROOT / "repos" / "rqalpha",
        PROJECT_ROOT / "rqalpha",
    ]
    detected_repo = next((path for path in repo_candidates if path.exists()), None)

    python_candidates = []
    env_python = os.environ.get("RQALPHA_PYTHON")
    if env_python:
        python_candidates.append(Path(env_python))
    python_candidates.extend(
        [
            PROJECT_ROOT / "repos" / "rqalpha" / ".venv" / "bin" / "python",
            PROJECT_ROOT / "rqalpha" / ".venv" / "bin" / "python",
            Path(sys.executable),
        ]
    )
    system_python = shutil.which("python")
    if system_python:
        python_candidates.append(Path(system_python))

    import_checks: list[dict[str, Any]] = []
    importable_python: str | None = None
    rqalpha_version = ""
    for python_path in unique_existing_paths(python_candidates):
        cmd = [str(python_path), "-c", "import rqalpha, sys; print(getattr(rqalpha, '__version__', 'unknown'))"]
        result = run_command(cmd, timeout=30)
        import_checks.append(asdict(result))
        if result.returncode == 0:
            importable_python = str(python_path)
            rqalpha_version = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "unknown"
            break

    command_checks: list[dict[str, Any]] = []
    cli_available = False
    cli_command: list[str] = []
    if importable_python:
        result = run_command([importable_python, "-m", "rqalpha", "--help"], timeout=30)
        command_checks.append(asdict(result))
        if result.returncode == 0:
            cli_available = True
            cli_command = [importable_python, "-m", "rqalpha"]

    rqalpha_bin_candidates = []
    env_bin = os.environ.get("RQALPHA_BIN")
    if env_bin:
        rqalpha_bin_candidates.append(Path(env_bin))
    rqalpha_bin_candidates.extend(
        [
            PROJECT_ROOT / "repos" / "rqalpha" / ".venv" / "bin" / "rqalpha",
            PROJECT_ROOT / "rqalpha" / ".venv" / "bin" / "rqalpha",
        ]
    )
    system_rqalpha = shutil.which("rqalpha")
    if system_rqalpha:
        rqalpha_bin_candidates.append(Path(system_rqalpha))

    if not cli_available:
        for bin_path in unique_existing_paths(rqalpha_bin_candidates):
            result = run_command([str(bin_path), "--help"], timeout=30)
            command_checks.append(asdict(result))
            if result.returncode == 0:
                cli_available = True
                cli_command = [str(bin_path)]
                break

    return {
        "rqalpha_repo_path": str(detected_repo) if detected_repo else "",
        "importable": importable_python is not None,
        "importable_python": importable_python or "",
        "rqalpha_version": rqalpha_version,
        "import_checks": import_checks,
        "cli_available": cli_available,
        "cli_command": cli_command,
        "command_checks": command_checks,
    }


def detect_bundle() -> dict[str, Any]:
    """检查 RQAlpha bundle 是否存在且包含股票回测关键文件。"""

    candidates: list[Path] = []
    for key in ("RQALPHA_BUNDLE_PATH", "RQALPHA_DATA_BUNDLE_PATH"):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]).expanduser())
    candidates.append(DEFAULT_BUNDLE_PATH)

    checked: list[dict[str, Any]] = []
    required_files = ["instruments.pk", "stocks.h5"]
    for path in candidates:
        path = path.expanduser()
        exists = path.exists()
        files = sorted(p.name for p in path.iterdir())[:20] if exists and path.is_dir() else []
        missing = [name for name in required_files if not (path / name).exists()]
        ok = exists and path.is_dir() and not missing
        checked.append(
            {
                "path": str(path),
                "exists": exists,
                "is_dir": path.is_dir() if exists else False,
                "missing_required_files": missing,
                "sample_files": files,
                "usable": ok,
            }
        )
        if ok:
            return {
                "exists": True,
                "usable": True,
                "path": str(path),
                "checked": checked,
                "message": "RQAlpha bundle 已存在。",
            }

    return {
        "exists": False,
        "usable": False,
        "path": str(DEFAULT_BUNDLE_PATH),
        "checked": checked,
        "message": "未发现可用的 RQAlpha bundle。",
    }


def try_run_backtest(env: dict[str, Any], bundle: dict[str, Any], selected: list[SelectedStock]) -> dict[str, Any]:
    """在环境完整时尝试运行 RQAlpha；任何失败都写入报告，不伪造结果。"""

    if not selected:
        return {
            "attempted": False,
            "success": False,
            "reason": "本次没有可适配的股票池，未运行回测。",
        }
    if not env.get("importable") or not env.get("cli_available"):
        return {
            "attempted": False,
            "success": False,
            "reason": "RQAlpha import 或命令不可用，未运行回测。",
        }
    if not bundle.get("usable"):
        return {
            "attempted": False,
            "success": False,
            "reason": "RQAlpha 已生成策略和配置，但本地 bundle 未配置，因此暂未实际运行回测。",
        }

    cli_command = env.get("cli_command") or [env["importable_python"], "-m", "rqalpha"]
    command = list(cli_command) + ["run", "--config", str(CONFIG_PATH)]
    result = run_command(command, timeout=180)
    run_info: dict[str, Any] = {
        "attempted": True,
        "success": result.returncode == 0,
        "command_result": asdict(result),
        "result_pickle_path": str(RESULT_PICKLE_PATH),
        "result_csv_path": str(RESULT_CSV_PATH),
        "summary_json_path": str(SUMMARY_JSON_PATH),
    }
    if result.returncode != 0:
        run_info["reason"] = result.error or result.stderr or result.stdout or "RQAlpha 回测命令返回非 0。"
        return run_info

    metrics = extract_result_metrics()
    run_info["metrics"] = metrics
    write_summary_json(metrics)
    run_info["summary_json_created"] = SUMMARY_JSON_PATH.exists()
    if metrics.get("summary"):
        write_result_csv(metrics["summary"])
        run_info["result_csv_created"] = RESULT_CSV_PATH.exists()
    else:
        run_info["result_csv_created"] = False
        run_info["reason"] = "RQAlpha 命令成功，但未能从结果 pickle 中读取 summary 指标。"
    return run_info


def extract_result_metrics() -> dict[str, Any]:
    """读取 RQAlpha 结果 pickle，尽量提取常用绩效指标。"""

    if not RESULT_PICKLE_PATH.exists():
        return {"readable": False, "reason": "未生成 RQAlpha 结果 pickle 文件。"}

    try:
        result = pd.read_pickle(RESULT_PICKLE_PATH)
    except Exception as exc:  # noqa: BLE001 - 结果格式可能因版本变化而不同。
        return {"readable": False, "reason": f"读取结果 pickle 失败：{type(exc).__name__}: {exc}"}

    sys_analyser = result.get("sys_analyser", result) if isinstance(result, dict) else {}
    summary = sys_analyser.get("summary", {}) if isinstance(sys_analyser, dict) else {}
    if not isinstance(summary, dict):
        summary = {}

    wanted = [
        "total_returns",
        "annualized_returns",
        "max_drawdown",
        "sharpe",
        "win_rate",
        "volatility",
        "unit_net_value",
        "excess_returns",
        "excess_annual_returns",
    ]
    compact = {key: normalize_metric_value(summary.get(key)) for key in wanted if key in summary}
    return {
        "readable": bool(compact),
        "summary": compact,
        "available_summary_keys": sorted(str(key) for key in summary.keys()),
        "result_pickle_path": str(RESULT_PICKLE_PATH),
    }


def normalize_metric_value(value: Any) -> Any:
    """把 numpy/pandas 标量转成 JSON 和 CSV 都容易保存的基础类型。"""

    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # noqa: BLE001
            pass
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    return value


def write_result_csv(summary: dict[str, Any]) -> None:
    """成功读取 RQAlpha summary 时，写出简单的指标 CSV。"""

    rows = [{"metric": key, "value": value} for key, value in summary.items()]
    pd.DataFrame(rows).to_csv(RESULT_CSV_PATH, index=False, encoding="utf-8-sig")


def write_summary_json(metrics: dict[str, Any]) -> None:
    """写出 RQAlpha 结果解析摘要；解析失败也如实记录。"""

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "rqalpha_result_pickle",
        "result_pickle_path": str(RESULT_PICKLE_PATH),
        "readable": bool(metrics.get("readable")),
        "summary": metrics.get("summary", {}),
        "available_summary_keys": metrics.get("available_summary_keys", []),
        "reason": metrics.get("reason", ""),
    }
    SUMMARY_JSON_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def format_bool(value: bool) -> str:
    """报告中使用中文布尔值，便于直接阅读。"""

    return "是" if value else "否"


def format_metric(value: Any) -> str:
    """把常用收益率指标转为可读文本，不猜测缺失值。"""

    if value is None or value == "":
        return "未读取到"
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def markdown_escape(value: Any) -> str:
    """避免 Markdown 表格被竖线破坏。"""

    return str(value).replace("|", "\\|").replace("\n", " ")


def write_report(
    selected: list[SelectedStock],
    skipped: list[dict[str, Any]],
    selection_source: str,
    dates: dict[str, Any],
    env: dict[str, Any],
    bundle: dict[str, Any],
    run_info: dict[str, Any],
) -> None:
    """生成 Markdown 报告，明确区分已生成、已检测、是否实际回测。"""

    lines: list[str] = []
    lines.append("# RQAlpha 信号组合回测适配报告")
    lines.append("")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")

    lines.append("## 一、运行状态")
    lines.append("")
    lines.append(f"- RQAlpha 是否可 import：{format_bool(bool(env.get('importable')))}")
    lines.append(f"- RQAlpha 版本：{env.get('rqalpha_version') or '未检测到'}")
    lines.append(f"- RQAlpha 命令是否可用：{format_bool(bool(env.get('cli_available')))}")
    lines.append(f"- RQAlpha 源码路径：{env.get('rqalpha_repo_path') or '未检测到'}")
    lines.append(f"- Bundle 是否存在：{format_bool(bool(bundle.get('usable')))}")
    lines.append(f"- Bundle 路径：{bundle.get('path')}")
    lines.append(f"- 是否实际运行回测：{format_bool(bool(run_info.get('attempted') and run_info.get('success')))}")
    if run_info.get("attempted") and not run_info.get("success"):
        lines.append(f"- 失败原因：{markdown_escape(run_info.get('reason', '未知失败'))}")
    elif not run_info.get("attempted"):
        lines.append(f"- 未运行原因：{markdown_escape(run_info.get('reason', '环境未满足运行条件'))}")
    if not bundle.get("usable"):
        lines.append("- 下一步：可先运行 `python scripts/rqalpha_env_setup.py` 查看 update-bundle 自动尝试结果；也可在 RQAlpha 独立环境中执行 `repos/rqalpha/.venv/bin/python -m rqalpha download-bundle` 下载月度 bundle，或按 RQAlpha 文档配置合法数据源。")
    lines.append("")

    lines.append("## 二、本次回测股票池")
    lines.append("")
    lines.append(f"- 股票池来源：{selection_source}")
    lines.append(f"- 持仓数量上限：{MAX_HOLDINGS}")
    lines.append("")
    lines.append("| stock_code | rqalpha_code | stock_name | professional_score | professional_level | signal_types |")
    lines.append("|---|---|---|---:|---|---|")
    if selected:
        for item in selected:
            lines.append(
                "| "
                + " | ".join(
                    [
                        markdown_escape(item.stock_code),
                        markdown_escape(item.rqalpha_code),
                        markdown_escape(item.stock_name),
                        markdown_escape(item.professional_score),
                        markdown_escape(item.professional_level),
                        markdown_escape(item.signal_types),
                    ]
                )
                + " |"
            )
    else:
        lines.append("| 无 | 无 | 无 | 0 | 无 | 无可适配股票 |")
    lines.append("")
    if skipped:
        lines.append("跳过说明：")
        for item in skipped[:20]:
            lines.append(f"- {item.get('stock_code')} {item.get('stock_name')}：{item.get('reason')}")
        if len(skipped) > 20:
            lines.append(f"- 其余 {len(skipped) - 20} 只跳过股票已记录在状态 JSON 中。")
        lines.append("")

    lines.append("## 三、回测配置")
    lines.append("")
    lines.append(f"- start_date：{dates['start_date']}")
    lines.append(f"- end_date：{dates['end_date']}")
    lines.append(f"- 初始资金：{INITIAL_CAPITAL}")
    lines.append(f"- 调仓频率：每 {REBALANCE_DAYS} 个交易日")
    lines.append(f"- 持仓数量：{len(selected)}")
    lines.append(f"- benchmark：{BENCHMARK}")
    lines.append(f"- 策略文件：`{STRATEGY_PATH.relative_to(PROJECT_ROOT)}`")
    lines.append(f"- 配置文件：`{CONFIG_PATH.relative_to(PROJECT_ROOT)}`")
    lines.append("")

    lines.append("## 四、回测结果")
    lines.append("")
    metrics = run_info.get("metrics", {})
    summary = metrics.get("summary", {}) if isinstance(metrics, dict) else {}
    if run_info.get("attempted") and run_info.get("success") and summary:
        lines.append(f"- 总收益：{format_metric(summary.get('total_returns'))}")
        lines.append(f"- 年化收益：{format_metric(summary.get('annualized_returns'))}")
        lines.append(f"- 最大回撤：{format_metric(summary.get('max_drawdown'))}")
        lines.append(f"- 夏普比率：{format_metric(summary.get('sharpe'))}")
        lines.append(f"- 胜率：{format_metric(summary.get('win_rate'))}")
        lines.append(f"- 结果 pickle：`{RESULT_PICKLE_PATH.relative_to(PROJECT_ROOT)}`")
        if RESULT_CSV_PATH.exists():
            lines.append(f"- 结果 CSV：`{RESULT_CSV_PATH.relative_to(PROJECT_ROOT)}`")
        if SUMMARY_JSON_PATH.exists():
            lines.append(f"- 结果 summary JSON：`{SUMMARY_JSON_PATH.relative_to(PROJECT_ROOT)}`")
    elif run_info.get("attempted") and run_info.get("success"):
        lines.append("- RQAlpha 命令已成功返回，但未能读取标准 summary 指标。")
        lines.append(f"- 结果文件路径：`{RESULT_PICKLE_PATH.relative_to(PROJECT_ROOT)}`")
        if SUMMARY_JSON_PATH.exists():
            lines.append(f"- 解析状态 JSON：`{SUMMARY_JSON_PATH.relative_to(PROJECT_ROOT)}`")
    else:
        lines.append("- 暂未生成真实 RQAlpha 回测结果。")
        lines.append(f"- 原因：{markdown_escape(run_info.get('reason', '环境未满足运行条件'))}")
    lines.append("")

    lines.append("## 五、限制说明")
    lines.append("")
    lines.append("- 这只是本地历史回测。")
    lines.append("- 不构成投资建议。")
    lines.append("- 不做自动交易。")
    lines.append("- 不做实盘下单。")
    lines.append("- 不调用真实账户，不连接券商交易接口，不接 Telegram。")
    lines.append("- 第一版没有考虑交易冲击成本、涨跌停、停牌、真实滑点、盘口成交约束等全部细节。")
    lines.append("- 第一版不依赖 rqdatac；如果本地缺少 RQAlpha bundle，不会伪造回测结果。")
    lines.append("")

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def write_status(
    selected: list[SelectedStock],
    skipped: list[dict[str, Any]],
    selection_source: str,
    dates: dict[str, Any],
    env: dict[str, Any],
    bundle: dict[str, Any],
    run_info: dict[str, Any],
) -> None:
    """写出机器可读状态，方便后续日报或调试接入。"""

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
            "telegram": False,
        },
        "inputs": {
            "signals_csv": str(SIGNALS_CSV),
            "full_market_cache_csv": str(FULL_MARKET_CACHE_CSV),
        },
        "outputs": {
            "config": str(CONFIG_PATH),
            "strategy": str(STRATEGY_PATH),
            "report": str(REPORT_PATH),
            "result_pickle": str(RESULT_PICKLE_PATH),
            "result_csv": str(RESULT_CSV_PATH),
            "summary_json": str(SUMMARY_JSON_PATH),
            "status": str(STATUS_PATH),
        },
        "selection_source": selection_source,
        "selected": [asdict(item) for item in selected],
        "skipped": skipped,
        "dates": dates,
        "environment": env,
        "bundle": bundle,
        "run": run_info,
    }
    STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    """主入口：生成策略/配置/报告，并在环境完整时尝试真实 RQAlpha 回测。"""

    ensure_output_dir()
    cleanup_result_outputs()
    selected: list[SelectedStock] = []
    skipped: list[dict[str, Any]] = []
    selection_source = ""
    dates: dict[str, Any] = {}
    env: dict[str, Any] = {}
    bundle: dict[str, Any] = {}
    run_info: dict[str, Any] = {}

    try:
        selected, skipped, selection_source = select_signal_pool()
        dates = derive_backtest_dates(selected)
        env = detect_rqalpha_environment()
        bundle = detect_bundle()

        # 即使 bundle 不存在，也先生成策略和配置，方便用户检查和后续补齐数据源。
        write_strategy(selected)
        write_config(dates, Path(bundle.get("path") or DEFAULT_BUNDLE_PATH))

        run_info = try_run_backtest(env, bundle, selected)
        write_report(selected, skipped, selection_source, dates, env, bundle, run_info)
        write_status(selected, skipped, selection_source, dates, env, bundle, run_info)
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，保证失败也有报告和状态文件。
        run_info = {
            "attempted": False,
            "success": False,
            "reason": f"适配器执行失败：{type(exc).__name__}: {exc}",
        }
        if not dates:
            dates = {
                "start_date": "",
                "end_date": "",
                "cache_min_date": "",
                "cache_max_date": "",
                "selected_cache_min_date": "",
                "selected_cache_max_date": "",
                "date_source": "",
            }
        if not env:
            env = detect_rqalpha_environment()
        if not bundle:
            bundle = detect_bundle()
        write_report(selected, skipped, selection_source or "未完成股票池选择", dates, env, bundle, run_info)
        write_status(selected, skipped, selection_source or "未完成股票池选择", dates, env, bundle, run_info)
        print(run_info["reason"], file=sys.stderr)
        return 1

    print(f"RQAlpha 适配报告已生成：{REPORT_PATH}")
    print(f"RQAlpha 状态文件已生成：{STATUS_PATH}")
    if run_info.get("attempted") and run_info.get("success"):
        print("RQAlpha 回测已成功运行。")
    else:
        print(run_info.get("reason", "RQAlpha 回测未运行。"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
