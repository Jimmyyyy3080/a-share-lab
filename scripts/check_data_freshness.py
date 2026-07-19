"""检查 Sequoia-X SQLite 数据库结构和行情数据新鲜度。

本脚本只读取数据库并写出检查报告，不修改 Sequoia-X 核心代码，不做交易。

输出：
- outputs/database_inspection.md
- outputs/data_freshness.json
- outputs/data_freshness.md
"""

from __future__ import annotations

import json
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qq_bot.daily_coverage import build_daily_coverage_summary

DB_PATH = PROJECT_ROOT / "Sequoia-X" / "data" / "sequoia_v2.db"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
DATABASE_INSPECTION_MD = OUTPUT_DIR / "database_inspection.md"
DATA_FRESHNESS_JSON = OUTPUT_DIR / "data_freshness.json"
DATA_FRESHNESS_MD = OUTPUT_DIR / "data_freshness.md"
FULL_MARKET_CACHE = OUTPUT_DIR / "full_market_recent_price_cache.csv"
MARKET_SYNC_STATUS = OUTPUT_DIR / "market_sync_status.json"

# 数据库覆盖率阈值：最新日期如果只有少量股票，不视为数据库全市场有效交易日。
MIN_COVERAGE_RATIO = 0.80
MIN_ABSOLUTE_STOCK_COUNT = 3000
# 独立全市场缓存使用更严格的日常有效覆盖标准：4500 只或当前股票池 85%。
CACHE_MIN_COVERAGE_RATIO = 0.85
CACHE_MIN_ABSOLUTE_STOCK_COUNT = 4500
STALE_DAY_LIMIT = 5


@dataclass
class TableInfo:
    """保存 SQLite 单表结构。"""

    name: str
    columns: list[str]


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """使用只读模式连接 SQLite，避免误写数据库。"""
    db_uri = f"file:{db_path.resolve()}?mode=ro"
    return sqlite3.connect(db_uri, uri=True, timeout=30)


def list_tables(conn: sqlite3.Connection) -> list[str]:
    """列出数据库中所有表。"""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    return [str(row[0]) for row in rows]


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """读取指定表字段名。"""
    rows = conn.execute(f"PRAGMA table_info({quote_identifier(table)})").fetchall()
    return [str(row[1]) for row in rows]


def quote_identifier(name: str) -> str:
    """安全引用 SQLite 标识符。"""
    return '"' + name.replace('"', '""') + '"'


def find_column(columns: list[str], candidates: list[str]) -> str:
    """按候选名自动识别字段。"""
    lower_map = {col.lower(): col for col in columns}
    for candidate in candidates:
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    return ""


def score_price_table(columns: list[str]) -> int:
    """根据字段命中情况判断哪张表最像日线行情表。"""
    groups = [
        ["symbol", "stock_code", "code", "ts_code"],
        ["date", "trade_date", "datetime", "day"],
        ["open"],
        ["high"],
        ["low"],
        ["close", "收盘"],
        ["volume", "vol"],
    ]
    return sum(1 for group in groups if find_column(columns, group))


def detect_price_table(tables: list[TableInfo]) -> tuple[str, dict[str, str]]:
    """自动识别最可能的日线行情表和关键字段。"""
    candidates = []
    for table in tables:
        if table.name.startswith("sqlite_"):
            continue
        candidates.append((score_price_table(table.columns), table))
    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates or candidates[0][0] < 4:
        return "", {}

    table = candidates[0][1]
    columns = table.columns
    detected = {
        "symbol": find_column(columns, ["symbol", "stock_code", "code", "ts_code"]),
        "date": find_column(columns, ["date", "trade_date", "datetime", "day"]),
        "close": find_column(columns, ["close", "收盘"]),
        "volume": find_column(columns, ["volume", "vol", "成交量"]),
        "open": find_column(columns, ["open", "开盘"]),
        "high": find_column(columns, ["high", "最高"]),
        "low": find_column(columns, ["low", "最低"]),
    }
    return table.name, detected


