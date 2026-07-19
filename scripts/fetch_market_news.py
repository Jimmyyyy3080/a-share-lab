#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动抓取每日 A股重大消息。

本脚本只抓取公开财经快讯并写入 outputs 下的 Markdown/JSON，
不修改 Sequoia-X 核心代码，不写入数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import traceback
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"
STATUS_JSON = OUTPUT_DIR / "market_news_fetch_status.json"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
NEWS_CATEGORIES = ["政策消息", "行业消息", "公司公告", "海外催化", "风险事件"]
CATEGORIZATION_PRIORITY = ["风险事件", "公司公告", "海外催化", "政策消息", "行业消息"]
MAX_ITEMS_PER_CATEGORY = 2
CATEGORY_KEYWORDS = {
    "风险事件": [
        "风险",
        "退市",
        "处罚",
        "立案",
        "监管",
        "警示",
        "暴雷",
        "违约",
        "亏损",
        "下调",
        "召回",
        "停产",
        "调查",
    ],
    "公司公告": [
        "公告",
        "披露",
        "停牌",
        "复牌",
        "增持",
        "减持",
        "回购",
        "中标",
        "签订",
        "业绩",
        "重组",
        "并购",
        "定增",
    ],
    "海外催化": [
        "美联储",
        "美国",
        "纳斯达克",
        "道指",
        "标普",
        "英伟达",
        "特斯拉",
        "苹果",
        "欧洲",
        "英国",
        "德国",
        "法国",
        "日本",
        "韩国",
        "印度",
        "海外",
        "美元",
        "原油",
        "黄金",
    ],
    "政策消息": [
        "国务院",
        "国家统计局",
        "央行",
        "证监会",
        "发改委",
        "工信部",
        "财政部",
        "商务部",
        "政策",
        "印发",
        "通知",
        "会议",
        "同比",
        "社融",
        "CPI",
        "PMI",
    ],
    "行业消息": [
        "概念",
        "板块",
        "行业",
        "芯片",
        "半导体",
        "机器人",
        "AI",
        "人工智能",
        "新能源",
        "汽车",
        "医药",
        "消费",
        "地产",
        "算力",
        "存储",
    ],
}
THEME_KEYWORDS = {
    "半导体设备": ["半导体设备", "半导体", "芯片", "晶圆", "光刻", "刻蚀", "薄膜", "封测", "先进封装", "存储芯片", "HBM"],
    "AI算力": ["AI", "人工智能", "大模型", "算力", "服务器", "数据中心", "GPU", "英伟达", "模型"],
    "机器人": ["机器人", "具身", "无人", "自动驾驶", "智能制造"],
    "新能源车": ["新能源汽车", "汽车", "电动车", "特斯拉", "智驾", "FSD", "充电"],
    "新能源电力": ["光伏", "风电", "储能", "绿电", "新能源", "电池", "锂电", "铜箔"],
    "消费服务": ["消费", "零售", "服务业", "旅游", "餐饮", "电商"],
    "地产链": ["地产", "商品房", "建筑", "玻璃", "基板", "家居"],
    "医药生物": ["医药", "生物", "创新药", "医疗", "科兴", "疫苗"],
    "金融宏观": ["央行", "社融", "CPI", "PMI", "财政", "利率", "服务业生产指数", "统计局"],
}
THEME_STOCK_HINTS = {
    "半导体设备": ["北方华创", "骄成超声", "深南电路", "中微公司", "拓荆科技", "华海清科"],
    "AI算力": ["深南电路", "工业富联", "中际旭创", "新易盛", "沪电股份"],
    "机器人": ["骄成超声", "埃斯顿", "汇川技术", "绿的谐波"],
    "新能源车": ["比亚迪", "拓普集团", "银轮股份", "和胜股份"],
    "新能源电力": ["阳光电源", "宁德时代", "亨通股份", "中科三环"],
    "地产链": ["北玻股份", "旗滨集团", "彩虹股份"],
    "医药生物": ["通化金马", "恒瑞医药", "药明康德"],
}
POSITIVE_KEYWORDS = ["增长", "加快", "上涨", "涨停", "走强", "中标", "增资", "回购", "获批", "发布", "上线", "突破", "扩产"]
NEGATIVE_KEYWORDS = ["下降", "下滑", "亏损", "退市", "警报", "处罚", "调查", "风险", "违约", "短缺", "下调", "误导", "召回"]
NEWS_CACHE_ITEM_FIELDS = (
    "source",
    "source_id",
    "time",
    "title",
    "summary",
    "url",
    "related_stocks",
    "category",
    "impact_direction",
    "themes",
)
NEWS_CACHE_SOURCE_FIELDS = ("source", "success", "fetched_count", "matched_count", "http_status")
NEWS_SOURCE_IDS = {
    "东方财富7x24快讯": "eastmoney_fast_news",
    "新浪财经滚动新闻": "sina_finance_roll",
}


