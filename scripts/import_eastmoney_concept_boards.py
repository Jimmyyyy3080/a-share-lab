#!/usr/bin/env python3
"""Import real Eastmoney concept/sector membership for A-share stocks.

Source:
- a-stock-data V3.2.2 / Eastmoney slist endpoint
- One request per stock returns mixed industry / concept / region boards.

Outputs:
- outputs/eastmoney_concept_membership.csv
- outputs/eastmoney_concept_board_members.csv
- outputs/eastmoney_concept_board_summary.csv
- outputs/eastmoney_concept_membership_status.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qq_bot.entity_mapping_quality import validate_entity_mapping

OUTPUTS = ROOT / "outputs"
DATA = ROOT / "data"

MEMBERSHIP_CSV = OUTPUTS / "eastmoney_concept_membership.csv"
BOARD_MEMBERS_CSV = OUTPUTS / "eastmoney_concept_board_members.csv"
BOARD_SUMMARY_CSV = OUTPUTS / "eastmoney_concept_board_summary.csv"
STATUS_JSON = OUTPUTS / "eastmoney_concept_membership_status.json"
QUALITY_STATUS_JSON = OUTPUTS / "entity_mapping_quality_status.json"

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})


THEME_ALIASES = [
    (("CPO", "光模块", "光通信模块"), "CPO/光模块"),
    (("PCB", "印制电路板", "铜缆高速连接", "高速铜连接", "高速连接器", "覆铜板"), "PCB/高速铜缆"),
    (("被动元件", "MLCC", "电容", "电感"), "被动元件/MLCC"),
    (("人形机器人", "机器人执行器", "减速器", "机器人概念"), "人形机器人"),
    (("半导体设备", "光刻机", "先进封装", "芯片设备"), "半导体设备"),
    (("半导体材料", "光刻胶", "硅片", "第三代半导体", "氮化镓"), "半导体材料"),
    (("存储芯片", "HBM", "DRAM", "存储器"), "存储/半导体分销"),
    (("液冷服务器", "算力租赁", "数据中心", "东数西算", "云计算"), "算力/液冷"),
    (("消费电子", "AI手机", "AI眼镜", "MR", "苹果概念"), "消费电子/AI硬件"),
    (("锂电池", "固态电池", "钠离子电池", "动力电池", "储能"), "锂电池"),
    (("光伏", "HJT", "BC电池", "逆变器"), "光伏/逆变器"),
    (("有色", "小金属", "稀土", "铜", "铝", "锂矿"), "有色金属"),
    (("低空经济", "军工", "无人机", "商业航天", "卫星导航"), "军工/低空经济"),
    (("证券", "互联网金融", "金融科技"), "证券/金融科技"),
    (("创新药", "CXO", "CRO", "医药电商", "细胞免疫治疗"), "创新药/CXO"),
    (("工业母机", "高端装备", "数控机床"), "工业母机/高端装备"),
    (("食品饮料", "白酒", "乳业", "预制菜"), "新消费/食品饮料"),
    (("AI应用", "多模态AI", "传媒", "短剧", "游戏"), "AI应用/传媒"),
    (("磁性材料", "金属新材料", "玻纤制造", "玻璃玻纤", "培育钻石", "新材料"), "新材料"),
    (("安防概念", "超清视频", "国产芯片"), "安防/国产芯片"),
    (("页岩气", "资源开采概念", "稀缺资源"), "资源品"),
]

INDEX_WORDS = (
    "HS300",
    "MSCI",
    "富时",
    "标普",
    "中证",
    "上证",
    "深证",
    "创业板",
    "融资融券",
    "沪股通",
    "深股通",
    "AH股",
)
STYLE_WORDS = (
    "基金重仓",
    "股权激励",
    "融资融券",
    "标准普尔",
    "富时罗素",
    "MSCI",
    "深股通",
    "沪股通",
    "深成500",
    "创业成份",
    "创业板综",
    "中证500",
    "深证100",
    "百元股",
    "大盘股",
    "中盘股",
    "小盘股",
    "大盘成长",
    "中盘成长",
    "小盘成长",
    "大盘价值",
    "中盘价值",
    "小盘价值",
    "趋势股",
    "题材股",
    "周期股",
    "权重股",
    "行业龙头",
    "东方财富热股",
    "科技风格",
    "消费风格",
    "先进制造风格",
    "百日新高",
    "历史新高",
    "近期新高",
    "养老金",
    "转债标的",
    "ST股",
    "破增发价股",
    "央国企改革",
    "昨日涨停",
    "昨日连板",
    "昨日首板",
    "昨日高换手",
    "昨日高振幅",
    "最近多板",
    "昨日打二板以上表现",
    "QFII重仓",
    "机构重仓",
    "证金持股",
    "低价股",
    "超跌股",
    "破净股",
    "长期破净",
    "价值股",
)
EVENT_PATTERN = re.compile(r"20\d{2}(年报|一季报|半年报|三季报).*(预增|预减|扭亏|续亏|略增|略减)")
REGION_PATTERN = re.compile(r"(北京|上海|深圳|广东|浙江|江苏|山东|福建|安徽|湖南|湖北|河南|河北|江西|四川|重庆|贵州|云南|广西|海南|辽宁|吉林|黑龙江|内蒙古|新疆|西藏|甘肃|青海|宁夏|陕西|山西|天津)板块")
GENERIC_THEME_NAMES = {
    "电子",
    "元件",
    "专用设备",
    "能源及重型设备",
    "机械设备",
    "基础化工",
    "计算机",
    "计算机设备",
    "其他计算机设备",
    "通信",
    "通信设备",
    "电力设备",
    "家用电器",
    "建筑材料",
    "房地产",
    "银行",
}


def clean_code(value: object) -> str:
    text = str(value or "").strip()
    if "." in text and text.replace(".", "", 1).isdigit():
        text = text.split(".")[0]
    return text.zfill(6) if text.isdigit() else text


def read_symbols(limit: int | None = None, symbols: list[str] | None = None, only_watchlist: bool = False) -> pd.DataFrame:
    if symbols:
        return pd.DataFrame({"stock_code": [clean_code(code) for code in symbols]})

    basics_path = DATA / "stock_basic_cache.csv"
    if not basics_path.exists():
        raise FileNotFoundError(f"missing {basics_path}")
    basics = pd.read_csv(basics_path, dtype={"stock_code": str}, low_memory=False)
    basics["stock_code"] = basics["stock_code"].map(clean_code)

    if only_watchlist:
        pools: list[str] = []
        for path in [OUTPUTS / "unified_watchlist.csv", OUTPUTS / "final_watchlist.csv", OUTPUTS / "chan_structure_scores.csv"]:
            if not path.exists():
                continue
            df = pd.read_csv(path, dtype={"stock_code": str}, low_memory=False)
            if "stock_code" in df.columns:
                pools.extend(df["stock_code"].map(clean_code).dropna().tolist())
        wanted = set(pools)
        basics = basics[basics["stock_code"].isin(wanted)]

    basics = basics.drop_duplicates("stock_code")
    if limit:
        basics = basics.head(limit)
    return basics[["stock_code", *[c for c in ["stock_name", "industry", "sector"] if c in basics.columns]]]


def classify_board(name: str) -> str:
    if not name:
        return "other"
    if any(word in name for word in STYLE_WORDS) or EVENT_PATTERN.search(name):
        return "style"
    if REGION_PATTERN.search(name) or name.endswith("板块"):
        return "region"
    if any(word in name for word in INDEX_WORDS) or name.endswith("_"):
        return "index"
    if name.endswith(("Ⅱ", "Ⅲ", "II", "III")) or name in {"食品饮料", "银行", "证券", "保险", "房地产", "煤炭行业", "有色金属", "半导体"}:
        return "industry"
    if "概念" in name or "经济" in name or "电池" in name or "机器人" in name or "芯片" in name or "算力" in name or "光模块" in name:
        return "concept"
    return "concept"


def normalize_theme(board_names: list[str], fallback: str = "") -> str:
    text = " ".join(board_names)
    for keywords, alias in THEME_ALIASES:
        if any(keyword in text for keyword in keywords):
            return alias
    for name in board_names:
        if (
            name
            and name not in GENERIC_THEME_NAMES
            and classify_board(name) == "concept"
            and not any(word in name for word in INDEX_WORDS)
        ):
            return name
    return fallback or "未分类"


def rebuild_membership_from_members(selected: pd.DataFrame, members: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Re-apply local board classification and aliases without hitting Eastmoney again."""
    if members.empty:
        return pd.DataFrame(), pd.DataFrame()

    basics = selected.copy()
    basics["stock_code"] = basics["stock_code"].map(clean_code)
    meta_by_code = basics.drop_duplicates("stock_code").set_index("stock_code").to_dict("index")

    refreshed_rows: list[dict[str, Any]] = []
    refreshed_members: list[dict[str, Any]] = []
    members = members.copy()
    members["stock_code"] = members["stock_code"].map(clean_code)
    members["board_name"] = members["board_name"].astype(str)
    members["board_type"] = members["board_name"].map(classify_board)

    for code, sub in members.groupby("stock_code", sort=True):
        meta = meta_by_code.get(code, {})
        cached_names = sub["stock_name"].dropna().astype(str).head(1).tolist() if "stock_name" in sub.columns else []
        stock_name = meta.get("stock_name") or (cached_names[0] if cached_names else "")
        industry = meta.get("industry", "")
        board_names = sub["board_name"].dropna().astype(str).tolist()
        concept_names = sub.loc[sub["board_type"] == "concept", "board_name"].dropna().astype(str).tolist()
        region_names = sub.loc[sub["board_type"] == "region", "board_name"].dropna().astype(str).tolist()
        index_names = sub.loc[sub["board_type"] == "index", "board_name"].dropna().astype(str).tolist()
        industry_names = sub.loc[sub["board_type"] == "industry", "board_name"].dropna().astype(str).tolist()
        primary_theme = normalize_theme(concept_names or board_names, industry)
        fetched_values = sub.get("fetched_at", pd.Series(dtype=str)).dropna().astype(str).tolist()
        fetched_at = fetched_values[0] if fetched_values else datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        refreshed_rows.append(
            {
                "stock_code": code,
                "stock_name": stock_name,
                "primary_theme": primary_theme,
                "concept_tags": "|".join(concept_names),
                "industry_boards": "|".join(industry_names),
                "region_boards": "|".join(region_names),
                "index_boards": "|".join(index_names),
                "all_boards": "|".join(board_names),
                "board_codes": "|".join(sub["board_code"].dropna().astype(str).tolist()),
                "board_count": len(sub),
                "source": "eastmoney.slist",
                "fetched_at": fetched_at,
            }
        )
        for row in sub.to_dict("records"):
            row["stock_name"] = stock_name
            row["primary_theme"] = primary_theme
            row["fetched_at"] = fetched_at
            refreshed_members.append(row)

    return pd.DataFrame(refreshed_rows), pd.DataFrame(refreshed_members)


