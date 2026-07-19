"""股票基础信息缓存模块。

目标：
1. 优先使用 Sequoia-X 本地数据库中的股票代码列表；
2. 如果缓存缺失或字段不完整，尝试用 baostock 补充名称和行业；
3. 网络失败时使用本地缓存；
4. 统一维护 data/stock_basic_cache.csv。

注意：baostock 可稳定提供股票名称和行业，但不直接提供完整概念题材。
因此 sector 采用交易板块/市场层级推断，concept 默认保留为“待人工补充”。
"""

from __future__ import annotations

import csv
import argparse
import os
import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEQUOIA_DB = PROJECT_ROOT / "Sequoia-X" / "data" / "sequoia_v2.db"
CACHE_PATH = PROJECT_ROOT / "data" / "stock_basic_cache.csv"
SECURITY_MASTER_PATH = PROJECT_ROOT / "data" / "security_master.csv"
CACHE_FIELDS = [
    "stock_code",
    "stock_name",
    "industry",
    "sector",
    "concept",
    "source",
    "updated_at",
]


def infer_sector(stock_code: str) -> str:
    """根据股票代码前缀粗略推断交易板块。"""
    if stock_code.startswith("688"):
        return "科创板"
    if stock_code.startswith(("300", "301")):
        return "创业板"
    if stock_code.startswith(("600", "601", "603", "605")):
        return "上交所主板"
    if stock_code.startswith(("000", "001", "002", "003")):
        return "深交所主板"
    if stock_code.startswith(("4", "8", "9")):
        return "北交所或其他市场"
    return "待人工确认"


def read_local_symbols() -> list[str]:
    """Read the current security universe before falling back to legacy SQLite."""

    if SECURITY_MASTER_PATH.exists():
        try:
            with SECURITY_MASTER_PATH.open("r", encoding="utf-8-sig", newline="") as file:
                rows = csv.DictReader(file)
                codes = {
                    str(row.get("code") or "").strip().zfill(6)
                    for row in rows
                    if str(row.get("code") or "").strip().isdigit()
                    and str(row.get("listing_status") or "listed") != "delisted"
                }
            if codes:
                return sorted(codes)
        except (OSError, csv.Error):
            pass
    if CACHE_PATH.exists():
        try:
            codes = sorted(read_cache())
            if codes:
                return codes
        except (OSError, csv.Error):
            pass
    if not SEQUOIA_DB.exists():
        return []
    try:
        db_uri = f"file:{SEQUOIA_DB.resolve()}?mode=ro"
        with sqlite3.connect(db_uri, uri=True, timeout=30) as conn:
            rows = conn.execute("SELECT DISTINCT symbol FROM stock_daily ORDER BY symbol").fetchall()
        return [row[0] for row in rows if row and row[0]]
    except Exception:
        return []


def read_cache() -> dict[str, dict[str, str]]:
    """读取本地股票基础信息缓存。"""
    if not CACHE_PATH.exists():
        return {}
    with CACHE_PATH.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        result: dict[str, dict[str, str]] = {}
        for row in reader:
            code = row.get("stock_code", "").strip()
            if code:
                result[code] = {field: row.get(field, "") for field in CACHE_FIELDS}
        return result


def write_cache(records: dict[str, dict[str, str]]) -> None:
    """写入本地股票基础信息缓存。"""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(CACHE_PATH.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CACHE_FIELDS)
        writer.writeheader()
        for code in sorted(records):
            row = {field: records[code].get(field, "") for field in CACHE_FIELDS}
            row["stock_code"] = code
            writer.writerow(row)
    os.replace(temporary, CACHE_PATH)


def _baostock_code(stock_code: str) -> str:
    """把六位股票代码转换为 baostock 代码。"""
    prefix = "sh" if stock_code.startswith(("6", "9")) else "sz"
    return f"{prefix}.{stock_code}"


