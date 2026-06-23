"""Sequoia-X 安全日报 runner。

本脚本位于 a-share-lab 根目录，作为 Sequoia-X 的外层安全封装：
1. 尝试同步最新日 K 快照；
2. 同步失败时不退出，降级使用本地 SQLite 历史数据；
3. 运行可离线使用的 Sequoia-X 策略；
4. 始终输出 outputs/sequoia_result.md 和 outputs/sequoia_result.csv。

注意：本脚本不调用 FeishuNotifier，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime
from multiprocessing import Queue, get_context
from pathlib import Path
from queue import Empty
from types import MethodType
from typing import Any

import pandas as pd
from dotenv import load_dotenv


# 固定项目路径，避免从不同目录执行时相对路径漂移。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEQUOIA_ROOT = PROJECT_ROOT / "Sequoia-X"
OUTPUT_DIR = PROJECT_ROOT / "outputs"

if str(SEQUOIA_ROOT) not in sys.path:
    sys.path.insert(0, str(SEQUOIA_ROOT))


from sequoia_x.core.config import Settings, get_settings  # noqa: E402
from sequoia_x.core.logger import get_logger  # noqa: E402
from sequoia_x.data.engine import DataEngine  # noqa: E402
from sequoia_x.strategy.base import BaseStrategy  # noqa: E402
from sequoia_x.strategy.high_tight_flag import HighTightFlagStrategy  # noqa: E402
from sequoia_x.strategy.limit_up_shakeout import LimitUpShakeoutStrategy  # noqa: E402
from sequoia_x.strategy.ma_volume import MaVolumeStrategy  # noqa: E402
from sequoia_x.strategy.private_placement import PrivatePlacementStrategy  # noqa: E402
from sequoia_x.strategy.rps_breakout import RpsBreakoutStrategy  # noqa: E402
from sequoia_x.strategy.turtle_trade import TurtleTradeStrategy  # noqa: E402
from sequoia_x.strategy.uptrend_limit_down import UptrendLimitDownStrategy  # noqa: E402
from stock_basic_cache import load_stock_basic_map  # noqa: E402
from strategy_explanations import explanation_for, load_strategy_explanations  # noqa: E402


logger = get_logger(__name__)


# 网络错误关键词用于将异常转成可读的降级原因。
NETWORK_ERROR_KEYWORDS = (
    "timed out",
    "timeout",
    "接收数据异常",
    "网络",
    "connection",
    "connection reset",
    "remote end closed",
    "read timed out",
    "ssl",
    "baostock",
)


@dataclass
class StrategyResult:
    """保存单个策略运行结果。"""

    name: str
    status: str
    symbols: list[str] = field(default_factory=list)
    reason: str = ""
    risk_note: str = ""
    may_use_network: bool = False


@dataclass
class DatabaseSummary:
    """保存 Sequoia-X 本地数据库摘要。"""

    db_path: str
    row_count: int = 0
    symbol_count: int = 0
    min_date: str = ""
    max_date: str = ""
    error: str = ""


def _abs_db_path(settings: Settings) -> Path:
    """把 Sequoia-X 的相对数据库路径转换成绝对路径。"""
    db_path = Path(settings.db_path)
    if db_path.is_absolute():
        return db_path
    return SEQUOIA_ROOT / db_path


def _load_settings() -> Settings:
    """加载 Sequoia-X 配置；缺少飞书 Webhook 时使用占位值保证离线报告可运行。"""
    load_dotenv(SEQUOIA_ROOT / ".env")
    os.environ.setdefault("FEISHU_WEBHOOK_URL", "https://example.com/sequoia-report-disabled")
    old_cwd = Path.cwd()
    try:
        # Sequoia-X 默认 db_path 是相对路径，初始化时需要在 Sequoia-X 根目录下执行。
        os.chdir(SEQUOIA_ROOT)
        return get_settings()
    finally:
        os.chdir(old_cwd)


def _looks_like_network_error(error: BaseException | str) -> bool:
    """判断异常文本是否像网络问题。"""
    text = str(error).lower()
    return any(keyword in text for keyword in NETWORK_ERROR_KEYWORDS)


def _sync_worker(settings_payload: dict[str, Any], queue: Queue) -> None:
    """在独立子进程里同步最新快照，避免主进程被 baostock 长时间卡住。"""
    try:
        os.chdir(SEQUOIA_ROOT)
        settings = Settings(**settings_payload)
        engine = DataEngine(settings)
        count = engine.sync_today_bulk()
        queue.put({"ok": True, "count": count, "error": ""})
    except Exception as exc:  # noqa: BLE001
        queue.put({"ok": False, "count": 0, "error": repr(exc)})


def _try_sync_today(settings: Settings, timeout_seconds: int, offline: bool) -> dict[str, Any]:
    """尝试同步今日数据；失败时返回降级信息，不抛出异常。"""
    if offline:
        return {
            "status": "skipped",
            "count": 0,
            "updated": False,
            "reason": "用户指定 --offline，跳过最新快照同步。",
            "network_failed": True,
        }

    ctx = get_context("spawn")
    queue: Queue = ctx.Queue()
    settings_payload = {
        "db_path": settings.db_path,
        "start_date": settings.start_date,
        "feishu_webhook_url": settings.feishu_webhook_url,
        "strategy_webhooks": settings.strategy_webhooks,
    }
    process = ctx.Process(target=_sync_worker, args=(settings_payload, queue))
    process.start()
    process.join(timeout_seconds)

    if process.is_alive():
        process.terminate()
        process.join(10)
        return {
            "status": "timeout",
            "count": 0,
            "updated": False,
            "reason": f"拉取最新快照超过 {timeout_seconds} 秒，已降级使用本地数据库。",
            "network_failed": True,
        }

    try:
        result = queue.get(timeout=2)
    except Empty:
        return {
            "status": "failed",
            "count": 0,
            "updated": False,
            "reason": f"同步子进程无返回，退出码：{process.exitcode}",
            "network_failed": True,
        }

    if result.get("ok"):
        count = int(result.get("count", 0))
        return {
            "status": "success",
            "count": count,
            "updated": count > 0,
            "reason": f"最新快照同步完成，写入 {count} 条数据。",
            "network_failed": False,
        }

    error = result.get("error", "未知同步错误")
    return {
        "status": "failed",
        "count": 0,
        "updated": False,
        "reason": error,
        "network_failed": _looks_like_network_error(error),
    }


def _read_db_summary(db_path: Path) -> DatabaseSummary:
    """读取本地 SQLite 摘要，作为报告的数据来源说明。"""
    summary = DatabaseSummary(db_path=str(db_path))
    try:
        db_uri = f"file:{db_path.resolve()}?mode=ro"
        with sqlite3.connect(db_uri, uri=True, timeout=30) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(DISTINCT symbol),
                    COALESCE(MIN(date), ''),
                    COALESCE(MAX(date), '')
                FROM stock_daily
                """
            ).fetchone()
        if row:
            summary.row_count = int(row[0] or 0)
            summary.symbol_count = int(row[1] or 0)
            summary.min_date = str(row[2] or "")
            summary.max_date = str(row[3] or "")
    except Exception as exc:  # noqa: BLE001
        summary.error = repr(exc)
    return summary