def em_get(url: str, *, params: dict[str, Any], interval: float, timeout: int = 15) -> requests.Response:
    if interval > 0:
        time.sleep(interval + random.uniform(0.05, 0.25))
    return SESSION.get(url, params=params, headers={"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"}, timeout=timeout)


def fetch_concept_blocks(code: str, interval: float) -> list[dict[str, Any]]:
    market_code = 1 if code.startswith(("6", "9")) else 0
    params = {
        "fltt": "2",
        "invt": "2",
        "secid": f"{market_code}.{code}",
        "spt": "3",
        "pi": "0",
        "pz": "200",
        "po": "1",
        "fields": "f12,f14,f3,f128",
    }
    response = em_get("https://push2.eastmoney.com/api/qt/slist/get", params=params, interval=interval)
    response.raise_for_status()
    payload = response.json()
    diff = (payload.get("data") or {}).get("diff") or {}
    items = diff.values() if isinstance(diff, dict) else diff
    boards: list[dict[str, Any]] = []
    for item in items or []:
        name = str(item.get("f14") or "").strip()
        board_code = str(item.get("f12") or "").strip()
        if not name or not board_code:
            continue
        boards.append(
            {
                "board_code": board_code,
                "board_name": name,
                "board_type": classify_board(name),
                "board_change_pct": item.get("f3", None),
                "lead_stock": item.get("f128", ""),
            }
        )
    return boards


