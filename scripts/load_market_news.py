"""加载每日 A 股重大消息。

规则：
1. 如果存在 data/daily_news_YYYY-MM-DD.md，读取它作为今日重大消息；
2. 如果不存在，尝试自动抓取公开财经快讯；
3. 如果自动抓取失败，返回人工补充提示；
4. 可作为命令行工具，也可被日报 shell 脚本调用。
"""

from __future__ import annotations

import argparse
import json
import traceback
from datetime import date
from pathlib import Path

from fetch_market_news import fetch_market_news

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
STATUS_JSON = OUTPUT_DIR / "market_news_load_status.json"
FETCH_STATUS_JSON = OUTPUT_DIR / "market_news_fetch_status.json"


def load_market_news(day: str) -> str:
    """读取指定日期的重大消息，手工文件优先，缺失时自动抓取。"""

    news_path = DATA_DIR / f"daily_news_{day}.md"
    if news_path.exists():
        write_status(
            {
                "target_date": day,
                "success": True,
                "mode": "manual_file",
                "manual_file": str(news_path),
                "auto_fetch_attempted": False,
                "project_boundary": boundary_flags(),
            }
        )
        return news_path.read_text(encoding="utf-8")

    try:
        content, fetch_status = fetch_market_news(day, limit=8, timeout=10)
        write_json(FETCH_STATUS_JSON, fetch_status)
        write_status(
            {
                "target_date": day,
                "success": bool(fetch_status.get("success")),
                "mode": "auto_fetch" if fetch_status.get("success") else "fallback_prompt",
                "manual_file": str(news_path),
                "auto_fetch_attempted": True,
                "item_count": int(fetch_status.get("item_count") or 0),
                "auto_fetch_status": fetch_status,
                "project_boundary": boundary_flags(),
            }
        )
        if fetch_status.get("success"):
            write_generated_daily_news(day, content)
            return content
    except Exception as exc:  # noqa: BLE001 - 新闻抓取失败不能影响日报主流程。
        write_status(
            {
                "target_date": day,
                "success": False,
                "mode": "fallback_prompt",
                "manual_file": str(news_path),
                "auto_fetch_attempted": True,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=4),
                "project_boundary": boundary_flags(),
            }
        )

    return "\n".join(
        [
            "# 今日A股重大消息",
            "",
            "今日重大消息文件缺失，请人工补充。",
            "",
            "请在以下路径创建文件：",
            "",
            f"`{news_path}`",
            "",
            "建议参考 `data/daily_news_example.md` 的结构填写：政策消息、行业消息、公司公告、海外催化、风险事件。",
        ]
    )


def boundary_flags() -> dict[str, bool]:
    """记录项目边界，便于状态文件审计。"""

    return {
        "modify_sequoia_core": False,
        "write_sequoia_db": False,
        "auto_trading": False,
        "live_order": False,
    }


def write_status(status: dict) -> None:
    """写入新闻加载状态；失败时不阻塞日报。"""

    write_json(STATUS_JSON, status)


def write_json(path: Path, payload: dict) -> None:
    """写入 JSON；失败时不阻塞日报。"""

    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def write_generated_daily_news(day: str, content: str) -> None:
    """把自动整理后的重大消息写入 data，供后续日报直接复用。"""

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        news_path = DATA_DIR / f"daily_news_{day}.md"
        if not news_path.exists():
            news_path.write_text(content, encoding="utf-8")
    except Exception:
        pass


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="加载每日 A 股重大消息 Markdown")
    parser.add_argument("--date", default=date.today().isoformat(), help="日期，格式 YYYY-MM-DD")
    parser.add_argument("--output", help="可选：把结果写入指定文件")
    return parser.parse_args()


def main() -> int:
    """命令行入口。"""
    args = parse_args()
    content = load_market_news(args.date)
    if args.output:
        output_path = Path(args.output).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
