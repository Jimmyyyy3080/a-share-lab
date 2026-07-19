"""Evidence-bound driver attribution for Research Pro answers."""

from __future__ import annotations

from typing import Any

from qq_bot.research_pro.catalyst_library import EMOJIS, LABELS


POLICY_KEYWORDS = (
    "国务院",
    "发改委",
    "工信部",
    "财政部",
    "证监会",
    "央行",
    "政策",
    "印发",
    "方案",
    "指导意见",
    "通知",
    "规划",
)

OVERSEAS_KEYWORDS = (
    "海外",
    "美股",
    "纳斯达克",
    "英伟达",
    "特斯拉",
    "苹果",
    "微软",
    "台积电",
    "ASML",
    "美联储",
    "外盘",
)

UNVERIFIED_CORE_LABELS = ("政策催化", "海外映射")


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _yi(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "未核验"
    return f"{number / 100000000:.2f} 亿"


def _pct(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "未核验"
    return f"{number:+.2f}%"


def _pct_magnitude(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "未核验"
    return f"{abs(number):.2f}%"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _append_driver(
    drivers: list[dict[str, str]],
    *,
    type_: str,
    label: str,
    emoji: str,
    summary: str,
    confidence: str = "medium",
) -> None:
    summary = _text(summary)
    if not summary:
        return
    if any(item.get("type") == type_ and item.get("summary") == summary for item in drivers):
        return
    drivers.append(
        {
            "type": type_,
            "label": label,
            "emoji": emoji,
            "summary": summary,
            "confidence": confidence,
        }
    )


def _has_driver_type(drivers: list[dict[str, str]], type_: str) -> bool:
    return any(item.get("type") == type_ for item in drivers)


def _catalyst_pack_drivers(pack: dict[str, Any]) -> list[dict[str, str]]:
    catalyst_pack = pack.get("catalyst_pack") if isinstance(pack.get("catalyst_pack"), dict) else {}
    items = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    drivers: list[dict[str, str]] = []
    for item in items[:8]:
        if not isinstance(item, dict):
            continue
        type_ = _text(item.get("type"))
        summary = _text(item.get("summary") or item.get("title"))
        if not type_ or not summary:
            continue
        _append_driver(
            drivers,
            type_=type_,
            label=_text(item.get("label") or LABELS.get(type_, "催化证据")),
            emoji=_text(item.get("emoji") or EMOJIS.get(type_, "📌")),
            summary=summary,
            confidence=_text(item.get("confidence") or "medium"),
        )
    return drivers


def _first_title(rows: object) -> str:
    if not isinstance(rows, list):
        return ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = _text(row.get("title") or row.get("summary"))
        if title:
            return title
    return ""


def _report_summary(rows: object) -> str:
    if not isinstance(rows, list):
        return ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        org = _text(row.get("organization") or row.get("org"))
        rating = _text(row.get("rating") or row.get("recommendation"))
        title = _text(row.get("title") or row.get("summary"))
        parts = []
        if org:
            parts.append(org)
        if rating:
            parts.append(rating)
        if title:
            parts.append(title)
        if parts:
            return "，".join(parts)
    return ""


def _fundamental_summary(fundamentals: object) -> str:
    if not isinstance(fundamentals, dict) or not fundamentals:
        return ""
    period = _text(fundamentals.get("latest_period") or "最近一期")
    pieces: list[str] = []
    if fundamentals.get("revenue") is not None:
        pieces.append(f"营收 {_yi(fundamentals.get('revenue'))}")
    if fundamentals.get("net_profit") is not None:
        pieces.append(f"净利润 {_yi(fundamentals.get('net_profit'))}")
    if fundamentals.get("gross_margin") is not None:
        pieces.append(f"毛利率 {_pct(fundamentals.get('gross_margin'))}")
    if not pieces:
        return ""
    return f"{period}：" + "，".join(pieces)


def _capital_summary(capital: object) -> str:
    periods = capital.get("periods") if isinstance(capital, dict) else {}
    if not isinstance(periods, dict) or not periods:
        return ""
    preferred = [("1d", "1 日"), ("3d", "3 日"), ("5d", "5 日"), ("10d", "10 日")]
    lines: list[str] = []
    for key, label in preferred:
        if periods.get(key) is None:
            continue
        value = _number(periods.get(key))
        if value is None:
            continue
        direction = "净流入" if value >= 0 else "净流出"
        lines.append(f"{label}主力{direction} {_yi(abs(value))}")
    return "，".join(lines[:3])


def _technical_summary(quote: object, technical: object) -> str:
    quote = quote if isinstance(quote, dict) else {}
    technical = technical if isinstance(technical, dict) else {}
    pieces: list[str] = []
    change = _number(quote.get("change_pct"))
    if change is not None and change > 0:
        pieces.append(f"日内涨跌幅 {_pct(change)}")
    r5 = technical.get("r5") if technical.get("r5") is not None else technical.get("return_5d")
    r5_number = _number(r5)
    if r5_number is not None:
        pieces.append(f"近 5 日表现 {_pct(r5_number)}")
    ma5 = _number(technical.get("ma5"))
    ma20 = _number(technical.get("ma20"))
    if ma5 is not None and ma20 is not None:
        pieces.append("短期均线强于中期均线" if ma5 >= ma20 else "短期均线仍弱于中期均线")
    return "，".join(pieces)


def _sector_summary(sector: object) -> str:
    primary = (sector.get("primary") if isinstance(sector, dict) else {}) or {}
    if not isinstance(primary, dict) or not primary:
        return ""
    name = _text(primary.get("name") or "所属方向")
    change = _pct(primary.get("change_pct"))
    up_count = primary.get("up_count")
    down_count = primary.get("down_count")
    change_number = _number(primary.get("change_pct"))
    up_number = _number(up_count)
    down_number = _number(down_count)
    if change_number is not None and change_number < 0:
        breadth = (
            f"，{int(up_number)} 涨 / {int(down_number)} 跌"
            if up_number is not None and down_number is not None
            else ""
        )
        return f"{name}涨跌幅 {change}{breadth}，板块承压且扩散偏弱。"
    if up_number is not None and down_number is not None:
        breadth_state = "扩散占优" if up_number > down_number else "扩散偏弱"
        return (
            f"{name}涨跌幅 {change}，{int(up_number)} 涨 / {int(down_number)} 跌，"
            f"{breadth_state}。"
        )
    if up_number is not None:
        return f"{name}涨跌幅 {change}，上涨 {int(up_number)} 只，作为同方向扩散观察。"
    return f"{name}涨跌幅 {change}，作为同方向轮动观察。"


def _membership_summary(membership: object) -> str:
    if not isinstance(membership, dict) or not membership:
        return ""
    industry = _text(membership.get("industry"))
    concepts = membership.get("concepts") if isinstance(membership.get("concepts"), list) else []
    concept_names = [_text(item) for item in concepts if _text(item)]
    memberships = membership.get("memberships") if isinstance(membership.get("memberships"), list) else []
    board_names = [
        _text(item.get("name"))
        for item in memberships
        if isinstance(item, dict) and _text(item.get("name"))
    ]
    names = []
    if industry:
        names.append(industry)
    names.extend(concept_names[:3])
    names.extend(board_names[:3])
    unique = []
    for name in names:
        if name and name not in unique:
            unique.append(name)
    if not unique:
        return ""
    return "所属方向包括 " + "、".join(unique[:4]) + "，用于判断资金是否在同一题材内扩散。"


def _classify_news(title: str) -> tuple[str, str, str]:
    if any(keyword.casefold() in title.casefold() for keyword in POLICY_KEYWORDS):
        return "policy_catalyst", "政策催化", "🏛️"
    if any(keyword.casefold() in title.casefold() for keyword in OVERSEAS_KEYWORDS):
        return "overseas_mapping", "海外映射", "🌐"
    return "industry_news", "行业新闻", "📰"


def _news_drivers(rows: object) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    if not isinstance(rows, list):
        return result
    for row in rows[:4]:
        if not isinstance(row, dict):
            continue
        title = _text(row.get("title") or row.get("summary"))
        if not title:
            continue
        type_, label, emoji = _classify_news(title)
        _append_driver(result, type_=type_, label=label, emoji=emoji, summary=title, confidence="medium")
    return result


def _unverified_labels(drivers: list[dict[str, str]]) -> list[str]:
    present = {item.get("label") for item in drivers}
    return [label for label in UNVERIFIED_CORE_LABELS if label not in present]


def build_stock_driver_attribution(pack: dict[str, Any]) -> dict[str, Any]:
    """Classify stock-level drivers from existing evidence without inventing catalysts."""

    drivers: list[dict[str, str]] = _catalyst_pack_drivers(pack)
    announcement = _first_title(pack.get("announcements"))
    if announcement and not _has_driver_type(drivers, "company_announcement"):
        _append_driver(
            drivers,
            type_="company_announcement",
            label="公司公告",
            emoji="📌",
            summary=announcement,
            confidence="high",
        )
    report = _report_summary(pack.get("reports"))
    if report and not _has_driver_type(drivers, "earnings_expectation"):
        _append_driver(
            drivers,
            type_="earnings_expectation",
            label="业绩预期",
            emoji="🧾",
            summary=report,
            confidence="medium",
        )
    fundamentals = _fundamental_summary(pack.get("fundamentals"))
    if fundamentals and not _has_driver_type(drivers, "financial_performance"):
        _append_driver(
            drivers,
            type_="financial_performance",
            label="财务基本面",
            emoji="📚",
            summary=fundamentals,
            confidence="medium",
        )
    capital = _capital_summary(pack.get("capital_flow"))
    if capital and not _has_driver_type(drivers, "capital_rotation"):
        _append_driver(
            drivers,
            type_="capital_rotation",
            label="资金轮动",
            emoji="🔥",
            summary=capital,
            confidence="high",
        )
    sector = _sector_summary(pack.get("sector_context")) or _membership_summary(pack.get("sector_membership"))
    if sector and not _has_driver_type(drivers, "sector_rotation"):
        _append_driver(
            drivers,
            type_="sector_rotation",
            label="板块轮动",
            emoji="🌊",
            summary=sector,
            confidence="medium",
        )
    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    quote_change = _number(quote.get("change_pct"))
    technical = _technical_summary(quote, pack.get("daily_technical"))
    if technical and (quote_change is None or quote_change >= 0) and not _has_driver_type(drivers, "technical_rebound"):
        _append_driver(
            drivers,
            type_="technical_rebound",
            label="技术反弹",
            emoji="📈",
            summary=technical,
            confidence="medium",
        )
    drivers.extend(_news_drivers(pack.get("sector_news")))
    return {
        "drivers": drivers[:8],
        "unverified_labels": _unverified_labels(drivers),
    }


def build_sector_driver_attribution(pack: dict[str, Any]) -> dict[str, Any]:
    """Classify sector-level drivers from realtime sector, flow, and news evidence."""

    drivers: list[dict[str, str]] = []
    market = pack.get("market") if isinstance(pack.get("market"), dict) else {}
    sector = pack.get("sector") if isinstance(pack.get("sector"), dict) else {}
    name = _text(sector.get("name") if isinstance(sector, dict) else "") or "该方向"
    change = _number(market.get("change_pct"))
    if change is not None and change > 0:
        up_text = f"，上涨 {market.get('up_count')} 只" if market.get("up_count") is not None else ""
        _append_driver(
            drivers,
            type_="sector_rotation",
            label="板块轮动",
            emoji="🌊",
            summary=f"{name}涨幅 {_pct(market.get('change_pct'))}{up_text}，说明短线资金在该方向集中试探。",
            confidence="high",
        )
    elif change is not None and change < 0:
        down_text = f"，下跌 {market.get('down_count')} 只" if market.get("down_count") is not None else ""
        _append_driver(
            drivers,
            type_="sector_pressure",
            label="板块承压",
            emoji="📉",
            summary=f"{name}跌幅 {_pct_magnitude(change)}{down_text}，短线处于承压状态，不能按资金进攻解释。",
            confidence="high",
        )
    elif change == 0:
        _append_driver(
            drivers,
            type_="sector_flat",
            label="板块横盘",
            emoji="➖",
            summary=f"{name}涨跌幅 0.00%，方向暂不明确，需要继续观察量能和扩散变化。",
            confidence="medium",
        )
    capital = _capital_summary(pack.get("capital_flow"))
    if capital:
        _append_driver(
            drivers,
            type_="capital_rotation",
            label="资金轮动",
            emoji="🔥",
            summary=capital,
            confidence="high",
        )
    drivers.extend(_news_drivers(pack.get("catalysts")))
    if change is not None and change > 0:
        _append_driver(
            drivers,
            type_="technical_rebound",
            label="技术反弹",
            emoji="📈",
            summary=f"板块涨幅 {_pct(market.get('change_pct'))}，先按盘中强度修复观察，不直接等同主线确认。",
            confidence="medium",
        )
    elif change is not None and change < 0:
        _append_driver(
            drivers,
            type_="technical_pressure",
            label="技术走弱",
            emoji="📉",
            summary=f"板块跌幅 {_pct_magnitude(change)}，当前先按技术走弱观察，等待止跌和扩散修复信号。",
            confidence="medium",
        )
    return {
        "drivers": drivers[:8],
        "unverified_labels": _unverified_labels(drivers),
    }
