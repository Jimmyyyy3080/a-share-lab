"""已废弃：旧版候选池近期行情更新脚本。

本脚本曾用于候选池降级更新，并可能写入 Sequoia-X SQLite。
当前主行情源已经切换为 outputs/full_market_recent_price_cache.csv。

请不要继续使用本脚本更新行情。请改用：

    .venv/bin/python scripts/update_full_market_baostock.py --resume

当前版本保留本文件仅用于历史兼容说明；命令行运行时会直接退出，
不会调用 Sequoia-X 原生同步，不会请求 baostock，不会写入 Sequoia-X 数据库。
本项目仍只做研究报告和观察池，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from multiprocessing import Queue, get_context
from pathlib import Path
from queue import Empty
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEQUOIA_ROOT = PROJECT_ROOT / "Sequoia-X"
DB_PATH = SEQUOIA_ROOT / "data" / "sequoia_v2.db"
INPUT_CANDIDATES = PROJECT_ROOT / "outputs" / "sequoia_result_enriched.csv"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
RECENT_PRICE_CACHE = OUTPUT_DIR / "recent_price_cache.csv"
STATUS_JSON = OUTPUT_DIR / "update_market_data_status.json"
LOG_MD = OUTPUT_DIR / "update_market_data_log.md"
FULL_MARKET_UPDATE_SCRIPT = PROJECT_ROOT / "scripts" / "update_full_market_baostock.py"

NATIVE_SYNC_TIMEOUT_SECONDS = int(os.environ.get("SEQUOIA_NATIVE_SYNC_TIMEOUT", "90"))
RECENT_CALENDAR_DAYS = int(os.environ.get("SAFE_UPDATE_CALENDAR_DAYS", "240"))
BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"
DEPRECATED_EXIT_CODE = 2

DEPRECATED_MESSAGE = f"""scripts/update_market_data_safe.py 已废弃，不建议继续使用。

原因：
- 当前主行情源是 outputs/full_market_recent_price_cache.csv。
- 当前正式行情更新入口是 scripts/update_full_market_baostock.py。
- 旧脚本曾面向候选池和 Sequoia-X SQLite 写入场景，容易造成口径混用。

请改用：
  .venv/bin/python {FULL_MARKET_UPDATE_SCRIPT.relative_to(PROJECT_ROOT)} --resume

如果需要强制重建未复权缓存：
  .venv/bin/python {FULL_MARKET_UPDATE_SCRIPT.relative_to(PROJECT_ROOT)} --resume --refresh-cache

