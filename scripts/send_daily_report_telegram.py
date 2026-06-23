#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发送稳定版 A股日报 Telegram 通知。

本脚本只读取本地日报产物并调用 Telegram Bot API 发送消息和 Word 附件。
不修改 Sequoia-X 核心代码，不写数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="发送 A股稳定日报 Telegram 通知")
    parser.add_argument("--date", default=date.today().isoformat(), help="报告日期 YYYY-MM-DD")
    parser.add_argument("--target-date", default="", help="行情最新有效交易日 YYYY-MM-DD")
    parser.add_argument("--docx", required=True, help="Word 日报路径")
    parser.add_argument("--status-output", default=str(OUTPUT_DIR / "telegram_stable_daily_status.json"), help="状态 JSON 输出路径")
    parser.add_argument("--dry-run", action="store_true", help="只生成消息预览和状态文件，不实际发送 Telegram")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    """安全读取 JSON。"""

    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {}


def read_csv(path: Path) -> pd.DataFrame:
    """安全读取 CSV。"""

    try:
        if path.exists():
            return pd.read_csv(path, dtype={"stock_code": str}).fillna("")
    except Exception:
        return pd.DataFrame()
    return pd.DataFrame()


def clean_text(value: Any, max_len: int = 120) -> str:
    """清理 Telegram 消息中的多余空格和过长文本。"""

    text = str(value or "").replace("\n", " ").strip()
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def load_market_summary(target_date: str) -> tuple[str, str]:
    """读取行情最新有效交易日和 market regime。"""

    freshness = read_json(OUTPUT_DIR / "data_freshness.json")
    observation = read_json(OUTPUT_DIR / "daily_strategy_observation.json")
    cache = freshness.get("full_market_cache") or {}
    latest_date = target_date or cache.get("latest_trade_date") or freshness.get("latest_trade_date") or "未知"
    market = observation.get("market") or {}
    regime = market.get("market_regime") or "未知"
    return str(latest_date), str(regime)


def count_professional_levels() -> tuple[int, int]:
    """统计 professional A/B 数量。"""

    df = read_csv(OUTPUT_DIR / "professional_signals.csv")
    if df.empty or "professional_level" not in df.columns:
        return 0, 0
    levels = df["professional_level"].astype(str)
    return int((levels == "A 级重点观察").sum()), int((levels == "B 级普通观察").sum())


def unified_watchlist_lines(max_rows: int = 10) -> list[str]:
    """生成综合严选观察池 Top10 简表。"""

    df = read_csv(OUTPUT_DIR / "unified_watchlist.csv")
    if df.empty:
        return ["暂无综合严选观察池。"]
    if "unified_watchlist_score" in df.columns:
        df["unified_watchlist_score"] = pd.to_numeric(df["unified_watchlist_score"], errors="coerce").fillna(0)
        df = df.sort_values("unified_watchlist_score", ascending=False)
    lines: list[str] = []
    for idx, row in df.head(max_rows).iterrows():
        rank = row.get("position_rank") or len(lines) + 1
        code = row.get("stock_code", "")
        name = row.get("stock_name", "")
        score = pd.to_numeric(row.get("unified_watchlist_score", 0), errors="coerce")
        level = row.get("professional_level", "")
        weight = pd.to_numeric(row.get("simulated_weight", 0), errors="coerce")
        lines.append(f"{int(rank)}. {name}({code}) 分{float(score):.1f} {level} 权重{float(weight) * 100:.0f}%")
    return lines or ["暂无综合严选观察池。"]


