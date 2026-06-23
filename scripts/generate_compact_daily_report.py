#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 5-8 页目标的 A股精简日报 Markdown。

本脚本只读取 outputs 下的研究结果文件，不修改 Sequoia-X 核心代码，
不写入 Sequoia-X 数据库，不做自动交易，不做实盘下单。
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
NEWS_CATEGORIES = ["政策消息", "行业消息", "公司公告", "海外催化", "风险事件"]


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="生成 A股精简日报 Markdown")
    parser.add_argument("--date", default=date.today().isoformat(), help="报告日期 YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="输出 Markdown 路径")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    """读取 JSON，失败时返回空字典。"""

    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {}


def read_csv(path: Path) -> pd.DataFrame:
    """读取 CSV，失败时返回空表。"""

    try:
        if path.exists():
            return pd.read_csv(path, dtype={"stock_code": str}).fillna("")
    except Exception:
        return pd.DataFrame()
    return pd.DataFrame()


def compact_text(value: Any, max_len: int = 80) -> str:
    """把长文本压短，避免 Word 日报膨胀。"""

    text = str(value or "").replace("\n", " ").strip()
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def to_number(series: pd.Series) -> pd.Series:
    """安全转数值列。"""

    return pd.to_numeric(series, errors="coerce").fillna(0)


def pick_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """只保留存在的列。"""

    return df[[col for col in columns if col in df.columns]].copy()


def render_table(df: pd.DataFrame, columns: list[str], headers: list[str], max_rows: int) -> list[str]:
    """渲染紧凑 Markdown 表格。"""

    if df.empty:
        return ["- 暂无。", ""]
    work = pick_columns(df.head(max_rows), columns)
    if work.empty:
        return ["- 暂无可展示字段。", ""]
    for col in work.columns:
        if work[col].dtype == object:
            work[col] = work[col].map(lambda x: compact_text(x, 48))
    visible_headers = headers[: len(work.columns)]
    lines = [
        "| " + " | ".join(visible_headers) + " |",
        "| " + " | ".join(["---"] * len(work.columns)) + " |",
    ]
    for _, row in work.iterrows():
        lines.append("| " + " | ".join(str(row.get(col, "")) for col in work.columns) + " |")
    lines.append("")
    return lines


def summarize_news(path: Path, max_items: int = 8) -> list[str]:
    """从重大消息 Markdown 中抽取前几条要点。"""

    if not path.exists():
        return ["- 未找到重大消息文件，请人工补充。", ""]
    raw_lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    sectioned = extract_sectioned_news(raw_lines, max_items=max_items)
    if sectioned:
        return sectioned + [""]

    lines: list[str] = []
    has_auto_summary = any(line.strip().startswith("## 自动抓取摘要") for line in raw_lines)
    in_auto_summary = not has_auto_summary
    current_item = ""
    for raw in raw_lines:
        text = raw.strip()
        if not text:
            continue
        if text.startswith("## 自动抓取摘要"):
            in_auto_summary = True
            continue
        if text.startswith("## 抓取诊断"):
            break
        if text.startswith("#"):
            continue
        if has_auto_summary and not in_auto_summary:
            continue
        # 自动抓取文件会使用编号新闻 + 缩进摘要；这里合并成紧凑 bullet。
        if in_auto_summary:
            if text[0].isdigit() and ". " in text[:5]:
                if current_item:
                    lines.append("- " + compact_text(current_item, 130))
                current_item = text.split(". ", 1)[1].replace("**", "")
            elif text.startswith("- ") and current_item and "来源链接" not in text:
                current_item = f"{current_item}：{text.lstrip('- ')}"
            if len(lines) >= max_items:
                break
            continue
        # 手工文件仍兼容普通 Markdown bullet。
        if text.startswith(("-", "*")):
            lines.append("- " + compact_text(text.lstrip("-* "), 110))
        elif len(lines) < 3:
            lines.append("- " + compact_text(text, 110))
        if len(lines) >= max_items:
            break
    if current_item and len(lines) < max_items:
        lines.append("- " + compact_text(current_item, 130))
    return (lines or ["- 今日重大消息文件暂无有效摘要。"]) + [""]


def extract_sectioned_news(raw_lines: list[str], max_items: int = 8) -> list[str]:
    """抽取按政策/行业/公告/海外/风险分组的新闻。"""

    sections: dict[str, list[dict[str, Any]]] = {category: [] for category in NEWS_CATEGORIES}
    current_category = ""
    current_item: dict[str, Any] | None = None
    has_category_section = False

    def flush_item() -> None:
        nonlocal current_item
        if current_category and current_item:
            sections[current_category].append(current_item)
            current_item = None

    for raw in raw_lines:
        text = raw.strip()
        if not text:
            continue
        if text.startswith("## 抓取诊断"):
            break
        if text.startswith("## "):
            heading = text.lstrip("#").strip()
            if heading in sections:
                flush_item()
                current_category = heading
                has_category_section = True
            continue
        if not current_category:
            continue
        if text.startswith("- 暂无"):
            continue
        if text[0].isdigit() and ". " in text[:5]:
            flush_item()
            current_item = {"标题": text.split(". ", 1)[1].replace("**", "")}
        elif text.startswith("- ") and current_item:
            field_text = text.lstrip("- ")
            if "：" in field_text:
                key, value = field_text.split("：", 1)
                current_item[key.strip()] = compact_text(value.strip(), 95)
    flush_item()

    if not has_category_section:
        return []

    lines: list[str] = []
    for category in NEWS_CATEGORIES:
        lines.append(f"### {category}")
        items = sections.get(category, [])
        if not items:
            lines.append("- 暂无高相关自动抓取条目。")
            lines.append("")
            continue
        for item in items[:2]:
            title = compact_text(item.get("标题", ""), 80)
            source_time = compact_text(item.get("来源与时间", ""), 70)
            summary = compact_text(item.get("一句话摘要", ""), 85)
            impact = compact_text(item.get("影响方向", ""), 10)
            themes = compact_text(item.get("关联题材", ""), 50)
            stocks = compact_text(item.get("可能相关观察池股票", ""), 80)
            why = compact_text(item.get("为什么重要", ""), 90)
            lines.append(f"- **{title}**")
            if source_time:
                lines.append(f"  - 来源与时间：{source_time}")
            if summary:
                lines.append(f"  - 一句话摘要：{summary}")
            if impact:
                lines.append(f"  - 影响方向：{impact}")
            if themes:
                lines.append(f"  - 关联题材：{themes}")
            if stocks:
                lines.append(f"  - 可能相关观察池股票：{stocks}")
            if why:
                lines.append(f"  - 为什么重要：{why}")
        lines.append("")
    return lines


def professional_a_top(pro: pd.DataFrame) -> pd.DataFrame:
    """选出 professional A 级 Top10。"""

    if pro.empty or "professional_level" not in pro.columns:
        return pd.DataFrame()
    work = pro[pro["professional_level"].astype(str) == "A 级重点观察"].copy()
    if "professional_score" in work.columns:
        work["professional_score"] = to_number(work["professional_score"])
        work = work.sort_values("professional_score", ascending=False)
    return work.head(10)


def akq_professional_top(akq: pd.DataFrame, pro: pd.DataFrame) -> pd.DataFrame:
    """选出 AKQ-A 且 professional A/B 的共振 Top10。"""

    if akq.empty:
        return pd.DataFrame()
    work = akq.copy()
    if "professional_level" not in work.columns and not pro.empty:
        keep = [col for col in ["stock_code", "professional_level", "professional_score", "signal_types", "risk_flags"] if col in pro.columns]
        work = work.merge(pro[keep].drop_duplicates("stock_code"), on="stock_code", how="left")
    level = work.get("professional_level", pd.Series("", index=work.index)).astype(str)
    akq_level = work.get("akquant_factor_level", pd.Series("", index=work.index)).astype(str)
    work = work[(akq_level == "AKQ-A") & level.isin(["A 级重点观察", "B 级普通观察"])].copy()
    if "akquant_factor_score" in work.columns:
        work["akquant_factor_score"] = to_number(work["akquant_factor_score"])
    if "professional_score" in work.columns:
        work["professional_score"] = to_number(work["professional_score"])
    sort_cols = [col for col in ["akquant_factor_score", "professional_score"] if col in work.columns]
    if sort_cols:
        work = work.sort_values(sort_cols, ascending=[False] * len(sort_cols))
    return work.head(10)


def unified_top(unified: pd.DataFrame) -> pd.DataFrame:
    """读取综合严选观察池 Top10。"""

    if unified.empty:
        return pd.DataFrame()
    work = unified.copy()
    if "unified_watchlist_score" in work.columns:
        work["unified_watchlist_score"] = to_number(work["unified_watchlist_score"])
        work = work.sort_values("unified_watchlist_score", ascending=False)
    if "sequoia_hit" in work.columns:
        work["sequoia_hit_text"] = work["sequoia_hit"].astype(str).str.lower().map({"true": "是", "false": "否"}).fillna("否")
    if "simulated_weight" in work.columns:
        work["simulated_weight_pct"] = to_number(work["simulated_weight"]).map(lambda value: f"{value * 100:.0f}%")
    return work.head(10)


def sequoia_top(enriched: pd.DataFrame) -> pd.DataFrame:
    """选出 Sequoia-X 命中 Top5；无命中时返回空表。"""

    if enriched.empty or "stock_code" not in enriched.columns:
        return pd.DataFrame()
    work = enriched[enriched["stock_code"].astype(str).str.fullmatch(r"\d{6}", na=False)].copy()
    return work.head(5)


def paper_summary(paper: pd.DataFrame, observation: dict[str, Any]) -> list[str]:
    """生成 paper trading 摘要。"""

    market = observation.get("market") or {}
    latest_date = market.get("latest_valid_date") or market.get("latest_date") or "未知"
    lines = [
        f"- 模拟观察信号日：{latest_date}",
        f"- 当前市场状态：{market.get('market_regime') or '未知'}",
        f"- 观察池数量：{observation.get('observation_count', 0)}",
        f"- 模拟持仓数量：{observation.get('simulated_position_count', 0)}",
    ]
    if not paper.empty:
        latest_signal = str(paper["signal_date"].max()) if "signal_date" in paper.columns else ""
        latest = paper[paper["signal_date"].astype(str) == latest_signal].copy() if latest_signal else paper.tail(10)
        lines.append(f"- 最新 paper trading 记录数：{len(latest)}")
        weights = pd.to_numeric(paper.get("simulated_weight", pd.Series(0, index=paper.index)), errors="coerce").fillna(0)
        status = paper.get("paper_status", pd.Series("", index=paper.index)).astype(str)
        tradable = (weights > 0) & (~status.str.contains("空仓观察|risk_off", na=False))
        for horizon in ["1d", "3d", "5d", "10d"]:
            col = f"return_{horizon}"
            if col in paper.columns:
                values = pd.to_numeric(paper[col], errors="coerce").dropna()
                abnormal_col = f"abnormal_return_{horizon}"
                abnormal = (
                    paper.get(abnormal_col, pd.Series(False, index=paper.index))
                    .astype(str)
                    .str.lower()
                    .isin({"true", "1", "yes"})
                )
                returns = pd.to_numeric(paper.get(col, pd.Series(pd.NA, index=paper.index)), errors="coerce")
                sample = tradable & returns.notna()
                valid = sample & (~abnormal) & (returns.abs() <= 30)
                abnormal_count = int((sample & (abnormal | (returns.abs() > 30))).sum())
                excluded_risk_off = int(((~tradable) & returns.notna()).sum())
                if sample.any() or excluded_risk_off:
                    avg_text = f"{returns[valid].mean():.2f}%" if valid.any() else "暂无"
                    lines.append(
                        f"- 未来 {horizon}：有效样本 {int(valid.sum())}，异常样本 {abnormal_count}，"
                        f"空仓排除 {excluded_risk_off}，清洗后平均收益 {avg_text}"
                    )
    lines.append("")
    return lines


def main() -> int:
    """命令行入口。"""

    args = parse_args()
    output = Path(args.output)
    data_freshness = read_json(OUTPUT_DIR / "data_freshness.json")
    observation = read_json(OUTPUT_DIR / "daily_strategy_observation.json")
    sequoia = read_csv(OUTPUT_DIR / "sequoia_result_enriched.csv")
    pro = read_csv(OUTPUT_DIR / "professional_signals.csv")
    akq = read_csv(OUTPUT_DIR / "akquant_factor_scores.csv")
    unified = read_csv(OUTPUT_DIR / "unified_watchlist.csv")
    paper = read_csv(OUTPUT_DIR / "paper_trading_signals.csv")

    cache = data_freshness.get("full_market_cache") or {}
    market = observation.get("market") or {}
    recent_coverage = ", ".join(
        f"{item.get('date')}:{item.get('stock_count')}"
        for item in cache.get("recent_10_date_coverage", [])[:10]
    ) or "未知"
    unified_watchlist = unified_top(unified)
    sequoia_hit = sequoia_top(sequoia)
    news_path = OUTPUT_DIR / f"market_news_{args.date}.md"

    pro_a_count = int((pro.get("professional_level", pd.Series(dtype=str)).astype(str) == "A 级重点观察").sum()) if not pro.empty else 0
    pro_b_count = int((pro.get("professional_level", pd.Series(dtype=str)).astype(str) == "B 级普通观察").sum()) if not pro.empty else 0

    lines = [
        "# A股精简日报",
        "",
        f"- 报告日期：{args.date}",
        "- 报告类型：精简版，目标 5-8 页。",
        "- 声明：本报告仅用于模型观察和研究复盘，不构成投资建议，不做自动交易，不做实盘下单。",
        "",
        "## 数据新鲜度摘要",
        "",
        f"- 推荐行情源：`{data_freshness.get('recommended_price_source') or '未知'}`",
        f"- 数据模式：`{data_freshness.get('price_data_mode') or '未知'}`",
        f"- 缓存最新有效交易日：{cache.get('latest_trade_date') or '未知'}",
        f"- 缓存覆盖股票数：{cache.get('latest_trade_date_stock_count', 0)} / 股票池 {cache.get('stock_count', 0)}",
        f"- 最近 10 日覆盖：{recent_coverage}",
        f"- 检查提示：{data_freshness.get('warning_message') or '无'}",
        "",
        "## 市场状态",
        "",
        f"- market regime：`{market.get('market_regime') or (pro.get('market_regime', pd.Series(['未知'])).iloc[0] if not pro.empty and 'market_regime' in pro.columns else '未知')}`",
        f"- 判断理由：{market.get('reason') or '未生成 market timing 说明。'}",
        f"- 市场等权指数/MA20：{market.get('market_index', '未知')} / {market.get('market_ma20', '未知')}",
        f"- MA20 向上：{market.get('ma20_up', '未知')}；站上 MA20：{market.get('above_ma20', '未知')}；近5日中位收益：{market.get('median_5d_return', '未知')}",
        "",
        "## 今日核心结论",
        "",
        f"- professional A 级数量：{pro_a_count}；B 级数量：{pro_b_count}。",
        f"- 综合严选观察池数量：{len(unified_watchlist)}。",
        f"- Sequoia-X 原生有效命中数量：{len(sequoia_hit)}。",
        "- 当前只输出观察池和模拟跟踪，不输出买入建议。",
        "- 若市场状态为 risk_off，默认空仓观察或降低仓位，不新开激进突破仓。",
        "",
        "## 重大消息摘要",
        "",
    ]
    lines.extend(summarize_news(news_path, max_items=8))

    lines.extend(["## Sequoia-X 命中 Top 5", ""])
    lines.extend(
        render_table(
            sequoia_hit,
            ["stock_code", "stock_name", "industry", "sector", "strategy_chinese_name", "signal_interpretation"],
            ["代码", "名称", "行业", "板块", "策略", "信号解释"],
            5,
        )
    )

    lines.extend(["## 综合严选观察池 Top 10", ""])
    if market.get("market_regime") == "risk_off":
        lines.extend(["- 当前为 risk_off：综合严选观察池只做空仓观察，模拟权重均为 0%。", ""])
    lines.extend(
        render_table(
            unified_watchlist,
            [
                "stock_code",
                "stock_name",
                "unified_watchlist_score",
                "professional_level",
                "professional_score",
                "akquant_factor_level",
                "akquant_factor_score",
                "buy_point_status",
                "risk_flags",
                "sequoia_hit_text",
                "simulated_weight_pct",
            ],
            ["代码", "名称", "统一分", "Pro等级", "Pro分", "AKQ等级", "AKQ分", "买点", "风险", "Sequoia", "权重"],
            10,
        )
    )
    if not unified_watchlist.empty and "selection_reason" in unified_watchlist.columns:
        lines.extend(["### 入选依据", ""])
        for _, row in unified_watchlist.iterrows():
            lines.append(f"- {row.get('stock_name', '')}（{row.get('stock_code', '')}）：{compact_text(row.get('selection_reason', ''), 130)}")
        lines.append("")

    lines.extend(
        [
            "## 买点 / 卖出 / 仓位规则",
            "",
            "- 只在 `risk_on` 时进入重点观察；`risk_off` 默认空仓观察。",
            "- 不追涨停，不追距离 MA20 过远的高位加速。",
            "- 优先观察强势回踩、缩量企稳、突破后回踩确认。",
            "- 默认观察 5 个交易日；跌破 MA10 降级；触发 -5% 风险退出。",
            "- 模拟最多 5 只，每只模拟 20%；这只是 paper trading，不是实盘指令。",
            "",
            "## Paper Trading 摘要",
            "",
        ]
    )
    lines.extend(paper_summary(paper, observation))

    lines.extend(
        [
            "## 完整列表路径",
            "",
            "- 综合观察池完整列表：`outputs/final_watchlist.csv`",
            "- 专业信号完整列表：`outputs/professional_signals.csv`",
            "- AKQ 因子完整列表：`outputs/akquant_factor_scores.csv`",
            "- 综合严选观察池：`outputs/unified_watchlist.csv`",
            "- 缓存扫描候选完整列表：`outputs/cache_based_candidates.csv`",
            "- paper trading 完整记录：`outputs/paper_trading_signals.csv`",
            "",
            "## 风险提示",
            "",
            "- 本报告不构成投资建议，不做自动交易，不做实盘下单。",
            "- 快照数据、行业/概念字段、缠论近似结构均需要人工复核。",
            "- 高位放量、RSI 过热、跌破 MA10/MA20、成交额不足、市场 risk_off 都会降低信号可信度。",
            "- 完整候选池、普通池、备选池和剔除池不进入 Word，避免日报过长；需要时请查看 CSV。",
        ]
    )

    output.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成精简日报 Markdown：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