安全边界：
- 本次不会调用 Sequoia-X 原生同步。
- 本次不会请求 baostock。
- 本次不会写入 Sequoia-X 数据库。
- 本项目不做自动交易，不做实盘下单。
"""

INDEX_CODES = {
    "上证指数": "sh.000001",
    "深证成指": "sz.399001",
    "创业板指": "sz.399006",
}


@dataclass
class FetchResult:
    """保存 baostock 拉取结果。"""

    rows: list[dict[str, Any]]
    failed: dict[str, str]


def quote_identifier(name: str) -> str:
    """安全引用 SQLite 标识符。"""
    return '"' + name.replace('"', '""') + '"'


def _load_sequoia_settings_payload() -> dict[str, Any]:
    """加载 Sequoia-X Settings，并转成子进程可传递的 dict。"""
    if str(SEQUOIA_ROOT) not in sys.path:
        sys.path.insert(0, str(SEQUOIA_ROOT))
    os.environ.setdefault("FEISHU_WEBHOOK_URL", "https://example.com/sequoia-report-disabled")
    old_cwd = Path.cwd()
    try:
        os.chdir(SEQUOIA_ROOT)
        from dotenv import load_dotenv
        from sequoia_x.core.config import get_settings

        load_dotenv(SEQUOIA_ROOT / ".env")
        settings = get_settings()
        return {
            "db_path": settings.db_path,
            "start_date": settings.start_date,
            "feishu_webhook_url": settings.feishu_webhook_url,
            "strategy_webhooks": settings.strategy_webhooks,
        }
    finally:
        os.chdir(old_cwd)


def _native_sync_worker(settings_payload: dict[str, Any], queue: Queue) -> None:
    """在子进程里执行 Sequoia-X 原生增量同步，避免主进程卡死。"""
    try:
        if str(SEQUOIA_ROOT) not in sys.path:
            sys.path.insert(0, str(SEQUOIA_ROOT))
        os.chdir(SEQUOIA_ROOT)
        from sequoia_x.core.config import Settings
        from sequoia_x.data.engine import DataEngine

        settings = Settings(**settings_payload)
        engine = DataEngine(settings)
        count = engine.sync_today_bulk()
        queue.put({"success": True, "updated_count": int(count), "error": ""})
    except Exception as exc:  # noqa: BLE001
        queue.put({"success": False, "updated_count": 0, "error": repr(exc)})


def try_native_sync(timeout_seconds: int) -> dict[str, Any]:
    """尝试调用 Sequoia-X 自带同步逻辑，失败时返回错误而不是抛出。"""
    try:
        settings_payload = _load_sequoia_settings_payload()
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "updated_count": 0, "error": f"加载 Sequoia-X 配置失败：{exc}", "timed_out": False}

    ctx = get_context("spawn")
    queue: Queue = ctx.Queue()
    process = ctx.Process(target=_native_sync_worker, args=(settings_payload, queue))
    process.start()
    process.join(timeout_seconds)

    if process.is_alive():
        process.terminate()
        process.join(10)
        return {
            "success": False,
            "updated_count": 0,
            "error": f"Sequoia-X 原生增量同步超过 {timeout_seconds} 秒，已中止并进入候选池更新降级。",
            "timed_out": True,
        }

    try:
        result = queue.get(timeout=2)
    except Empty:
        return {
            "success": False,
            "updated_count": 0,
            "error": f"Sequoia-X 原生同步子进程无返回，退出码：{process.exitcode}",
            "timed_out": False,
        }
    result["timed_out"] = False
    return result


def read_candidate_symbols(path: Path) -> list[str]:
    """读取当前候选池股票代码。"""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        symbols = []
        for row in reader:
            code = (row.get("stock_code") or "").strip()
            if code and code.isdigit():
                symbols.append(code)
    return sorted(set(symbols))


def to_baostock_code(symbol: str) -> str:
    """将六位股票代码转换为 baostock 代码。"""
    prefix = "sh" if symbol.startswith(("6", "9")) else "sz"
    return f"{prefix}.{symbol}"


def detect_safe_stock_daily_schema() -> tuple[bool, str]:
    """确认 stock_daily 是否可安全写入。"""
    if not DB_PATH.exists():
        return False, f"数据库不存在：{DB_PATH}"
    with sqlite3.connect(DB_PATH) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        if "stock_daily" not in tables:
            return False, "未找到 stock_daily 表。"
        columns = [row[1] for row in conn.execute("PRAGMA table_info(stock_daily)")]
    required = {"symbol", "date", "open", "high", "low", "close", "volume", "turnover"}
    missing = required - set(columns)
    if missing:
        return False, f"stock_daily 缺少字段：{sorted(missing)}"
    return True, "stock_daily 结构匹配，可安全使用 INSERT OR REPLACE 写入。"


def fetch_history_from_baostock(symbols: list[str], indexes: dict[str, str]) -> FetchResult:
    """使用 baostock 拉取候选股票和指数近期日线。"""
    rows: list[dict[str, Any]] = []
    failed: dict[str, str] = {}
    start_date = (date.today() - timedelta(days=RECENT_CALENDAR_DAYS)).isoformat()
    end_date = date.today().isoformat()

    try:
        import baostock as bs
    except Exception as exc:  # noqa: BLE001
        return FetchResult(rows=[], failed={"baostock": f"无法导入 baostock：{exc}"})

    login = bs.login()
    if getattr(login, "error_code", "1") != "0":
        return FetchResult(rows=[], failed={"baostock_login": f"baostock 登录失败：{getattr(login, 'error_msg', '')}"})

    def fetch_one(asset_type: str, symbol: str, bs_code: str, name: str = "") -> None:
        """拉取单个股票或指数，异常记录到 failed。"""
        try:
            rs = bs.query_history_k_data_plus(
                bs_code,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag=BAOSTOCK_ADJUSTFLAG_UNADJUSTED,
            )
            if rs.error_code != "0":
                failed[symbol] = rs.error_msg
                return
            got = 0
            while rs.next():
                data = dict(zip(rs.fields, rs.get_row_data()))
                try:
                    close = float(data.get("close") or 0)
                    volume = float(data.get("volume") or 0)
                except Exception:
                    continue
                if close <= 0:
                    continue
                if asset_type == "stock" and volume <= 0:
                    continue
                rows.append(
                    {
                        "asset_type": asset_type,
                        "symbol": symbol,
                        "name": name,
                        "baostock_code": bs_code,
                        "date": data.get("date", ""),
                        "open": data.get("open", ""),
                        "high": data.get("high", ""),
                        "low": data.get("low", ""),
                        "close": data.get("close", ""),
                        "volume": data.get("volume", ""),
                        "turnover": data.get("amount", ""),
                    }
                )
                got += 1
            if got == 0:
                failed[symbol] = "baostock 返回空数据。"
        except Exception as exc:  # noqa: BLE001
            failed[symbol] = repr(exc)

    try:
        for symbol in symbols:
            fetch_one("stock", symbol, to_baostock_code(symbol))
        for name, bs_code in indexes.items():
            fetch_one("index", bs_code.split(".")[-1], bs_code, name)
    finally:
        bs.logout()

    return FetchResult(rows=rows, failed=failed)


def write_recent_price_cache(rows: list[dict[str, Any]]) -> None:
    """写出独立近期行情缓存。"""
    RECENT_PRICE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["asset_type", "symbol", "name", "baostock_code", "date", "open", "high", "low", "close", "volume", "turnover"]
    with RECENT_PRICE_CACHE.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_stock_rows_to_db(rows: list[dict[str, Any]]) -> tuple[int, str]:
    """使用 INSERT OR REPLACE 安全写入候选股票日线，不按日期删除全表。"""
    safe, reason = detect_safe_stock_daily_schema()
    if not safe:
        return 0, reason

    stock_rows = [row for row in rows if row.get("asset_type") == "stock"]
    if not stock_rows:
        return 0, "没有可写入的股票行情。"

    values = []
    for row in stock_rows:
        try:
            values.append(
                (
                    row["symbol"],
                    row["date"],
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    float(row["volume"]),
                    float(row["turnover"] or 0),
                )
            )
        except Exception:
            continue

    sql = """
    INSERT OR REPLACE INTO stock_daily
        (symbol, date, open, high, low, close, volume, turnover)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    with sqlite3.connect(DB_PATH, timeout=30) as conn:
        conn.executemany(sql, values)
        conn.commit()
    return len(values), reason