def load_existing() -> tuple[pd.DataFrame, pd.DataFrame]:
    membership = pd.read_csv(MEMBERSHIP_CSV, dtype={"stock_code": str}, low_memory=False) if MEMBERSHIP_CSV.exists() else pd.DataFrame()
    members = pd.read_csv(BOARD_MEMBERS_CSV, dtype={"stock_code": str, "board_code": str}, low_memory=False) if BOARD_MEMBERS_CSV.exists() else pd.DataFrame()
    if not membership.empty:
        membership["stock_code"] = membership["stock_code"].map(clean_code)
    if not members.empty:
        members["stock_code"] = members["stock_code"].map(clean_code)
    return membership, members


def select_refresh_targets(
    selected: pd.DataFrame,
    existing_membership: pd.DataFrame,
    *,
    now: datetime,
    max_age_days: int,
    refresh_limit: int,
    no_resume: bool,
) -> list[str]:
    selected_codes = [code for code in selected["stock_code"].map(clean_code).tolist() if code]
    if no_resume or existing_membership.empty:
        return selected_codes[: max(0, int(refresh_limit)) or None]

    existing = existing_membership.copy()
    existing["stock_code"] = existing["stock_code"].map(clean_code)
    existing["_fetched_at"] = pd.to_datetime(existing.get("fetched_at", ""), errors="coerce")
    latest = existing.sort_values("_fetched_at").drop_duplicates("stock_code", keep="last")
    by_code = latest.set_index("stock_code")["_fetched_at"].to_dict()
    cutoff = pd.Timestamp(now - timedelta(days=max(0, int(max_age_days))))
    missing = [code for code in selected_codes if code not in by_code]
    stale = sorted(
        (code for code in selected_codes if code in by_code and (pd.isna(by_code[code]) or by_code[code] < cutoff)),
        key=lambda code: (pd.Timestamp.min if pd.isna(by_code[code]) else by_code[code], code),
    )
    targets = missing + stale
    limit = max(0, int(refresh_limit))
    return targets[:limit] if limit else targets


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def write_outputs(membership: pd.DataFrame, members: pd.DataFrame, status: dict[str, Any]) -> dict[str, Any]:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    membership = membership.drop_duplicates("stock_code", keep="last").sort_values("stock_code")
    members = members.drop_duplicates(["stock_code", "board_code"], keep="last").sort_values(["board_name", "stock_code"])
    membership_temp = MEMBERSHIP_CSV.with_suffix(MEMBERSHIP_CSV.suffix + ".candidate")
    members_temp = BOARD_MEMBERS_CSV.with_suffix(BOARD_MEMBERS_CSV.suffix + ".candidate")
    summary_temp = BOARD_SUMMARY_CSV.with_suffix(BOARD_SUMMARY_CSV.suffix + ".candidate")
    membership.to_csv(membership_temp, index=False, encoding="utf-8-sig")
    members.to_csv(members_temp, index=False, encoding="utf-8-sig")
    if not members.empty:
        summary = (
            members.groupby(["board_code", "board_name", "board_type"])
            .agg(stock_count=("stock_code", "nunique"), lead_stock=("lead_stock", "first"), board_change_pct=("board_change_pct", "first"))
            .reset_index()
            .sort_values(["stock_count", "board_name"], ascending=[False, True])
        )
        summary.to_csv(summary_temp, index=False, encoding="utf-8-sig")
    quality = validate_entity_mapping(
        DATA / "stock_basic_cache.csv",
        membership_temp,
        members_temp,
        now=datetime.now(),
        max_age_days=3,
    )
    quality["published"] = quality["status"] != "failed"
    if quality["published"]:
        os.replace(membership_temp, MEMBERSHIP_CSV)
        os.replace(members_temp, BOARD_MEMBERS_CSV)
        if summary_temp.exists():
            os.replace(summary_temp, BOARD_SUMMARY_CSV)
    else:
        membership_temp.unlink(missing_ok=True)
        members_temp.unlink(missing_ok=True)
        summary_temp.unlink(missing_ok=True)
        status = {**status, "complete": False, "quality_reasons": quality["reasons"]}
    _atomic_write_json(STATUS_JSON, status)
    _atomic_write_json(QUALITY_STATUS_JSON, quality)
    return quality


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import Eastmoney real concept board membership.")
    parser.add_argument("--symbols", nargs="*", default=[], help="Specific six-digit stock codes.")
    parser.add_argument("--limit", type=int, default=0, help="Limit stock count; 0 means all selected symbols.")
    parser.add_argument("--only-watchlist", action="store_true", help="Only import watchlist / chan candidate symbols.")
    parser.add_argument("--interval", type=float, default=0.65, help="Minimum sleep before each Eastmoney request.")
    parser.add_argument("--no-resume", action="store_true", help="Ignore existing membership cache.")
    parser.add_argument("--flush-every", type=int, default=50, help="Persist progress every N fetched stocks.")
    parser.add_argument("--normalize-only", action="store_true", help="Rebuild local aliases/types from cached board rows without network requests.")
    parser.add_argument("--max-age-days", type=int, default=3, help="Refresh membership rows older than this many days.")
    parser.add_argument("--refresh-limit", type=int, default=500, help="Maximum missing or stale stocks refreshed per run; 0 means unlimited.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    selected = read_symbols(args.limit or None, args.symbols, args.only_watchlist)
    existing_membership, existing_members = load_existing()
    if args.normalize_only:
        membership, members = rebuild_membership_from_members(selected, existing_members)
        if not existing_membership.empty:
            existing_membership = existing_membership.copy()
            existing_membership["stock_code"] = existing_membership["stock_code"].map(clean_code)
            rebuilt_codes = set(membership["stock_code"].map(clean_code)) if not membership.empty else set()
            missing_membership = existing_membership[~existing_membership["stock_code"].isin(rebuilt_codes)]
            if not missing_membership.empty:
                membership = pd.concat([membership, missing_membership], ignore_index=True)
        selected_codes = set(selected["stock_code"].map(clean_code))
        rebuilt_codes = set(membership["stock_code"].map(clean_code)) if not membership.empty else set()
        empty_board_codes = sorted(selected_codes - rebuilt_codes)
        if empty_board_codes:
            fallback_rows: list[dict[str, Any]] = []
            selected_meta = selected.copy()
            selected_meta["stock_code"] = selected_meta["stock_code"].map(clean_code)
            selected_by_code = selected_meta.drop_duplicates("stock_code").set_index("stock_code").to_dict("index")
            fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for code in empty_board_codes:
                meta = selected_by_code.get(code, {})
                fallback = meta.get("industry") or meta.get("sector") or "未分类"
                fallback_rows.append(
                    {
                        "stock_code": code,
                        "stock_name": meta.get("stock_name", ""),
                        "primary_theme": fallback,
                        "concept_tags": "",
                        "industry_boards": "",
                        "region_boards": "",
                        "index_boards": "",
                        "all_boards": "",
                        "board_codes": "",
                        "board_count": 0,
                        "source": "eastmoney.slist",
                        "fetched_at": fetched_at,
                    }
                )
            membership = pd.concat([membership, pd.DataFrame(fallback_rows)], ignore_index=True)
        status = {
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "selected_count": int(len(selected)),
            "cached_before": int(len(existing_membership)),
            "fetched_this_run": 0,
            "membership_rows": int(len(membership.drop_duplicates("stock_code"))) if not membership.empty else 0,
            "board_member_rows": int(len(members.drop_duplicates(["stock_code", "board_code"]))) if not members.empty else 0,
            "errors": [],
            "complete": True,
            "mode": "normalize-only",
        }
        write_outputs(membership, members, status)
        print(f"标准化完成：股票 {status['membership_rows']} 只，关系 {status['board_member_rows']} 条，未请求网络")
        return 0
    targets = select_refresh_targets(
        selected,
        existing_membership,
        now=datetime.now(),
        max_age_days=max(0, int(args.max_age_days)),
        refresh_limit=max(0, int(args.refresh_limit)),
        no_resume=bool(args.no_resume),
    )
    done = set(existing_membership["stock_code"].map(clean_code)) - set(targets) if not existing_membership.empty else set()

    rows: list[dict[str, Any]] = [] if args.no_resume else existing_membership.to_dict("records")
    member_rows: list[dict[str, Any]] = [] if args.no_resume else existing_members.to_dict("records")
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    errors: list[dict[str, str]] = []

    print(f"待导入 {len(targets)} 只，已缓存 {len(done)} 只，interval={args.interval}s")
    fetched = 0
    for idx, code in enumerate(targets, 1):
        meta = selected[selected["stock_code"] == code].head(1).to_dict("records")
        stock_name = meta[0].get("stock_name", "") if meta else ""
        industry = meta[0].get("industry", "") if meta else ""
        try:
            boards = fetch_concept_blocks(code, args.interval)
        except Exception as exc:  # noqa: BLE001
            errors.append({"stock_code": code, "error": f"{type(exc).__name__}: {exc}"})
            continue

        rows = [row for row in rows if clean_code(row.get("stock_code")) != code]
        member_rows = [row for row in member_rows if clean_code(row.get("stock_code")) != code]

        board_names = [b["board_name"] for b in boards]
        concept_names = [b["board_name"] for b in boards if b["board_type"] == "concept"]
        region_names = [b["board_name"] for b in boards if b["board_type"] == "region"]
        index_names = [b["board_name"] for b in boards if b["board_type"] == "index"]
        industry_names = [b["board_name"] for b in boards if b["board_type"] == "industry"]
        primary_theme = normalize_theme(concept_names or board_names, industry)
        fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        rows.append(
            {
                "stock_code": code,
                "stock_name": stock_name,
                "primary_theme": primary_theme,
                "concept_tags": "|".join(concept_names),
                "industry_boards": "|".join(industry_names),
                "region_boards": "|".join(region_names),
                "index_boards": "|".join(index_names),
                "all_boards": "|".join(board_names),
                "board_codes": "|".join(b["board_code"] for b in boards),
                "board_count": len(boards),
                "source": "eastmoney.slist",
                "fetched_at": fetched_at,
            }
        )
        for board in boards:
            member_rows.append(
                {
                    "stock_code": code,
                    "stock_name": stock_name,
                    "primary_theme": primary_theme,
                    "fetched_at": fetched_at,
                    **board,
                }
            )

        fetched += 1
        if idx % 10 == 0 or idx == len(targets):
            print(f"[progress] {idx}/{len(targets)} fetched={fetched} latest={code} boards={len(boards)} theme={primary_theme}")
        if args.flush_every and idx % args.flush_every == 0:
            status = {
                "started_at": started_at,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "selected_count": int(len(selected)),
                "cached_before": int(len(done)),
                "fetched_this_run": int(fetched),
                "errors": errors[-50:],
                "complete": False,
            }
            write_outputs(pd.DataFrame(rows), pd.DataFrame(member_rows), status)

    status = {
        "started_at": started_at,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "selected_count": int(len(selected)),
        "cached_before": int(len(done)),
        "fetched_this_run": int(fetched),
        "membership_rows": int(len(pd.DataFrame(rows).drop_duplicates("stock_code"))) if rows else 0,
        "board_member_rows": int(len(pd.DataFrame(member_rows).drop_duplicates(["stock_code", "board_code"]))) if member_rows else 0,
        "errors": errors[-100:],
        "complete": not errors and len(targets) == fetched,
    }
    write_outputs(pd.DataFrame(rows), pd.DataFrame(member_rows), status)
    print(f"导入完成：本次 {fetched} 只，累计 {status['membership_rows']} 只，关系 {status['board_member_rows']} 条")
    if errors:
        print(f"[warn] errors={len(errors)}，详见 {STATUS_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