def extract_news_top3(report_date: str) -> list[str]:
    """从结构化重大消息中抽取前 3 条。"""

    candidates = [
        DATA_DIR / f"daily_news_{report_date}.md",
        OUTPUT_DIR / f"market_news_{report_date}.md",
    ]
    lines: list[str] = []
    for path in candidates:
        if not path.exists():
            continue
        current_category = ""
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            text = raw.strip()
            if text.startswith("## ") and text.lstrip("#").strip() in {"政策消息", "行业消息", "公司公告", "海外催化", "风险事件"}:
                current_category = text.lstrip("#").strip()
                continue
            if re.match(r"^\d+\.\s+\*\*", text):
                title = text.split(". ", 1)[1].replace("**", "")
                lines.append(f"{current_category}：{clean_text(title, 80)}")
            if len(lines) >= 3:
                return lines
    return lines or ["暂无结构化重大消息。"]


def build_message(report_date: str, target_date: str, docx_path: Path) -> str:
    """生成 Telegram 文本消息。"""

    latest_date, market_regime = load_market_summary(target_date)
    pro_a, pro_b = count_professional_levels()
    watchlist = unified_watchlist_lines()
    news = extract_news_top3(report_date)
    parts = [
        f"A股稳定日报已生成：{report_date}",
        f"行情最新有效交易日：{latest_date}",
        f"Market regime：{market_regime}",
        f"Professional A/B 数量：A={pro_a}，B={pro_b}",
        "",
        "综合严选观察池 Top10：",
        *watchlist,
        "",
        "重大消息摘要前 3 条：",
        *[f"- {item}" for item in news],
        "",
        f"Word 日报路径：{docx_path}",
        "",
        "声明：仅用于模型观察和研究复盘，不构成投资建议；不做自动交易，不做实盘下单。",
    ]
    return "\n".join(parts)


def telegram_request(method: str, data: dict[str, Any], files: dict[str, Any] | None = None) -> requests.Response:
    """调用 Telegram Bot API。"""

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("缺少环境变量 TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/{method}"
    proxies = {}
    if os.environ.get("HTTPS_PROXY"):
        proxies["https"] = os.environ["HTTPS_PROXY"]
    if os.environ.get("HTTP_PROXY"):
        proxies["http"] = os.environ["HTTP_PROXY"]
    response = requests.post(url, data=data, files=files, timeout=60, proxies=proxies or None)
    response.raise_for_status()
    return response


def write_status(path: Path, payload: dict[str, Any]) -> None:
    """写入发送状态。"""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    """主入口。"""

    args = parse_args()
    status_path = Path(args.status_output).resolve()
    docx_path = Path(args.docx).resolve()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    status: dict[str, Any] = {
        "report_date": args.date,
        "target_date": args.target_date,
        "docx": str(docx_path),
        "success": False,
        "message_sent": False,
        "document_sent": False,
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
        },
    }
    try:
        if not docx_path.exists():
            raise FileNotFoundError(f"Word 日报不存在：{docx_path}")
        message = build_message(args.date, args.target_date, docx_path)
        status["message_preview"] = message
        if args.dry_run:
            status["success"] = True
            status["dry_run"] = True
            write_status(status_path, status)
            print("Telegram dry-run 完成，未实际发送。")
            return 0
        if not chat_id:
            raise RuntimeError("缺少环境变量 TELEGRAM_CHAT_ID")
        msg_resp = telegram_request("sendMessage", {"chat_id": chat_id, "text": message})
        status["message_sent"] = True
        status["message_response"] = msg_resp.json()
        with docx_path.open("rb") as file_obj:
            doc_resp = telegram_request(
                "sendDocument",
                {
                    "chat_id": chat_id,
                    "caption": f"A股稳定日报 {args.date}（不构成投资建议）",
                },
                files={"document": (docx_path.name, file_obj, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        status["document_sent"] = True
        status["document_response"] = doc_resp.json()
        status["success"] = True
        write_status(status_path, status)
        print(f"Telegram 日报推送成功：{docx_path}")
        return 0
    except Exception as exc:  # noqa: BLE001 - 推送失败由外层流水线记录，不影响本地日报生成。
        status["error"] = f"{type(exc).__name__}: {exc}"
        write_status(status_path, status)
        print(f"Telegram 日报推送失败：{status['error']}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