def _patch_engine_readonly(engine: DataEngine) -> None:
    """只在当前脚本中替换 DataEngine 的读取方法，不修改 Sequoia-X 源码。"""

    def safe_get_ohlcv(self: DataEngine, symbol: str) -> pd.DataFrame:
        """用只读连接读取 K 线，避免误写数据库。"""
        db_path = Path(self.db_path)
        if not db_path.is_absolute():
            db_path = SEQUOIA_ROOT / db_path
        db_uri = f"file:{db_path.resolve()}?mode=ro"
        with sqlite3.connect(db_uri, uri=True, timeout=30) as conn:
            return pd.read_sql(
                "SELECT * FROM stock_daily WHERE symbol = ? ORDER BY date",
                conn,
                params=(symbol,),
            )

    def safe_get_local_symbols(self: DataEngine) -> list[str]:
        """用只读连接读取本地股票列表。"""
        db_path = Path(self.db_path)
        if not db_path.is_absolute():
            db_path = SEQUOIA_ROOT / db_path
        db_uri = f"file:{db_path.resolve()}?mode=ro"
        with sqlite3.connect(db_uri, uri=True, timeout=30) as conn:
            rows = conn.execute("SELECT DISTINCT symbol FROM stock_daily").fetchall()
        return [row[0] for row in rows]

    engine.get_ohlcv = MethodType(safe_get_ohlcv, engine)
    engine.get_local_symbols = MethodType(safe_get_local_symbols, engine)


def _build_engine(settings: Settings) -> DataEngine:
    """初始化 Sequoia-X DataEngine，并给读取路径加安全补丁。"""
    old_cwd = Path.cwd()
    try:
        os.chdir(SEQUOIA_ROOT)
        engine = DataEngine(settings)
    finally:
        os.chdir(old_cwd)
    # 部分策略会直接使用 engine.db_path 连接 SQLite，这里转成绝对路径，避免根目录运行时报错。
    engine.db_path = str(_abs_db_path(settings))
    _patch_engine_readonly(engine)
    return engine