def read_date_coverage(conn: sqlite3.Connection, table: str, symbol_col: str, date_col: str) -> list[dict[str, Any]]:
    """读取每个交易日覆盖的股票数量。"""
    sql = (
        f"SELECT {quote_identifier(date_col)} AS d, "
        f"COUNT(DISTINCT {quote_identifier(symbol_col)}) AS n "
        f"FROM {quote_identifier(table)} "
        f"WHERE {quote_identifier(date_col)} IS NOT NULL "
        f"GROUP BY {quote_identifier(date_col)} "
        f"ORDER BY {quote_identifier(date_col)} DESC"
    )
    rows = conn.execute(sql).fetchall()
    return [{"date": str(row[0]), "stock_count": int(row[1] or 0)} for row in rows]


def table_summary(conn: sqlite3.Connection, table: str, symbol_col: str, date_col: str) -> dict[str, Any]:
    """读取日线表基础摘要。"""
    sql = (
        f"SELECT COUNT(*), COUNT(DISTINCT {quote_identifier(symbol_col)}), "
        f"MIN({quote_identifier(date_col)}), MAX({quote_identifier(date_col)}) "
        f"FROM {quote_identifier(table)}"
    )
    row = conn.execute(sql).fetchone()
    return {
        "row_count": int(row[0] or 0),
        "stock_count": int(row[1] or 0),
        "earliest_trade_date": str(row[2] or ""),
        "max_calendar_trade_date": str(row[3] or ""),
    }


def choose_effective_latest_date(coverage: list[dict[str, Any]], total_stock_count: int) -> dict[str, Any]:
    """选择覆盖率足够的最新有效交易日。"""
    if not coverage:
        return {"date": "", "stock_count": 0, "coverage_ratio": 0.0}
    max_coverage = max(item["stock_count"] for item in coverage)
    base_count = max(total_stock_count, max_coverage, 1)
    threshold = min(max(int(max_coverage * MIN_COVERAGE_RATIO), MIN_ABSOLUTE_STOCK_COUNT), max_coverage)
    for item in coverage:
        if item["stock_count"] >= threshold:
            return {
                "date": item["date"],
                "stock_count": item["stock_count"],
                "coverage_ratio": round(item["stock_count"] / base_count, 6),
                "coverage_threshold": threshold,
                "max_coverage": max_coverage,
            }
    item = coverage[0]
    return {
        "date": item["date"],
        "stock_count": item["stock_count"],
        "coverage_ratio": round(item["stock_count"] / base_count, 6),
        "coverage_threshold": threshold,
        "max_coverage": max_coverage,
    }


def cache_effective_threshold(total_stock_count: int) -> int:
    """独立全市场缓存最新有效日期阈值：4500 只或股票池 85%，满足其一即可。"""

    if total_stock_count <= 0:
        return CACHE_MIN_ABSOLUTE_STOCK_COUNT
    return int(min(CACHE_MIN_ABSOLUTE_STOCK_COUNT, max(1, total_stock_count * CACHE_MIN_COVERAGE_RATIO)))


def choose_cache_effective_latest_date(coverage: list[dict[str, Any]], total_stock_count: int) -> dict[str, Any]:
    """选择独立缓存中覆盖率足够的最新有效全市场日期。"""

    if not coverage:
        return {
            "date": "",
            "stock_count": 0,
            "coverage_ratio": 0.0,
            "coverage_threshold": cache_effective_threshold(total_stock_count),
            "max_coverage": 0,
        }
    base_count = max(total_stock_count, 1)
    threshold = cache_effective_threshold(base_count)
    max_coverage = max(item["stock_count"] for item in coverage)
    for item in coverage:
        if item["stock_count"] >= threshold:
            return {
                "date": item["date"],
                "stock_count": item["stock_count"],
                "coverage_ratio": round(item["stock_count"] / base_count, 6),
                "coverage_threshold": threshold,
                "max_coverage": max_coverage,
            }
    item = coverage[0]
    return {
        "date": "",
        "stock_count": 0,
        "coverage_ratio": 0.0,
        "coverage_threshold": threshold,
        "max_coverage": max_coverage,
        "latest_calendar_date": item["date"],
        "latest_calendar_date_stock_count": item["stock_count"],
    }