def build_status(
    native_result: dict[str, Any],
    fetch_result: FetchResult,
    written_count: int,
    db_write_reason: str,
) -> dict[str, Any]:
    """构造状态 JSON。"""
    rows = fetch_result.rows
    stock_symbols = {row["symbol"] for row in rows if row.get("asset_type") == "stock"}
    index_names = {row.get("name") for row in rows if row.get("asset_type") == "index"}
    updated_to_date = max([row["date"] for row in rows if row.get("date")] or [""])
    failed_stock_count = len([k for k in fetch_result.failed if k.isdigit()])
    error_parts = []
    if not native_result.get("success"):
        error_parts.append(str(native_result.get("error") or "Sequoia-X 原生同步失败。"))
    if fetch_result.failed:
        sample = "; ".join(f"{k}: {v}" for k, v in list(fetch_result.failed.items())[:10])
        error_parts.append(f"baostock 部分失败：{sample}")
    if written_count == 0 and rows:
        error_parts.append(f"数据库未写入：{db_write_reason}")

    return {
        "update_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "method_used": "Sequoia-X sync_today_bulk + baostock candidate/index fallback",
        "success": bool(written_count > 0 or rows or native_result.get("success")),
        "updated_to_date": updated_to_date,
        "updated_stock_count": len(stock_symbols),
        "written_db_row_count": written_count,
        "failed_stock_count": failed_stock_count,
        "index_update_success": all(name in index_names for name in INDEX_CODES),
        "index_updated_names": sorted(name for name in index_names if name),
        "error_message": "\n".join(error_parts),
        "fallback_used": not native_result.get("success") or bool(rows),
        "recent_price_cache": str(RECENT_PRICE_CACHE),
    }


