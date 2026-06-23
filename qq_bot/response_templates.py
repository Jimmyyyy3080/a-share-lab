"""QQ response templates for Phase 1 stock-selection bot."""

from __future__ import annotations

from typing import Any

from qq_bot.compliance import finalize_output


LINE = "────────────────"


def _fmt(value: Any, default: str = "--") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return default if text in {"", "nan", "None"} else text


def _fmt_num(value: Any, digits: int = 2, default: str = "--") -> str:
    try:
        if value is None:
            return default
        return f"{float(value):.{digits}f}"
    except Exception:
        return default


def _pct(value: Any) -> str:
    text = _fmt_num(value, 2)
    if text == "--":
        return text
    return f"{text}%"


def _trim_reason(text: Any, max_len: int = 90) -> str:
    reason = _fmt(text, "暂无明确观察理由")
    return reason if len(reason) <= max_len else f"{reason[:max_len]}..."


def format_stock_quote(data: dict[str, Any]) -> str:
    """Format a basic stock quote/research observation."""
    if not data:
        return finalize_output("未找到该股票的本地观察数据。可尝试输入 6 位股票代码。")

    text = "\n".join(
        [
            f"📈 {_fmt(data.get('name'))}({_fmt(data.get('code'))})",
            f"现价：{_fmt_num(data.get('price'))}  交易日：{_fmt(data.get('latest_trade_date'))}",
            LINE,
            f"今开：{_fmt_num(data.get('open'))}  最高：{_fmt_num(data.get('high'))}  最低：{_fmt_num(data.get('low'))}",
            f"成交额：{_fmt_num(data.get('amount_yi'))}亿",
            LINE,
            f"量化评分：{_fmt_num(data.get('final_score'))}/100  等级：{_fmt(data.get('grade'))}",
            f"状态：{_fmt(data.get('allowed_action'))}",
            LINE,
            _trim_reason(data.get("entry_reason") or data.get("avoid_reason")),
        ]
    )
    return finalize_output(text)


def format_deep_analysis(data: dict[str, Any] | None) -> str:
    """Format merged signal/factor analysis."""
    if not data:
        return finalize_output("未找到该股票的深度观察数据。")

    stock = data.get("stock") or {}
    professional = data.get("professional") or {}
    akquant = data.get("akquant") or {}
    chan = data.get("chan") or {}
    technical = data.get("technical") or {}
    text = "\n".join(
        [
            f"📊 【深度观察】{_fmt(data.get('name'))}({_fmt(data.get('code'))})",
            LINE,
            f"🎯 量化评分：{_fmt_num(stock.get('final_score'))}/100  等级：{_fmt(stock.get('grade'))}",
            "",
            "📐 技术面观察：",
            f"• Professional：{_fmt(professional.get('professional_level') or stock.get('professional_level'))} / {_fmt_num(professional.get('professional_score'))}",
            f"• AKQ：{_fmt(akquant.get('akquant_factor_level') or stock.get('akq_level'))} / {_fmt_num(akquant.get('akquant_factor_score'))}",
            f"• RPS20/RPS60：{_fmt_num(akquant.get('rps20') or technical.get('rps20'))} / {_fmt_num(akquant.get('rps60') or technical.get('rps60'))}",
            f"• 缠论：{_fmt(chan.get('chan_standard_level'))}，笔数 {_fmt(chan.get('stroke_count'))}，中枢 {_fmt(chan.get('center_count'))}",
            "",
            "🧾 数据与验证：",
            f"• validation_status：{_fmt(stock.get('validation_status'))}",
            f"• recent_signal_quality：{_fmt(stock.get('recent_signal_quality'))}",
            "",
            f"📌 观察要点：{_trim_reason(stock.get('entry_reason') or stock.get('avoid_reason'))}",
        ]
    )
    return finalize_output(text)


def format_market_index(data: dict[str, Any]) -> str:
    """Format market state."""
    text = "\n".join(
        [
            "📊 【市场状态】",
            LINE,
            f"交易日：{_fmt(data.get('latest_trade_date'))}",
            f"市场闸门：{_fmt(data.get('regime'))}",
            f"情绪温度：{_pct(data.get('temperature'))}",
            LINE,
            f"上涨：{_fmt(data.get('up_count'))}家  下跌：{_fmt(data.get('down_count'))}家  平盘：{_fmt(data.get('flat_count'))}家",
            f"MA20上方占比：{_pct(data.get('above_ma20_ratio'))}",
            f"两市成交额：{_fmt_num(data.get('total_amount_yi'))}亿",
            LINE,
            _trim_reason(data.get("reason"), 110),
        ]
    )
    return finalize_output(text)


def format_sector_ranking(data: list[dict[str, Any]]) -> str:
    """Format sector ranking."""
    if not data:
        return finalize_output("暂无可展示的板块排名数据。")
    lines = ["📊 【板块涨幅排名】", LINE]
    for index, item in enumerate(data, start=1):
        lines.append(
            f"{index}. {_fmt(item.get('name'))}  {_pct(item.get('change_pct'))}  │  领涨：{_fmt(item.get('lead_stock'))}"
        )
    lines.extend([LINE, "数据来源：东方财富概念板块 / 本地缓存"])
    return finalize_output("\n".join(lines))


def format_rocket_alert(data: dict[str, Any]) -> str:
    """Format one rocket-monitoring alert or placeholder."""
    if not data:
        return finalize_output("🚀 【火箭发射监测】\n暂无新的火箭候选。")
    text = "\n".join(
        [
            "🚀 【火箭发射监测】",
            LINE,
            f"{_fmt(data.get('name'))}({_fmt(data.get('code'))})  {_pct(data.get('pct_20d'))} ↑",
            f"现价：{_fmt_num(data.get('price'))}  成交额：{_fmt_num(data.get('amount_yi'))}亿",
            f"最新交易日：{_fmt(data.get('latest_trade_date'))}",
            LINE,
        ]
    )
    return finalize_output(text)


def format_daily_review(data: dict[str, Any]) -> str:
    """Format a compact daily review."""
    date = _fmt(data.get("date") or data.get("latest_trade_date"))
    market = data.get("market") or {}
    sectors = data.get("sectors") or []
    picks = data.get("picks") or []
    sector_text = "、".join(_fmt(item.get("name")) for item in sectors[:3]) if sectors else "暂无"
    pick_text = "、".join(f"{_fmt(item.get('name'))}({_fmt(item.get('code'))})" for item in picks[:3]) if picks else "暂无"
    text = "\n".join(
        [
            f"📋 【A股量化复盘】{date}",
            LINE,
            f"📊 市场回顾：{_fmt(market.get('regime'))}，情绪温度 {_pct(market.get('temperature'))}",
            "",
            f"🏆 板块观察：{sector_text}",
            "",
            f"📌 明日观察：{pick_text}",
            "",
            f"💡 量化模型信号：{_fmt(data.get('signal_summary'), '以本地标准股票池为准')}",
        ]
    )
    return finalize_output(text)


def format_help_reply() -> str:
    """Format help text."""
    text = "\n".join(
        [
            "帮助菜单：",
            "• 发股票代码或名称查行情，如 300390 或 天华新能",
            "• 发“分析300390”看深度观察",
            "• 发“大盘”看市场状态",
            "• 发“板块”看板块排名",
            "• 发“涨停”查看当前涨跌停接口状态",
            "• 发“观察”查看本地观察池摘要",
        ]
    )
    return finalize_output(text)