def read_full_market_cache_coverage(
    cache_path: Path,
    *,
    sync_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """读取独立全市场缓存覆盖情况。"""
    empty_trade_day_stats = {
        "median_trade_days": 0,
        "min_trade_days": 0,
        "max_trade_days": 0,
        "stocks_with_120_days_count": 0,
        "stocks_with_200_days_count": 0,
    }
    if not cache_path.exists():
        return {
            "exists": False,
            "path": str(cache_path),
            "row_count": 0,
            "stock_count": 0,
            "latest_calendar_date": "",
            "latest_calendar_date_stock_count": 0,
            "latest_trade_date": "",
            "latest_trade_date_stock_count": 0,
            "coverage_ratio": 0.0,
            "coverage_threshold": cache_effective_threshold(0),
            "recent_10_date_coverage": [],
            "is_fresh": False,
            "stale_days": None,
            "error": "",
            **empty_trade_day_stats,
        }
    try:
        import pandas as pd

        df = pd.read_csv(cache_path, dtype={"stock_code": str})
        required = {"stock_code", "date"}
        missing = required - set(df.columns)
        if missing:
            raise RuntimeError(f"缓存缺少字段：{sorted(missing)}")
        df = df.dropna(subset=["stock_code", "date"])
        df["stock_code"] = df["stock_code"].astype(str).str.zfill(6)
        coverage_df = (
            df.groupby("date")["stock_code"]
            .nunique()
            .reset_index(name="stock_count")
            .sort_values("date", ascending=False)
        )
        coverage = [
            {"date": str(row["date"]), "stock_count": int(row["stock_count"])}
            for _, row in coverage_df.iterrows()
        ]
        stock_count = int(df["stock_code"].nunique())
        # 统计每只股票在缓存中的有效交易日数量，供专业信号判断 full/degraded 窗口。
        per_stock_trade_days = df.groupby("stock_code")["date"].nunique()
        trade_day_stats = {
            "median_trade_days": round(float(per_stock_trade_days.median()), 3) if not per_stock_trade_days.empty else 0,
            "min_trade_days": int(per_stock_trade_days.min()) if not per_stock_trade_days.empty else 0,
            "max_trade_days": int(per_stock_trade_days.max()) if not per_stock_trade_days.empty else 0,
            "stocks_with_120_days_count": int((per_stock_trade_days >= 120).sum()) if not per_stock_trade_days.empty else 0,
            "stocks_with_200_days_count": int((per_stock_trade_days >= 200).sum()) if not per_stock_trade_days.empty else 0,
        }
        resolved_sync = sync_status
        if resolved_sync is None:
            try:
                loaded = json.loads(MARKET_SYNC_STATUS.read_text(encoding="utf-8"))
                resolved_sync = loaded if isinstance(loaded, dict) else {}
            except (OSError, json.JSONDecodeError):
                resolved_sync = {}
        summary = build_daily_coverage_summary(
            {
                "status": "ok",
                "stock_count": stock_count,
                "coverage": coverage,
            },
            sync_status=resolved_sync,
            min_coverage_ratio=CACHE_MIN_COVERAGE_RATIO,
            min_coverage_count=CACHE_MIN_ABSOLUTE_STOCK_COUNT,
        )
        latest_date = parse_date(str(summary.get("trusted_effective_date") or ""))
        stale_days = (date.today() - latest_date).days if latest_date else None
        # 小样本测试缓存不能被误判为全市场新鲜；至少要覆盖 MIN_ABSOLUTE_STOCK_COUNT 只股票。
        is_fresh = (
            stale_days is not None
            and stale_days <= STALE_DAY_LIMIT
            and int(summary.get("trusted_effective_count") or 0) >= int(
                summary.get("coverage_threshold") or CACHE_MIN_ABSOLUTE_STOCK_COUNT
            )
        )
        latest_calendar = coverage[0] if coverage else {"date": "", "stock_count": 0}
        return {
            "exists": True,
            "path": str(cache_path),
            "row_count": int(len(df)),
            "stock_count": stock_count,
            "latest_calendar_date": latest_calendar["date"],
            "latest_calendar_date_stock_count": latest_calendar["stock_count"],
            "latest_trade_date": summary.get("trusted_effective_date", ""),
            "latest_trade_date_stock_count": summary.get("trusted_effective_count", 0),
            "coverage_ratio": summary.get("trusted_effective_ratio", 0.0),
            "coverage_threshold": summary.get("coverage_threshold", 0),
            "max_daily_stock_coverage": max((item["stock_count"] for item in coverage), default=0),
            "latest_cache_date": summary.get("latest_cache_date", ""),
            "latest_cache_stock_count": summary.get("latest_cache_stock_count", 0),
            "latest_cache_is_partial": bool(summary.get("latest_cache_is_partial")),
            "explained_missing_count": summary.get("explained_missing_count", 0),
            "unexplained_missing_count": summary.get("unexplained_missing_count", 0),
            "recommended_action": summary.get("recommended_action", "none"),
            "coverage_summary": summary.get("user_summary", ""),
            "recent_10_date_coverage": coverage[:10],
            "is_fresh": is_fresh,
            "stale_days": stale_days,
            "error": "",
            **trade_day_stats,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "exists": True,
            "path": str(cache_path),
            "row_count": 0,
            "stock_count": 0,
            "latest_calendar_date": "",
            "latest_calendar_date_stock_count": 0,
            "latest_trade_date": "",
            "latest_trade_date_stock_count": 0,
            "coverage_ratio": 0.0,
            "coverage_threshold": cache_effective_threshold(0),
            "recent_10_date_coverage": [],
            "is_fresh": False,
            "stale_days": None,
            "error": repr(exc),
            **empty_trade_day_stats,
        }


def parse_date(value: str) -> date | None:
    """解析 YYYY-MM-DD 日期。"""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except Exception:
        return None


def choose_price_mode(*, database_is_fresh: bool, cache_is_fresh: bool) -> dict[str, Any]:
    """Choose a report price source; stale legacy SQLite is never a fallback."""

    if database_is_fresh:
        return {
            "price_data_mode": "database_full_market_fresh",
            "recommended_price_source": "sequoia_x_sqlite",
            "legacy_database_allowed": True,
        }
    if cache_is_fresh:
        return {
            "price_data_mode": "cache_full_market_fresh",
            "recommended_price_source": "full_market_recent_price_cache.csv",
            "legacy_database_allowed": False,
        }
    return {
        "price_data_mode": "stale",
        "recommended_price_source": "none",
        "legacy_database_allowed": False,
    }


def build_reports() -> dict[str, Any]:
    """生成数据库检查和新鲜度报告。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    current_date = date.today()

    if not DB_PATH.exists():
        cache_info = read_full_market_cache_coverage(FULL_MARKET_CACHE)
        cache_is_fresh = bool(cache_info.get("is_fresh"))
        payload = {
            "database_path": str(DB_PATH),
            "detected_price_table": "",
            "detected_date_column": "",
            "latest_trade_date": "",
            "earliest_trade_date": "",
            "current_date": current_date.isoformat(),
            "stale_days": None,
            "is_fresh": cache_is_fresh,
            "database_is_fresh": False,
            "cache_is_fresh": cache_is_fresh,
            "full_market_cache": cache_info,
            "stock_count": 0,
            "row_count": 0,
            "warning_message": (
                "未找到 Sequoia-X SQLite 数据库；独立全市场缓存可用于缓存型研究计算。"
                if cache_is_fresh
                else "未找到 Sequoia-X SQLite 数据库，且独立全市场缓存未达到新鲜度要求。"
            ),
        }
        payload.update(choose_price_mode(database_is_fresh=False, cache_is_fresh=cache_is_fresh))
        write_outputs(payload, [], {}, [], {}, cache_info)
        return payload

    with connect_readonly(DB_PATH) as conn:
        table_names = list_tables(conn)
        tables = [TableInfo(name=name, columns=table_columns(conn, name)) for name in table_names]
        price_table, detected = detect_price_table(tables)

        if not price_table:
            payload = {
                "database_path": str(DB_PATH),
                "detected_price_table": "",
                "detected_date_column": "",
                "latest_trade_date": "",
                "earliest_trade_date": "",
                "current_date": current_date.isoformat(),
                "stale_days": None,
                "is_fresh": False,
                "stock_count": 0,
                "row_count": 0,
                "warning_message": "未能自动识别日线行情表，无法判断数据新鲜度。",
            }
            cache_info = read_full_market_cache_coverage(FULL_MARKET_CACHE)
            payload.update(
                {
                    **choose_price_mode(database_is_fresh=False, cache_is_fresh=bool(cache_info.get("is_fresh"))),
                    "database_is_fresh": False,
                    "cache_is_fresh": bool(cache_info.get("is_fresh")),
                }
            )
            write_outputs(payload, tables, detected, [], {}, cache_info)
            return payload

        summary = table_summary(conn, price_table, detected["symbol"], detected["date"])
        coverage = read_date_coverage(conn, price_table, detected["symbol"], detected["date"])

    effective = choose_effective_latest_date(coverage, summary["stock_count"])
    latest_trade_date = effective["date"]
    latest_date = parse_date(latest_trade_date)
    stale_days = (current_date - latest_date).days if latest_date else None
    max_calendar = coverage[0] if coverage else {"date": "", "stock_count": 0}
    max_calendar_low_coverage = (
        bool(max_calendar["date"])
        and max_calendar["date"] != latest_trade_date
        and max_calendar["stock_count"] < effective.get("coverage_threshold", MIN_ABSOLUTE_STOCK_COUNT)
    )
    database_is_fresh = stale_days is not None and stale_days <= STALE_DAY_LIMIT and not max_calendar_low_coverage
    cache_info = read_full_market_cache_coverage(FULL_MARKET_CACHE)
    cache_is_fresh = bool(cache_info.get("is_fresh"))
    is_fresh = database_is_fresh or cache_is_fresh
    selection = choose_price_mode(
        database_is_fresh=database_is_fresh,
        cache_is_fresh=cache_is_fresh,
    )
    price_data_mode = str(selection["price_data_mode"])
    recommended_price_source = str(selection["recommended_price_source"])
    warning_message = ""
    if not is_fresh:
        if stale_days is not None and stale_days > STALE_DAY_LIMIT:
            warning_message = "数据过期警告：本报告基于旧行情数据，不适合用于今日复盘。"
        elif max_calendar_low_coverage:
            warning_message = "数据不完整警告：数据库最新日期覆盖股票过少，不适合用于今日复盘。"
        else:
            warning_message = "数据新鲜度异常，无法确认是否适合今日复盘。"
    elif cache_is_fresh and not database_is_fresh:
        warning_message = "数据库未完整更新，但独立全市场缓存已更新，可用于报告计算。"

    payload = {
        "database_path": str(DB_PATH),
        "detected_price_table": price_table,
        "detected_symbol_column": detected["symbol"],
        "detected_date_column": detected["date"],
        "detected_close_column": detected["close"],
        "detected_volume_column": detected["volume"],
        "latest_trade_date": latest_trade_date,
        "latest_trade_date_stock_count": effective["stock_count"],
        "latest_trade_date_coverage_ratio": effective["coverage_ratio"],
        "latest_calendar_date": max_calendar["date"],
        "latest_calendar_date_stock_count": max_calendar["stock_count"],
        "earliest_trade_date": summary["earliest_trade_date"],
        "current_date": current_date.isoformat(),
        "stale_days": stale_days,
        "is_fresh": is_fresh,
        "database_is_fresh": database_is_fresh,
        "cache_is_fresh": cache_is_fresh,
        "price_data_mode": price_data_mode,
        "recommended_price_source": recommended_price_source,
        "legacy_database_allowed": bool(selection["legacy_database_allowed"]),
        "full_market_cache": cache_info,
        "stock_count": summary["stock_count"],
        "row_count": summary["row_count"],
        "coverage_threshold": effective.get("coverage_threshold", 0),
        "max_daily_stock_coverage": effective.get("max_coverage", 0),
        "warning_message": warning_message,
    }
    write_outputs(payload, tables, detected, coverage, summary, cache_info)
    return payload


def write_outputs(
    payload: dict[str, Any],
    tables: list[TableInfo],
    detected: dict[str, str],
    coverage: list[dict[str, Any]],
    summary: dict[str, Any],
    cache_info: dict[str, Any],
) -> None:
    """写出 JSON 和 Markdown。"""
    DATA_FRESHNESS_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    table_lines = ["# Sequoia-X 数据库结构检查", ""]
    table_lines.extend(
        [
            f"- 数据库路径：`{payload['database_path']}`",
            f"- 所有表名：{', '.join(table.name for table in tables) if tables else '无'}",
            "",
            "## 表结构",
            "",
        ]
    )
    for table in tables:
        table_lines.extend([f"### {table.name}", ""])
        for col in table.columns:
            table_lines.append(f"- {col}")
        table_lines.append("")

    table_lines.extend(
        [
            "## 日线行情表识别",
            "",
            f"- 最可能的日线行情表：`{payload.get('detected_price_table') or '未识别'}`",
            f"- 股票代码字段名：`{detected.get('symbol', '')}`",
            f"- 日期字段名：`{detected.get('date', '')}`",
            f"- 收盘价字段名：`{detected.get('close', '')}`",
            f"- 成交量字段名：`{detected.get('volume', '')}`",
            "",
            "## 数据范围",
            "",
            f"- 当前数据库中最新交易日（按日历最大日期）：{payload.get('latest_calendar_date', '')}",
            f"- 最新日历日期覆盖股票数量：{payload.get('latest_calendar_date_stock_count', 0)}",
            f"- 当前数据库中最新有效交易日（按覆盖率判断）：{payload.get('latest_trade_date', '')}",
            f"- 最新有效交易日覆盖股票数量：{payload.get('latest_trade_date_stock_count', 0)}",
            f"- 当前数据库中最早交易日：{payload.get('earliest_trade_date', '')}",
            f"- 当前覆盖股票数量：{payload.get('stock_count', 0)}",
            f"- 当前记录数：{payload.get('row_count', 0)}",
            "",
            "## 最近日期覆盖情况",
            "",
        ]
    )
    for item in coverage[:15]:
        table_lines.append(f"- {item['date']}：{item['stock_count']} 只股票")

    table_lines.extend(
        [
            "",
            "## 为什么报告现在只到 2026-01-23",
            "",
            "- 当前数据库虽然存在 2026-06-08 等较新的日期，但这些日期只覆盖少量股票，不能代表全市场行情已经更新。",
            "- 覆盖最完整的最近日期是 2026-01-23，约 5170 只股票有数据；大部分候选股最新 K 线仍停留在这一天。",
            "- Sequoia-X 原始增量同步逻辑在写入某个日期前会按日期删除旧记录，如果网络或 baostock 返回不完整，可能留下少量股票的新日期记录。",
            "- 因此报告里的技术因子、RPS、缠论近似结构会基于候选股票自己的最新日线，即 2026-01-23，而不是报告日期 2026-06-10。",
            "- 在全市场数据完整更新前，不能把该报告当作今日实时复盘。",
            "",
            "## 独立全市场缓存检查",
            "",
            f"- 缓存文件：`{cache_info.get('path', FULL_MARKET_CACHE)}`",
            f"- 缓存是否存在：{'是' if cache_info.get('exists') else '否'}",
            f"- 缓存股票数：{cache_info.get('stock_count', 0)}",
            f"- 缓存记录数：{cache_info.get('row_count', 0)}",
            f"- 缓存最大日期：{cache_info.get('latest_calendar_date', '') or '未知'}",
            f"- 缓存最大日期覆盖股票数量：{cache_info.get('latest_calendar_date_stock_count', 0)}",
            f"- 缓存最新有效日期：{cache_info.get('latest_trade_date', '') or '未知'}",
            f"- 缓存最新有效日期覆盖股票数量：{cache_info.get('latest_trade_date_stock_count', 0)}",
            f"- 缓存最新有效日期覆盖阈值：{cache_info.get('coverage_threshold', 0)}",
            f"- 缓存是否可用于报告计算：{'是' if cache_info.get('is_fresh') else '否'}",
            f"- 缓存每只股票交易日数量中位数：{cache_info.get('median_trade_days', 0)}",
            f"- 缓存每只股票交易日数量最小值：{cache_info.get('min_trade_days', 0)}",
            f"- 缓存每只股票交易日数量最大值：{cache_info.get('max_trade_days', 0)}",
            f"- 缓存满足 120 个交易日股票数：{cache_info.get('stocks_with_120_days_count', 0)}",
            f"- 缓存满足 200 个交易日股票数：{cache_info.get('stocks_with_200_days_count', 0)}",
        ]
    )
    DATABASE_INSPECTION_MD.write_text("\n".join(table_lines), encoding="utf-8")

    # 缓存行情增强模式下，报告可用行情日期应优先展示缓存日期，避免把数据库旧日期误写成报告主日期。
    if payload.get("price_data_mode") == "cache_full_market_fresh":
        usable_latest_date = cache_info.get("latest_trade_date") or payload.get("latest_trade_date") or "未知"
        usable_stale_days = cache_info.get("stale_days")
        usable_stock_count = cache_info.get("latest_trade_date_stock_count", 0)
    else:
        usable_latest_date = payload.get("latest_trade_date") or "未知"
        usable_stale_days = payload.get("stale_days")
        usable_stock_count = payload.get("latest_trade_date_stock_count", 0)

    freshness_lines = [
        "# 数据新鲜度检查",
        "",
        f"- 当前可用行情最新日期：{usable_latest_date}",
        f"- 当前日期：{payload.get('current_date')}",
        f"- 可用行情滞后天数：{usable_stale_days if usable_stale_days is not None else '未知'}",
        f"- 是否过期：{'否' if payload.get('is_fresh') else '是'}",
        f"- 数据来源模式：{payload.get('price_data_mode', '未知')}",
        f"- 推荐行情来源：{payload.get('recommended_price_source', '未知')}",
        f"- 当前可用行情覆盖股票数量：{usable_stock_count}",
        f"- Sequoia-X 数据库最新有效交易日：{payload.get('latest_trade_date') or '未知'}",
        f"- Sequoia-X 数据库有效交易日覆盖股票数量：{payload.get('latest_trade_date_stock_count', 0)}",
        f"- Sequoia-X 数据库全库最大日期：{payload.get('latest_calendar_date') or '未知'}",
        f"- Sequoia-X 数据库全库最大日期覆盖股票数量：{payload.get('latest_calendar_date_stock_count', 0)}",
        "",
    ]
    if payload.get("warning_message"):
        freshness_lines.extend(["## 警告", "", str(payload["warning_message"]), ""])
    freshness_lines.extend(
        [
            "## 独立全市场缓存",
            "",
            f"- 缓存文件：`{cache_info.get('path', FULL_MARKET_CACHE)}`",
            f"- 缓存是否存在：{'是' if cache_info.get('exists') else '否'}",
            f"- 缓存最大日期：{cache_info.get('latest_calendar_date') or '未知'}",
            f"- 缓存最大日期覆盖股票数量：{cache_info.get('latest_calendar_date_stock_count', 0)}",
            f"- 缓存最新有效日期：{cache_info.get('latest_trade_date') or '未知'}",
            f"- 缓存最新有效日期覆盖股票数量：{cache_info.get('latest_trade_date_stock_count', 0)}",
            f"- 缓存最新有效日期覆盖阈值：{cache_info.get('coverage_threshold', 0)}",
            f"- 缓存是否新鲜：{'是' if cache_info.get('is_fresh') else '否'}",
            f"- 缓存每只股票交易日数量中位数：{cache_info.get('median_trade_days', 0)}",
            f"- 缓存每只股票交易日数量最小值：{cache_info.get('min_trade_days', 0)}",
            f"- 缓存每只股票交易日数量最大值：{cache_info.get('max_trade_days', 0)}",
            f"- 缓存满足 120 个交易日股票数：{cache_info.get('stocks_with_120_days_count', 0)}",
            f"- 缓存满足 200 个交易日股票数：{cache_info.get('stocks_with_200_days_count', 0)}",
            "",
        ]
    )
    freshness_lines.extend(
        [
            "## 独立缓存最近 10 个日期覆盖股票数量",
            "",
            "| date | stock_count |",
            "|---|---:|",
        ]
    )
    recent_cache_coverage = cache_info.get("recent_10_date_coverage") or []
    if recent_cache_coverage:
        for item in recent_cache_coverage:
            freshness_lines.append(f"| {item.get('date')} | {item.get('stock_count', 0)} |")
    else:
        freshness_lines.append("| 无 | 0 |")
    freshness_lines.append("")

    freshness_lines.extend(
        [
            "## Sequoia-X 数据库最近 10 个日期覆盖股票数量",
            "",
            "| date | stock_count |",
            "|---|---:|",
        ]
    )
    if coverage:
        for item in coverage[:10]:
            freshness_lines.append(f"| {item.get('date')} | {item.get('stock_count', 0)} |")
    else:
        freshness_lines.append("| 无 | 0 |")
    freshness_lines.append("")

    if payload.get("price_data_mode") == "cache_full_market_fresh":
        freshness_lines.extend(
            [
                "数据库未完整更新，但独立全市场缓存已更新，可用于报告计算。",
                "报告应明确标注行情来源为 `outputs/full_market_recent_price_cache.csv`，不能伪装成数据库完整更新。",
                "",
            ]
        )
    if payload.get("price_data_mode") == "cache_full_market_fresh":
        freshness_lines.extend(
            [
                "## 当前可用性说明",
                "",
                "Sequoia-X 数据库未完整更新，但独立全市场缓存已更新，可用于技术指标、RPS 和缠论近似结构计算。",
                "本报告不代表 Sequoia-X 数据库已完整更新，行情来源必须明确标注为 `outputs/full_market_recent_price_cache.csv`。",
                "",
                "## 建议后续处理",
                "",
                "1. 继续保留缓存与数据库来源区分，不要把缓存报告伪装成数据库完整更新报告。",
                "2. 如需恢复 Sequoia-X 数据库完整性，再单独设计数据库安全写入或全市场回填流程。",
                "3. 报告必须保留“不构成投资建议”。",
            ]
        )
    else:
        freshness_lines.extend(
            [
                "## 为什么不能作为今日复盘",
                "",
                "如果数据过期或最新日期覆盖股票过少，技术指标、股价、RPS、缠论近似结构都会基于旧行情计算。",
                "这会导致报告日期与行情日期不一致，不能代表今日市场状态，也不能作为今日复盘依据。",
                "",
                "## 建议如何更新数据",
                "",
                "1. 先运行 `scripts/update_full_market_baostock.py --resume` 分批更新全市场独立缓存。",
                "2. 更新后再次运行 `scripts/check_data_freshness.py`。",
                "3. 如需小样本验证，先运行 `scripts/update_full_market_baostock.py --limit 20`。",
                "4. 如果仍然过期，检查 baostock 网络、交易日、代理和 Sequoia-X 原始同步逻辑。",
                "5. 在数据未恢复前，报告开头和 Telegram caption 必须保留数据过期警告。",
            ]
        )
    DATA_FRESHNESS_MD.write_text("\n".join(freshness_lines), encoding="utf-8")


def main() -> int:
    """命令行入口。"""
    payload = build_reports()
    print(f"数据库检查报告已生成：{DATABASE_INSPECTION_MD}")
    print(f"数据新鲜度 JSON 已生成：{DATA_FRESHNESS_JSON}")
    print(f"数据新鲜度 Markdown 已生成：{DATA_FRESHNESS_MD}")
    if not payload.get("is_fresh"):
        print(str(payload.get("warning_message") or "数据新鲜度异常"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