def write_log(status: dict[str, Any], native_result: dict[str, Any], fetch_result: FetchResult, db_write_reason: str) -> None:
    """写出中文更新日志。"""
    lines = [
        "# 安全行情更新日志",
        "",
        f"- 更新时间：{status['update_time']}",
        f"- 数据库路径：`{DB_PATH}`",
        f"- 独立缓存：`{RECENT_PRICE_CACHE}`",
        "",
        "## 尝试了哪些更新方式",
        "",
        "1. 尝试调用 Sequoia-X 原生 `DataEngine.sync_today_bulk()`。",
        "2. 如果原生同步失败或不完整，使用 baostock 拉取当前候选池股票最近约 120 个交易日。",
        "3. 同时尝试拉取上证指数、深证成指、创业板指。",
        "4. 如果 `stock_daily` 结构安全，使用 `INSERT OR REPLACE` 写入候选股票；指数只写入独立缓存，避免与股票代码冲突。",
        "",
        "## 哪些成功",
        "",
        f"- Sequoia-X 原生同步成功：{'是' if native_result.get('success') else '否'}",
        f"- Sequoia-X 原生同步写入数量：{native_result.get('updated_count', 0)}",
        f"- baostock 拉取记录数：{len(fetch_result.rows)}",
        f"- 更新候选股票数量：{status['updated_stock_count']}",
        f"- 写入 stock_daily 行数：{status['written_db_row_count']}",
        f"- 指数更新成功：{'是' if status['index_update_success'] else '否'}",
        f"- 已更新指数：{', '.join(status['index_updated_names']) if status['index_updated_names'] else '无'}",
        "",
        "## 哪些失败",
        "",
    ]
    if fetch_result.failed:
        for symbol, reason in fetch_result.failed.items():
            lines.append(f"- {symbol}：{reason}")
    else:
        lines.append("- baostock 未记录失败项。")
    if not native_result.get("success"):
        lines.append(f"- Sequoia-X 原生同步失败或超时：{native_result.get('error')}")

    lines.extend(
        [
            "",
            "## 数据是否更新到最近交易日",
            "",
            f"- 本次拉取到的最新日期：{status['updated_to_date'] or '未知'}",
            f"- 本次状态：{'成功' if status['success'] else '失败'}",
            "",
            "## 如果没有更新到最近交易日，原因是什么",
            "",
            status["error_message"] or "暂无错误。若仍然过期，请运行数据新鲜度检查确认覆盖率。",
            "",
            "## 下一步应该怎么处理",
            "",
            "1. 运行 `scripts/check_data_freshness.py`，确认最新有效交易日和覆盖率。",
            "2. 如果仍然过期，优先检查 baostock 网络、交易日、代理和 Sequoia-X 原生同步逻辑。",
            "3. 在数据未完整更新前，日报必须保留数据过期警告。",
            "4. 本脚本不做自动交易，不做实盘下单。",
        ]
    )
    LOG_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """命令行入口。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    status = {
        "update_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "deprecated": True,
        "success": False,
        "exit_code": DEPRECATED_EXIT_CODE,
        "method_used": "deprecated_noop",
        "recommended_script": str(FULL_MARKET_UPDATE_SCRIPT),
        "recommended_command": ".venv/bin/python scripts/update_full_market_baostock.py --resume",
        "current_main_price_source": "outputs/full_market_recent_price_cache.csv",
        "wrote_sequoia_database": False,
        "requested_baostock": False,
        "automatic_trading": False,
        "live_ordering": False,
        "error_message": "旧版候选池更新脚本已废弃，请改用 scripts/update_full_market_baostock.py。",
    }
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG_MD.write_text(
        "\n".join(
            [
                "# 旧版安全行情更新脚本已废弃",
                "",
                DEPRECATED_MESSAGE.strip(),
                "",
                "## 当前状态",
                "",
                "- 当前主行情源：`outputs/full_market_recent_price_cache.csv`",
                "- 推荐更新脚本：`scripts/update_full_market_baostock.py`",
                "- 本次未写入 Sequoia-X 数据库。",
                "- 本次未接入自动交易，未做实盘下单。",
            ]
        ),
        encoding="utf-8",
    )
    print(DEPRECATED_MESSAGE.strip())
    print(f"废弃状态已写入：{STATUS_JSON}")
    print(f"废弃说明已写入：{LOG_MD}")
    return DEPRECATED_EXIT_CODE

    native_result = try_native_sync(NATIVE_SYNC_TIMEOUT_SECONDS)
    symbols = read_candidate_symbols(INPUT_CANDIDATES)
    fetch_result = fetch_history_from_baostock(symbols, INDEX_CODES) if symbols else FetchResult(rows=[], failed={"candidate_pool": "候选池为空或不存在。"})
    write_recent_price_cache(fetch_result.rows)
    written_count, db_write_reason = write_stock_rows_to_db(fetch_result.rows)
    status = build_status(native_result, fetch_result, written_count, db_write_reason)
    STATUS_JSON.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    write_log(status, native_result, fetch_result, db_write_reason)
    print(f"安全行情更新状态已生成：{STATUS_JSON}")
    print(f"安全行情更新日志已生成：{LOG_MD}")
    print(f"近期行情缓存已生成：{RECENT_PRICE_CACHE}")
    if status["error_message"]:
        print(status["error_message"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