def _sanitize_news_item(item: dict[str, Any]) -> dict[str, Any]:
    cleaned = {field: item.get(field) for field in NEWS_CACHE_ITEM_FIELDS if field in item}
    if not cleaned.get("source_id"):
        cleaned["source_id"] = NEWS_SOURCE_IDS.get(
            str(cleaned.get("source") or ""),
            "unknown_news_source",
        )
    return cleaned


def _sanitize_source_status(item: dict[str, Any]) -> dict[str, Any]:
    return {field: item.get(field) for field in NEWS_CACHE_SOURCE_FIELDS if field in item}


def build_news_cache_payload(
    day: str,
    items: list[dict[str, Any]],
    source_status: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the public, credential-free JSON sidecar payload."""

    return {
        "schema_version": "1.0",
        "target_date": day,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "items": [_sanitize_news_item(item) for item in items],
        "sources": [_sanitize_source_status(item) for item in source_status],
    }


def write_news_cache_atomic(payload: dict[str, Any], path: Path) -> Path:
    """Atomically replace a news cache without leaving a false-success temp file."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".tmp")
    try:
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass
    return target


def build_session() -> requests.Session:
    """创建禁用系统代理的 requests session，避免本机代理污染新闻抓取。"""

    session = requests.Session()
    session.trust_env = False
    session.headers.update(
        {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/json,text/plain,*/*",
            "Referer": "https://kuaixun.eastmoney.com/",
        }
    )
    return session


def clean_text(value: Any) -> str:
    """清理接口返回文本，避免 HTML 标签和过长空白污染日报。"""

    text = str(value or "").strip()
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("【", "").replace("】", "")
    text = text.replace("“", "").replace("”", "").replace('"', "")
    text = text.replace("…", "").replace("...", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip(" ；;，,。")


def compact_sentence(value: Any, max_len: int = 90) -> str:
    """压缩为日报友好的一句话，避免网页抓取痕迹和过长文本。"""

    text = clean_text(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip("，。；; ") + "。"


def categorize_news(title: str, summary: str) -> str:
    """按关键词把新闻归入固定五类，未命中时默认归入行业消息。"""

    text = f"{title} {summary}".lower()
    for category in CATEGORIZATION_PRIORITY:
        for keyword in CATEGORY_KEYWORDS.get(category, []):
            if keyword.lower() in text:
                return category
    return "行业消息"


def detect_impact_direction(title: str, summary: str) -> str:
    """根据关键词粗略判断影响方向。"""

    text = f"{title} {summary}"
    negative = sum(1 for keyword in NEGATIVE_KEYWORDS if keyword in text)
    positive = sum(1 for keyword in POSITIVE_KEYWORDS if keyword in text)
    if negative > positive:
        return "利空"
    if positive > negative:
        return "利好"
    return "中性"


def detect_themes(title: str, summary: str) -> list[str]:
    """识别新闻涉及的题材。"""

    text = f"{title} {summary}".lower()
    themes = []
    for theme, keywords in THEME_KEYWORDS.items():
        if any(keyword.lower() in text for keyword in keywords):
            themes.append(theme)
    return themes


def normalize_item(item: dict[str, Any], source: str) -> dict[str, Any]:
    """把不同来源的快讯字段统一为日报可用结构。"""

    title = clean_text(item.get("title") or item.get("summary") or item.get("content"))
    summary = clean_text(item.get("summary") or item.get("content") or title)
    show_time = clean_text(item.get("showTime") or item.get("time") or item.get("date"))
    url = clean_text(item.get("url") or item.get("link") or "")
    stocks = item.get("stockList") or item.get("stocks") or []
    if isinstance(stocks, list):
        stock_text = ",".join(str(x) for x in stocks[:8])
    else:
        stock_text = clean_text(stocks)
    return {
        "source": source,
        "time": show_time,
        "title": compact_sentence(title, 80),
        "summary": compact_sentence(summary, 120),
        "url": url,
        "related_stocks": stock_text,
        "category": categorize_news(title, summary),
        "impact_direction": detect_impact_direction(title, summary),
        "themes": detect_themes(title, summary),
    }


def normalize_code(value: Any) -> str:
    """归一化股票代码为 6 位数字。"""

    text = str(value or "").strip()
    if "." in text:
        text = text.split(".")[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits.zfill(6) if digits else ""


def read_watchlist_csv(path: Path, source_name: str) -> list[dict[str, Any]]:
    """读取观察池 CSV，供新闻题材匹配使用。"""

    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as file_obj:
            reader = csv.DictReader(file_obj)
            for row in reader:
                code = normalize_code(row.get("stock_code"))
                name = clean_text(row.get("stock_name"))
                if not code or not name:
                    continue
                rows.append(
                    {
                        "stock_code": code,
                        "stock_name": name,
                        "industry": clean_text(row.get("industry")),
                        "sector": clean_text(row.get("sector")),
                        "level": clean_text(row.get("professional_level") or row.get("watchlist_level")),
                        "score": clean_text(row.get("unified_watchlist_score") or row.get("candidate_score")),
                        "reason": clean_text(row.get("selection_reason") or row.get("reason")),
                        "source": source_name,
                    }
                )
    except Exception:
        return []
    return rows


def load_watchlist_stocks() -> list[dict[str, Any]]:
    """读取综合严选观察池和完整观察池，综合严选优先。"""

    unified = read_watchlist_csv(OUTPUT_DIR / "unified_watchlist.csv", "综合严选观察池")
    final = read_watchlist_csv(OUTPUT_DIR / "final_watchlist.csv", "final_watchlist")
    by_code: dict[str, dict[str, Any]] = {}
    for row in final:
        by_code[row["stock_code"]] = row
    for row in unified:
        by_code[row["stock_code"]] = row
    return list(by_code.values())


def stock_matches_themes(stock: dict[str, Any], themes: list[str], text: str) -> bool:
    """判断观察池股票是否与新闻题材或正文关键词相关。"""

    name = stock.get("stock_name", "")
    if name and name in text:
        return True
    industry = stock.get("industry", "")
    reason = stock.get("reason", "")
    haystack = f"{name} {industry} {reason}"
    for theme in themes:
        for hint_name in THEME_STOCK_HINTS.get(theme, []):
            if name == hint_name:
                return True
        for keyword in THEME_KEYWORDS.get(theme, []):
            if keyword and keyword in haystack:
                return True
    return False


def match_watchlist_stocks(item: dict[str, Any], watchlist: list[dict[str, Any]], max_count: int = 5) -> list[dict[str, str]]:
    """把新闻与综合观察池/final_watchlist 做关键词匹配。"""

    title = item.get("title", "")
    summary = item.get("summary", "")
    themes = item.get("themes") or []
    text = f"{title} {summary}"
    matched: list[dict[str, str]] = []
    seen: set[str] = set()
    # 先匹配题材提示名单，确保半导体设备等新闻能优先关联产业链观察股。
    hint_names = [name for theme in themes for name in THEME_STOCK_HINTS.get(theme, [])]
    for hint in hint_names:
        for stock in watchlist:
            if stock["stock_name"] == hint and stock["stock_code"] not in seen:
                matched.append(format_stock_match(stock))
                seen.add(stock["stock_code"])
                break
        if len(matched) >= max_count:
            return matched
    for stock in watchlist:
        if stock["stock_code"] in seen:
            continue
        if stock_matches_themes(stock, themes, text):
            matched.append(format_stock_match(stock))
            seen.add(stock["stock_code"])
        if len(matched) >= max_count:
            break
    return matched


def format_stock_match(stock: dict[str, Any]) -> dict[str, str]:
    """格式化观察池股票匹配结果。"""

    label = f"{stock.get('stock_name')}({stock.get('stock_code')})"
    level = stock.get("level") or "观察池"
    source = stock.get("source") or "观察池"
    return {"label": label, "level": level, "source": source}


def why_news_matters(item: dict[str, Any]) -> str:
    """生成一句为什么重要。"""

    category = item.get("category", "")
    direction = item.get("impact_direction", "中性")
    themes = item.get("themes") or []
    stocks = item.get("matched_watchlist_stocks") or []
    theme_text = "、".join(themes) if themes else "市场风险偏好"
    if stocks:
        return f"该消息同时触及{theme_text}，且与当前观察池股票存在关键词关联，可能影响相关标的短线情绪。"
    if category == "政策消息":
        return f"政策和宏观数据会影响市场风险偏好，对{theme_text}相关方向有传导作用。"
    if category == "风险事件" or direction == "利空":
        return "该消息可能压制相关主题风险偏好，需防止情绪扩散到相邻板块。"
    return f"该消息反映{theme_text}方向的边际变化，可作为观察池复盘背景。"


def is_high_relevance(item: dict[str, Any]) -> bool:
    """过滤弱相关新闻，避免硬塞无关消息。"""

    themes = item.get("themes") or []
    matched = item.get("matched_watchlist_stocks") or []
    category = item.get("category", "")
    direction = item.get("impact_direction", "中性")
    return bool(themes or matched or category in {"政策消息", "风险事件"} or (category == "海外催化" and direction != "中性"))


def enrich_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """补充影响方向、题材、观察池股票和重要性说明。"""

    watchlist = load_watchlist_stocks()
    enriched: list[dict[str, Any]] = []
    for item in items:
        item = item.copy()
        title = item.get("title", "")
        summary = item.get("summary", "")
        item["impact_direction"] = item.get("impact_direction") or detect_impact_direction(title, summary)
        item["themes"] = item.get("themes") or detect_themes(title, summary)
        item["matched_watchlist_stocks"] = match_watchlist_stocks(item, watchlist)
        item["why_important"] = why_news_matters(item)
        item["high_relevance"] = is_high_relevance(item)
        enriched.append(item)
    return enriched


def select_items_by_category(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """每个分类最多保留 2 条强相关消息。"""

    selected: list[dict[str, Any]] = []
    for category in NEWS_CATEGORIES:
        category_items = [item for item in items if item.get("category") == category and item.get("high_relevance")]
        category_items = sorted(
            category_items,
            key=lambda item: (
                len(item.get("matched_watchlist_stocks") or []),
                len(item.get("themes") or []),
                1 if item.get("impact_direction") != "中性" else 0,
            ),
            reverse=True,
        )
        selected.extend(category_items[:MAX_ITEMS_PER_CATEGORY])
    return selected


def fetch_eastmoney_fast_news(day: str, limit: int, timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """抓取东方财富 7x24 快讯。

    东方财富接口需要 req_trace 参数；接口字段可能变化，所以这里做显式异常记录。
    """

    session = build_session()
    endpoint = "https://np-listapi.eastmoney.com/comm/web/getFastNewsList"
    params = {
        "client": "web",
        "biz": "web_724",
        "fastColumn": "102",
        "sortEnd": "0",
        "pageSize": str(max(limit * 3, 30)),
        "req_trace": str(uuid.uuid4()),
    }
    status: dict[str, Any] = {
        "source": "eastmoney_fast_news",
        "endpoint": endpoint,
        "success": False,
        "fetched_count": 0,
        "matched_count": 0,
        "error": "",
    }
    try:
        resp = session.get(endpoint, params=params, timeout=timeout, proxies={"http": None, "https": None})
        status["http_status"] = resp.status_code
        status["url"] = resp.url
        resp.raise_for_status()
        payload = resp.json()
        if str(payload.get("code")) not in {"1", "0"} or not payload.get("data"):
            raise RuntimeError(f"东方财富接口返回异常：{payload.get('message') or payload}")
        raw_items = payload.get("data", {}).get("fastNewsList") or []
        status["fetched_count"] = len(raw_items)
        items = [normalize_item(item, "东方财富7x24快讯") for item in raw_items]
        matched = [item for item in items if item.get("time", "").startswith(day)]
        # 如果指定日期没有匹配项，保留最近快讯但报告中标记，避免空白日报。
        selected = (matched or items)[:limit]
        status["matched_count"] = len(matched)
        status["used_latest_when_no_date_match"] = not bool(matched)
        status["success"] = bool(selected)
        return selected, status
    except Exception as exc:  # noqa: BLE001 - 抓取源失败要写入诊断，而不是抛给日报主流程。
        status["error"] = f"{type(exc).__name__}: {exc}"
        status["traceback"] = traceback.format_exc(limit=4)
        return [], status


def fetch_sina_roll_news(day: str, limit: int, timeout: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """抓取新浪财经滚动新闻页面作为备用源。

    该页面是 HTML，结构可能变化；因此只作为弱依赖 fallback。
    """

    session = build_session()
    endpoint = "https://finance.sina.com.cn/roll/c/56589.shtml"
    status: dict[str, Any] = {
        "source": "sina_finance_roll",
        "endpoint": endpoint,
        "success": False,
        "fetched_count": 0,
        "matched_count": 0,
        "error": "",
    }
    try:
        resp = session.get(endpoint, timeout=timeout, proxies={"http": None, "https": None})
        status["http_status"] = resp.status_code
        resp.raise_for_status()
        html = resp.text
        # 用宽松正则抽取新闻链接和标题，避免引入额外 HTML parser 依赖。
        pairs = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]{6,120})</a>', html)
        items: list[dict[str, Any]] = []
        for url, title in pairs:
            title = clean_text(title)
            if not title or title in {"更多", "滚动"}:
                continue
            items.append(
                {
                    "source": "新浪财经滚动新闻",
                    "time": "",
                    "title": title,
                    "summary": title,
                    "url": url,
                    "related_stocks": "",
                    "category": categorize_news(title, title),
                }
            )
            if len(items) >= limit:
                break
        status["fetched_count"] = len(items)
        status["matched_count"] = len(items)
        status["success"] = bool(items)
        return items, status
    except Exception as exc:  # noqa: BLE001 - 备用源失败同样写入报告。
        status["error"] = f"{type(exc).__name__}: {exc}"
        status["traceback"] = traceback.format_exc(limit=4)
        return [], status


def render_news_markdown(day: str, items: list[dict[str, Any]], source_status: list[dict[str, Any]]) -> str:
    """把新闻列表渲染成日报可直接引用的 Markdown。"""

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 今日A股重大消息",
        "",
        f"- 报告日期：{day}",
        f"- 自动抓取时间：{generated_at}",
        "- 来源：公开财经快讯；自动摘要仅供研究复盘，不构成投资建议。",
        "- 结构：标题 / 来源与时间 / 一句话摘要 / 影响方向 / 关联题材 / 可能相关观察池股票 / 为什么重要。",
        "- 说明：如存在手工文件 `data/daily_news_YYYY-MM-DD.md`，日报会优先使用手工文件。",
        "",
    ]
    if not items:
        lines.extend(
            [
                "今日重大消息自动抓取失败，请人工补充。",
                "",
                "## 抓取诊断",
                "",
            ]
        )
        for status in source_status:
            lines.append(f"- {status.get('source')}：失败，{status.get('error') or '无有效新闻'}")
        return "\n".join(lines)

    lines.append("## 自动抓取摘要")
    lines.append("")
    for category in NEWS_CATEGORIES:
        lines.append(f"## {category}")
        lines.append("")
        category_items = [item for item in items if item.get("category") == category]
        if not category_items:
            lines.append("- 暂无高相关自动抓取条目。")
            lines.append("")
            continue
        for idx, item in enumerate(category_items, start=1):
            time_text = item.get("time") or "时间未提供"
            source = item.get("source") or "未知来源"
            title = item.get("title") or item.get("summary") or "未命名消息"
            summary = item.get("summary") or title
            themes = item.get("themes") or []
            theme_text = "、".join(themes) if themes else "暂无明确题材"
            matched = item.get("matched_watchlist_stocks") or []
            matched_text = "、".join(f"{row['label']}[{row['source']}]" for row in matched) if matched else "暂无高相关观察池股票"
            lines.append(f"{idx}. **{title}**")
            lines.append(f"   - 来源与时间：{source}，{time_text}")
            lines.append(f"   - 一句话摘要：{summary}")
            lines.append(f"   - 影响方向：{item.get('impact_direction', '中性')}")
            lines.append(f"   - 关联题材：{theme_text}")
            lines.append(f"   - 可能相关观察池股票：{matched_text}")
            lines.append(f"   - 为什么重要：{item.get('why_important') or why_news_matters(item)}")
        lines.append("")
    lines.extend(["", "## 抓取诊断", ""])
    for status in source_status:
        result = "成功" if status.get("success") else "失败"
        lines.append(
            f"- {status.get('source')}：{result}，抓取 {status.get('fetched_count', 0)} 条，"
            f"匹配日期 {status.get('matched_count', 0)} 条。"
        )
        if status.get("used_latest_when_no_date_match"):
            lines.append("  - 指定日期无匹配快讯，本次使用最近快讯作为降级摘要。")
        if status.get("error"):
            lines.append(f"  - 失败原因：{status.get('error')}")
    return "\n".join(lines)


def _fetch_market_news_result(
    day: str,
    limit: int = 8,
    timeout: int = 10,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Fetch news once and retain selected items for internal cache writing."""

    source_status: list[dict[str, Any]] = []
    fetchers = [fetch_eastmoney_fast_news, fetch_sina_roll_news]
    selected_items: list[dict[str, Any]] = []
    enriched_items: list[dict[str, Any]] = []
    for fetcher in fetchers:
        items, status = fetcher(day, limit=limit, timeout=timeout)
        source_status.append(status)
        if items:
            enriched_items = enrich_items(items)
            selected_items = select_items_by_category(enriched_items)
            break
    status = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "target_date": day,
        "success": bool(selected_items),
        "item_count": len(selected_items),
        "raw_item_count": len(enriched_items),
        "category_counts": {category: sum(1 for item in selected_items if item.get("category") == category) for category in NEWS_CATEGORIES},
        "sources": source_status,
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
        },
    }
    return render_news_markdown(day, selected_items, source_status), status, selected_items


def fetch_market_news(day: str, limit: int = 8, timeout: int = 10) -> tuple[str, dict[str, Any]]:
    """按优先级抓取新闻，返回 Markdown 内容和状态。"""

    markdown, status, _ = _fetch_market_news_result(day, limit=limit, timeout=timeout)
    return markdown, status


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="自动抓取每日 A股重大消息")
    parser.add_argument("--date", default=date.today().isoformat(), help="日期，格式 YYYY-MM-DD")
    parser.add_argument("--output", default="", help="输出 Markdown 路径；默认跟随 --date")
    parser.add_argument("--status-output", default=str(STATUS_JSON), help="输出状态 JSON 路径")
    parser.add_argument("--limit", type=int, default=8, help="最多写入多少条新闻")
    parser.add_argument("--timeout", type=int, default=10, help="单个新闻源超时时间，秒")
    args = parser.parse_args()
    if not args.output:
        args.output = str(OUTPUT_DIR / f"market_news_{args.date}.md")
    return args


def main() -> int:
    """命令行入口。"""

    args = parse_args()
    markdown, status, selected_items = _fetch_market_news_result(
        args.date,
        limit=args.limit,
        timeout=args.timeout,
    )
    output_path = Path(args.output).resolve()
    status_path = Path(args.status_output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    data_path = DATA_DIR / f"daily_news_{args.date}.md"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    data_path.write_text(markdown, encoding="utf-8")
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    if status.get("success"):
        cache_payload = build_news_cache_payload(
            args.date,
            selected_items,
            status.get("sources") or [],
        )
        write_news_cache_atomic(cache_payload, OUTPUT_DIR / f"market_news_{args.date}.json")
        write_news_cache_atomic(cache_payload, OUTPUT_DIR / "market_news_latest.json")
    print(f"重大消息自动抓取已写入：{output_path}")
    print(f"结构化重大消息已写入：{data_path}")
    print(f"重大消息抓取状态已写入：{status_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