def _build_strategies(engine: DataEngine, settings: Settings) -> list[tuple[BaseStrategy, bool]]:
    """构造 Sequoia-X 策略列表；布尔值代表该策略运行时是否可能访问外网。"""
    return [
        (MaVolumeStrategy(engine=engine, settings=settings), False),
        (TurtleTradeStrategy(engine=engine, settings=settings), True),
        (HighTightFlagStrategy(engine=engine, settings=settings), False),
        (LimitUpShakeoutStrategy(engine=engine, settings=settings), False),
        (UptrendLimitDownStrategy(engine=engine, settings=settings), False),
        (RpsBreakoutStrategy(engine=engine, settings=settings), False),
        (PrivatePlacementStrategy(engine=engine, settings=settings), True),
    ]


def _run_strategies(
    engine: DataEngine,
    settings: Settings,
    network_failed: bool,
) -> list[StrategyResult]:
    """运行策略；网络失败后跳过可能继续访问外网的策略。"""
    results: list[StrategyResult] = []
    for strategy, may_use_network in _build_strategies(engine, settings):
        name = type(strategy).__name__
        if network_failed and may_use_network:
            results.append(
                StrategyResult(
                    name=name,
                    status="skipped",
                    reason="前置快照同步出现网络失败，跳过可能继续访问外网的策略。",
                    risk_note="需人工确认该策略是否因跳过而遗漏候选股。",
                    may_use_network=may_use_network,
                )
            )
            continue

        try:
            symbols = strategy.run()
        except Exception as exc:  # noqa: BLE001
            results.append(
                StrategyResult(
                    name=name,
                    status="failed",
                    reason=repr(exc),
                    risk_note="策略执行异常，需人工查看异常和数据完整性。",
                    may_use_network=may_use_network,
                )
            )
            continue

        if symbols:
            results.append(
                StrategyResult(
                    name=name,
                    status="selected",
                    symbols=symbols,
                    reason=f"策略执行成功，选出 {len(symbols)} 只股票。",
                    risk_note="仅作为研究信号，不构成交易建议。",
                    may_use_network=may_use_network,
                )
            )
        else:
            results.append(
                StrategyResult(
                    name=name,
                    status="empty",
                    reason="策略执行成功，但当前数据日期没有满足条件的股票。",
                    risk_note="需确认数据日期是否为目标复盘日。",
                    may_use_network=may_use_network,
                )
            )
    return results