def fetch_from_baostock(symbols: list[str]) -> tuple[dict[str, dict[str, str]], str]:
    """通过 baostock 拉取股票名称和行业，失败时返回空结果和错误原因。"""
    try:
        import baostock as bs

        login = bs.login()
        if login.error_code != "0":
            return {}, f"baostock 登录失败：{login.error_msg}"

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        records: dict[str, dict[str, str]] = {}
        try:
            # 先拉股票基础信息，用于名称补充。
            basic_rs = bs.query_stock_basic(code_name="", code="")
            while basic_rs.next():
                row = basic_rs.get_row_data()
                code = row[0].split(".")[-1]
                if symbols and code not in symbols:
                    continue
                records[code] = {
                    "stock_code": code,
                    "stock_name": row[1],
                    "industry": "",
                    "sector": infer_sector(code),
                    "concept": "待人工补充",
                    "source": "baostock.query_stock_basic",
                    "updated_at": now,
                }

            # 再拉行业信息；baostock 的字段可能随版本变化，因此用字段名安全读取。
            industry_rs = bs.query_stock_industry()
            fields = list(getattr(industry_rs, "fields", []) or [])
            while industry_rs.next():
                row = industry_rs.get_row_data()
                data = dict(zip(fields, row))
                code = (data.get("code") or "").split(".")[-1]
                if not code or (symbols and code not in symbols):
                    continue
                industry = data.get("industry") or data.get("industryClassification") or ""
                name = data.get("code_name") or records.get(code, {}).get("stock_name", "")
                records.setdefault(
                    code,
                    {
                        "stock_code": code,
                        "stock_name": name,
                        "industry": "",
                        "sector": infer_sector(code),
                        "concept": "待人工补充",
                        "source": "baostock.query_stock_industry",
                        "updated_at": now,
                    },
                )
                if name:
                    records[code]["stock_name"] = name
                if industry:
                    records[code]["industry"] = industry
                records[code]["source"] = "baostock.query_stock_basic/query_stock_industry"
                records[code]["updated_at"] = now
        finally:
            bs.logout()

        return records, "baostock 股票基础信息更新成功。"
    except Exception as exc:  # noqa: BLE001
        return {}, f"baostock 股票基础信息更新失败：{exc}"


def load_stock_basic_map(
    needed_symbols: list[str],
    allow_network: bool,
) -> tuple[dict[str, dict[str, str]], str]:
    """加载股票基础信息映射，并按需更新缓存。"""
    local_symbols = read_local_symbols()
    target_symbols = sorted(set(local_symbols or needed_symbols))
    cache = read_cache()

    # 先确保目标股票至少有一条缓存记录，避免网络失败时 CSV 字段为空。
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for code in target_symbols:
        cache.setdefault(
            code,
            {
                "stock_code": code,
                "stock_name": code,
                "industry": "待补充",
                "sector": infer_sector(code),
                "concept": "待人工补充",
                "source": "local_symbol_list",
                "updated_at": now,
            },
        )

    note_parts = []
    if local_symbols:
        note_parts.append(f"已从 Sequoia-X 本地数据库读取 {len(local_symbols)} 个股票代码。")
    else:
        note_parts.append("Sequoia-X 本地数据库未读取到股票代码，使用当前选股代码。")

    if allow_network:
        fetched, note = fetch_from_baostock(target_symbols)
        note_parts.append(note)
        if fetched:
            cache.update(fetched)
            write_cache(cache)
        elif not CACHE_PATH.exists():
            write_cache(cache)
    else:
        note_parts.append("当前为离线或网络失败模式，使用本地缓存。")
        if not CACHE_PATH.exists():
            write_cache(cache)

    selected_map = {code: cache.get(code, {}) for code in set(needed_symbols) | set(target_symbols)}
    return selected_map, " ".join(note_parts)


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="更新或查看股票基础信息缓存")
    parser.add_argument("--offline", action="store_true", help="只使用本地股票列表和缓存，不访问网络")
    return parser.parse_args()


def main() -> int:
    """命令行入口，用于手动刷新 data/stock_basic_cache.csv。"""
    args = parse_args()
    symbols = read_local_symbols()
    _, note = load_stock_basic_map(symbols, allow_network=not args.offline)
    print(note)
    print(f"缓存文件：{CACHE_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