def _scan_previous_outputs() -> list[StrategyResult]:
    """当策略完全无法运行时，扫描历史输出文件作为兜底线索。"""
    candidates = [
        PROJECT_ROOT / "outputs" / "sequoia_result.csv",
        SEQUOIA_ROOT / "outputs" / "sequoia_result.csv",
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                grouped: dict[str, list[str]] = {}
                for row in reader:
                    code = row.get("stock_code") or row.get("股票代码") or ""
                    strategy = row.get("strategy") or row.get("策略") or "UnknownStrategy"
                    if code:
                        grouped.setdefault(strategy, []).append(code)
                if grouped:
                    return [
                        StrategyResult(
                            name=strategy,
                            status="fallback",
                            symbols=sorted(set(symbols)),
                            reason=f"策略运行失败后，从历史输出文件 {path} 找到结果。",
                            risk_note="这是历史结果，必须人工核实日期和有效性。",
                        )
                        for strategy, symbols in grouped.items()
                    ]
        except Exception:
            continue
    return []


def _flatten_rows(
    results: list[StrategyResult],
    stock_basic: dict[str, dict[str, str]],
    explanations: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    """把策略结果展开成 CSV 行。"""
    rows: list[dict[str, str]] = []
    for result in results:
        explanation = explanation_for(result.name, explanations)
        indicators = explanation.get("measured_indicators", [])
        indicators_text = "；".join(indicators) if isinstance(indicators, list) else str(indicators)
        if result.symbols:
            for code in result.symbols:
                basic = stock_basic.get(code, {})
                rows.append(
                    {
                        "stock_code": code,
                        "stock_name": basic.get("stock_name") or code,
                        "industry": basic.get("industry") or "待补充",
                        "sector": basic.get("sector") or "待人工确认",
                        "concept": basic.get("concept") or "待人工补充",
                        "basic_source": basic.get("source") or "未知",
                        "basic_updated_at": basic.get("updated_at") or "",
                        "strategy": result.name,
                        "strategy_chinese_name": str(explanation.get("chinese_name", result.name)),
                        "strategy_meaning": str(explanation.get("meaning", "")),
                        "measured_indicators": indicators_text,
                        "signal_interpretation": str(explanation.get("signal_interpretation", "")),
                        "false_signal_risk": str(explanation.get("false_signal_risk", "")),
                        "reason": result.reason,
                        "risk_note": f"{result.risk_note} {explanation.get('risk_note', '')}".strip(),
                    }
                )
        else:
            explanation = explanation_for(result.name, explanations)
            rows.append(
                {
                    "stock_code": "",
                    "stock_name": "",
                    "industry": "",
                    "sector": "",
                    "concept": "",
                    "basic_source": "",
                    "basic_updated_at": "",
                    "strategy": result.name,
                    "strategy_chinese_name": str(explanation.get("chinese_name", result.name)),
                    "strategy_meaning": str(explanation.get("meaning", "")),
                    "measured_indicators": "；".join(explanation.get("measured_indicators", [])),
                    "signal_interpretation": str(explanation.get("signal_interpretation", "")),
                    "false_signal_risk": str(explanation.get("false_signal_risk", "")),
                    "reason": result.reason,
                    "risk_note": result.risk_note or str(explanation.get("risk_note", "无选股结果或策略被跳过。")),
                }
            )
    return rows


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """写出标准 CSV，供 Hermes 和后续报告链路读取。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "stock_code",
                "stock_name",
                "industry",
                "sector",
                "concept",
                "basic_source",
                "basic_updated_at",
                "strategy",
                "strategy_chinese_name",
                "strategy_meaning",
                "measured_indicators",
                "signal_interpretation",
                "false_signal_risk",
                "reason",
                "risk_note",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def _write_markdown(
    path: Path,
    run_time: str,
    db_summary: DatabaseSummary,
    sync_info: dict[str, Any],
    results: list[StrategyResult],
    rows: list[dict[str, str]],
    basic_note: str,
    explanations: dict[str, dict[str, Any]],
) -> None:
    """写出 Markdown 结果摘要。"""
    selected_count = sum(len(result.symbols) for result in results)
    used_strategies = [r.name for r in results if r.status not in {"skipped"}]

    lines = [
        "# Sequoia-X A股安全选股结果",
        "",
        "## 运行信息",
        "",
        f"- 运行时间：{run_time}",
        f"- 数据来源：Sequoia-X SQLite 数据库 `{db_summary.db_path}`",
        f"- 数据日期：{db_summary.max_date or '未知'}",
        f"- 数据范围：{db_summary.min_date or '未知'} 到 {db_summary.max_date or '未知'}",
        f"- 本地记录数：{db_summary.row_count}",
        f"- 本地股票数：{db_summary.symbol_count}",
        f"- 是否成功更新最新快照：{'是' if sync_info.get('updated') else '否'}",
        f"- 快照同步状态：{sync_info.get('status')}",
        f"- 快照同步说明：{sync_info.get('reason')}",
        f"- 股票基础信息说明：{basic_note}",
        f"- 使用的策略：{', '.join(used_strategies) if used_strategies else '无'}",
        f"- 选股结果摘要：共 {selected_count} 条策略命中记录",
        "",
    ]

    if db_summary.error:
        lines.extend(["## 数据库读取异常", "", f"- {db_summary.error}", ""])

    lines.extend(["## Sequoia-X 策略解释", ""])
    for result in results:
        explanation = explanation_for(result.name, explanations)
        indicators = explanation.get("measured_indicators", [])
        indicators_text = "、".join(indicators) if isinstance(indicators, list) else str(indicators)
        lines.extend(
            [
                f"### {explanation.get('chinese_name', result.name)}（{result.name}）",
                "",
                f"- 策略是什么意思：{explanation.get('meaning')}",
                f"- 测量什么指标：{indicators_text}",
                f"- 命中信号说明：{explanation.get('signal_interpretation')}",
                f"- 适用市场环境：{explanation.get('suitable_market_environment')}",
                f"- 误判风险：{explanation.get('false_signal_risk')}",
                f"- 风险提示：{explanation.get('risk_note')}",
                "",
            ]
        )

    lines.extend(["## 策略运行状态", ""])
    for result in results:
        explanation = explanation_for(result.name, explanations)
        lines.extend(
            [
                f"### {explanation.get('chinese_name', result.name)}（{result.name}）",
                "",
                f"- 状态：{result.status}",
                f"- 失败/跳过原因：{result.reason}",
                f"- 风险备注：{result.risk_note or '仅作为研究信号，不构成交易建议。'}",
                f"- 是否可能访问外网：{'是' if result.may_use_network else '否'}",
            ]
        )
        if result.symbols:
            lines.append("- 选股结果：")
            for code in result.symbols:
                basic = next((row for row in rows if row.get("stock_code") == code and row.get("strategy") == result.name), {})
                lines.append(
                    f"  - {basic.get('stock_name', code)}（{code}）："
                    f"行业={basic.get('industry', '待补充')}；"
                    f"板块={basic.get('sector', '待确认')}；"
                    f"概念={basic.get('concept', '待人工补充')}"
                )
        else:
            lines.append("- 选股结果：无")
        lines.append("")

    lines.extend(["## 选股结果明细", ""])
    stock_rows = [row for row in rows if row.get("stock_code")]
    if stock_rows:
        for row in stock_rows:
            lines.extend(
                [
                    f"### {row['stock_name']}（{row['stock_code']}）",
                    "",
                    f"- 行业：{row['industry']}",
                    f"- 板块：{row['sector']}",
                    f"- 概念：{row['concept']}",
                    f"- 基础信息来源：{row.get('basic_source', '未知')}",
                    f"- 基础信息更新时间：{row.get('basic_updated_at', '')}",
                    f"- 命中策略：{row['strategy_chinese_name']}（{row['strategy']}）",
                    f"- 为什么被选中：{row['reason']}",
                    f"- 策略信号说明：{row['signal_interpretation']}",
                    f"- 误判风险：{row['false_signal_risk']}",
                    f"- 风险点：{row['risk_note']}",
                    "",
                ]
            )
    else:
        lines.extend(["- 本次没有股票入选。", ""])

    if selected_count == 0:
        lines.extend(
            [
                "## 无选股结果说明",
                "",
                "- 当前可用数据日期下，策略条件可能没有被触发。",
                "- 如果快照同步失败，本报告基于本地最近可用历史数据生成。",
                "- 如果策略全部失败，请检查 Sequoia-X 数据库、依赖环境和网络状态。",
                "",
            ]
        )

    lines.extend(
        [
            "## 需要人工核实的信息",
            "",
            f"- 核实 `{db_summary.max_date or '未知'}` 是否为目标复盘交易日。",
            "- 核实快照同步失败时是否需要稍后重试或切换网络。",
            "- 核实 stock_name、industry、sector、concept 等基础信息，网络失败时可能来自缓存或待人工补充。",
            "- 本报告仅用于研究复盘和量化选股观察，不做自动交易，不做实盘下单。",
            "",
        ]
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="安全运行 Sequoia-X 并输出日报输入文件")
    parser.add_argument("--offline", action="store_true", help="跳过快照同步，直接使用本地数据库")
    parser.add_argument("--sync-timeout", type=int, default=300, help="快照同步最长等待秒数")
    return parser.parse_args()


def main() -> int:
    """主入口。"""
    args = parse_args()
    run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    settings = _load_settings()
    sync_info = _try_sync_today(settings, args.sync_timeout, args.offline)

    db_path = _abs_db_path(settings)
    db_summary = _read_db_summary(db_path)
    engine = _build_engine(settings)
    network_failed = bool(sync_info.get("network_failed") or sync_info.get("status") != "success")

    results = _run_strategies(engine, settings, network_failed=network_failed)
    if all(result.status in {"failed", "skipped"} for result in results):
        fallback_results = _scan_previous_outputs()
        if fallback_results:
            results = fallback_results

    explanations = load_strategy_explanations()
    selected_symbols = sorted({code for result in results for code in result.symbols})
    stock_basic, basic_note = load_stock_basic_map(selected_symbols, allow_network=not network_failed)
    rows = _flatten_rows(results, stock_basic, explanations)

    md_path = OUTPUT_DIR / "sequoia_result.md"
    csv_path = OUTPUT_DIR / "sequoia_result.csv"
    enriched_md_path = OUTPUT_DIR / "sequoia_result_enriched.md"
    enriched_csv_path = OUTPUT_DIR / "sequoia_result_enriched.csv"
    _write_markdown(md_path, run_time, db_summary, sync_info, results, rows, basic_note, explanations)
    _write_markdown(enriched_md_path, run_time, db_summary, sync_info, results, rows, basic_note, explanations)
    _write_csv(csv_path, rows)
    _write_csv(enriched_csv_path, rows)

    logger.info(f"Sequoia-X Markdown 结果已生成：{md_path}")
    logger.info(f"Sequoia-X CSV 结果已生成：{csv_path}")
    logger.info(f"Sequoia-X 增强 Markdown 结果已生成：{enriched_md_path}")
    logger.info(f"Sequoia-X 增强 CSV 结果已生成：{enriched_csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
