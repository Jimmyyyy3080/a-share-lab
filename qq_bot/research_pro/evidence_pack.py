"""Research Pro evidence pack builders."""

from __future__ import annotations

from typing import Any

from qq_bot.research_pro.attribution import build_sector_driver_attribution, build_stock_driver_attribution
from qq_bot.research_pro.capital_timeline import build_capital_timeline
from qq_bot.research_pro.catalyst_conviction import build_catalyst_conviction
from qq_bot.research_pro.catalyst_library import build_catalyst_pack
from qq_bot.research_pro.dragon_tiger import classify_dragon_tiger, normalize_dragon_tiger


MISSING_STRINGS = {"", "--", "-", "nan", "none", "null", "暂无", "无"}


def missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in MISSING_STRINGS
    return False


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _observation(evidence: dict[str, Any], *names: str) -> dict[str, Any]:
    for item in evidence.get("observations") or []:
        if not isinstance(item, dict):
            continue
        item_name = str(item.get("tool_name") or item.get("tool") or item.get("domain") or "")
        if item_name in names:
            data = item.get("data") if isinstance(item.get("data"), dict) else item
            return data if isinstance(data, dict) else {}
    return {}


def _normalized_rows(
    evidence: dict[str, Any],
    *,
    tools: tuple[str, ...] = (),
    metrics: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in evidence.get("normalized_evidence") or []:
        if not isinstance(item, dict):
            continue
        lineage = str(item.get("lineage") or "")
        tool = lineage.split(".", 1)[0]
        metric = str(item.get("metric") or "")
        if tools and tool not in tools:
            continue
        if metrics and metric not in metrics:
            continue
        rows.append(dict(item))
    return rows


def _latest_normalized_by_metric(
    evidence: dict[str, Any],
    *,
    tools: tuple[str, ...],
    metrics: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    rows = sorted(
        _normalized_rows(evidence, tools=tools, metrics=metrics),
        key=lambda item: str(
            item.get("report_period")
            or item.get("trade_date")
            or item.get("as_of")
            or ""
        ),
        reverse=True,
    )
    selected: dict[str, dict[str, Any]] = {}
    for item in rows:
        metric = str(item.get("metric") or "")
        if metric and metric not in selected and item.get("value") is not None:
            selected[metric] = item
    return selected


def _records(data: dict[str, Any]) -> list[dict[str, Any]]:
    records = data.get("records")
    if isinstance(records, list):
        return [dict(item) for item in records if isinstance(item, dict)]
    items = data.get("items")
    if isinstance(items, list):
        return [dict(item) for item in items if isinstance(item, dict)]
    quotes = data.get("quotes")
    if isinstance(quotes, dict):
        return [dict(item) for item in quotes.values() if isinstance(item, dict)]
    boards = data.get("boards")
    if isinstance(boards, list):
        return [dict(item) for item in boards if isinstance(item, dict)]
    return []


def _sector_primary(evidence: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    target = str(evidence.get("target") or "").strip()
    candidates: list[dict[str, Any]] = []
    for tool in ("sector_realtime_snapshot", "sector_topic", "sector_context", "sector_evidence"):
        data = _observation(evidence, tool)
        rows = _records(data)
        if not rows and data and any(key in data for key in ("name", "change_pct", "up_count")):
            rows = [data]
        candidates.extend(rows)
    if not candidates:
        return {}, []
    primary = next(
        (row for row in candidates if str(row.get("name") or row.get("board_name") or "").strip() == target),
        candidates[0],
    )
    return dict(primary), candidates


def _first_record(data: dict[str, Any]) -> dict[str, Any]:
    records = _records(data)
    return records[0] if records else {}


def _target(evidence: dict[str, Any]) -> dict[str, Any]:
    resolved = evidence.get("resolved_target") if isinstance(evidence.get("resolved_target"), dict) else {}
    entity = evidence.get("entity") if isinstance(evidence.get("entity"), dict) else {}
    return {
        "code": str(resolved.get("code") or entity.get("code") or evidence.get("target") or ""),
        "name": str(
            resolved.get("name")
            or resolved.get("short_name")
            or entity.get("name")
            or evidence.get("target_name")
            or ""
        ),
        "exchange": str(resolved.get("exchange") or entity.get("exchange") or ""),
        "confidence": resolved.get("confidence") or evidence.get("entity_confidence"),
    }


def _quote(evidence: dict[str, Any]) -> dict[str, Any]:
    canonical = _latest_normalized_by_metric(
        evidence,
        tools=("realtime_quote", "quote"),
        metrics=(
            "price",
            "price_change",
            "change_pct",
            "open",
            "high",
            "low",
            "previous_close",
            "amount",
            "volume",
            "turnover",
            "volume_ratio",
        ),
    )
    if canonical:
        def value(metric: str) -> Any:
            item = canonical.get(metric) or {}
            return item.get("value")

        dated = max(
            canonical.values(),
            key=lambda item: str(item.get("as_of") or item.get("trade_date") or ""),
        )
        return {
            "price": value("price"),
            "change": value("price_change"),
            "change_pct": value("change_pct"),
            "open": value("open"),
            "high": value("high"),
            "low": value("low"),
            "previous_close": value("previous_close"),
            "amount": value("amount"),
            "volume": value("volume"),
            "turnover": value("turnover"),
            "volume_ratio": value("volume_ratio"),
            "quote_time": dated.get("as_of") or dated.get("trade_date"),
            "source": dated.get("source"),
            "stale": dated.get("quality") == "low",
        }
    row = _first_record(_observation(evidence, "realtime_quote", "quote"))
    return {
        "price": row.get("price"),
        "change": row.get("change"),
        "change_pct": row.get("change_pct") if row.get("change_pct") is not None else row.get("pct_chg"),
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "previous_close": row.get("previous_close") or row.get("pre_close"),
        "amount": row.get("amount"),
        "volume": row.get("volume"),
        "turnover": row.get("turnover"),
        "volume_ratio": row.get("volume_ratio"),
        "quote_time": row.get("quote_time") or row.get("latest_quote_time"),
        "source": row.get("source"),
        "stale": bool(row.get("stale", False)),
    }


def _quality(sections: dict[str, Any]) -> dict[str, Any]:
    missing_fields: list[str] = []
    quote = sections.get("quote") or {}
    for key in ("price", "amount", "quote_time"):
        if missing_value(quote.get(key)):
            missing_fields.append(f"{key}_missing")
    missing_domains = [
        key
        for key, value in sections.items()
        if key not in {"target", "quality"} and not value
    ]
    return {"missing_fields": missing_fields, "missing_domains": missing_domains}


def _domain_status(value: object) -> str:
    if isinstance(value, list):
        return "available" if value else "missing"
    if isinstance(value, dict):
        return "available" if value else "missing"
    return "missing" if missing_value(value) else "available"


def _source_date_from(value: object) -> str:
    if isinstance(value, dict):
        for key in (
            "quote_time",
            "latest_quote_time",
            "as_of",
            "date",
            "publish_date",
            "report_period",
        ):
            raw = value.get(key)
            if raw:
                return str(raw)[:10]
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return _source_date_from(value[0])
    return ""


def _source_time_from(value: object) -> str:
    if isinstance(value, dict):
        for key in (
            "quote_time",
            "latest_quote_time",
            "as_of",
            "date",
            "publish_date",
            "report_period",
        ):
            raw = value.get(key)
            if raw:
                return str(raw)
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return _source_time_from(value[0])
    return ""


def _coverage(pack: dict[str, Any]) -> dict[str, str]:
    return {
        "quote": _domain_status(pack.get("quote")),
        "daily_technical": _domain_status(pack.get("daily_technical")),
        "sector": _domain_status(pack.get("sector_context") or pack.get("sector_membership")),
        "capital_flow": _domain_status(pack.get("capital_flow")),
        "fundamentals": _domain_status(pack.get("fundamentals")),
        "announcements": _domain_status(pack.get("announcements")),
        "reports": _domain_status(pack.get("reports")),
        "stock_news": _domain_status(pack.get("stock_news")),
        "stock_events": _domain_status(pack.get("stock_events")),
        "dragon_tiger": _domain_status(pack.get("dragon_tiger")),
        "market_context": _domain_status(pack.get("market_context")),
    }


def _missing_reasons(coverage: dict[str, str]) -> dict[str, str]:
    labels = {
        "quote": "实时行情证据未返回",
        "daily_technical": "日线技术证据未返回",
        "sector": "行业题材归属未返回",
        "capital_flow": "资金流证据未返回",
        "fundamentals": "财报证据未返回",
        "announcements": "公告证据未返回",
        "reports": "研报证据未返回",
        "stock_news": "个股新闻证据未返回",
        "stock_events": "公司事件证据未返回",
        "dragon_tiger": "龙虎榜证据未返回",
        "market_context": "市场环境证据未返回",
    }
    return {key: labels[key] for key, status in coverage.items() if status != "available"}


def _catalyst_attribution(pack: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in pack.get("announcements") or []:
        if isinstance(row, dict) and (row.get("title") or row.get("summary")):
            items.append(
                {
                    "type": "announcement",
                    "date": row.get("date"),
                    "title": row.get("title") or row.get("summary"),
                }
            )
    for row in pack.get("reports") or []:
        if isinstance(row, dict) and (row.get("title") or row.get("summary")):
            items.append(
                {
                    "type": "research_report",
                    "date": row.get("publish_date"),
                    "title": row.get("title") or row.get("summary"),
                }
            )
    for row in pack.get("stock_news") or []:
        if isinstance(row, dict) and (row.get("title") or row.get("summary")):
            items.append(
                {
                    "type": "stock_news",
                    "date": row.get("date"),
                    "title": row.get("title") or row.get("summary"),
                }
            )
    for row in pack.get("stock_events") or []:
        if isinstance(row, dict) and row.get("record_type"):
            items.append(
                {
                    "type": str(row.get("record_type") or "stock_event"),
                    "date": row.get("date"),
                    "title": str(row.get("record_type") or "stock_event"),
                }
            )
    return items[:6]


def _technical(evidence: dict[str, Any]) -> dict[str, Any]:
    data = _observation(evidence, "stock_deep_factors", "stock_research_snapshot")
    factors = data.get("factors") if isinstance(data.get("factors"), dict) else {}
    result: dict[str, Any] = {}
    for section in ("ma", "returns", "technical", "akquant", "professional", "chan", "stock"):
        values = factors.get(section)
        if isinstance(values, dict):
            for key, value in values.items():
                if value is not None and key not in result:
                    result[key] = value
    return result


def _industry(evidence: dict[str, Any]) -> dict[str, Any]:
    data = _observation(evidence, "stock_industry", "industry")
    memberships: list[dict[str, Any]] = []
    rankings: list[dict[str, Any]] = []
    direct = _first_record(data)
    for row in _records(data):
        if row.get("record_type") == "stock_membership":
            memberships.extend(
                dict(board)
                for board in row.get("boards") or []
                if isinstance(board, dict) and board.get("name")
            )
        elif row.get("record_type") == "industry_ranking":
            rankings.append(row)
    concepts = direct.get("concepts")
    return {
        "industry": direct.get("industry"),
        "concepts": concepts if isinstance(concepts, list) else [],
        "memberships": memberships,
        "rankings": rankings[:20],
    } if direct or memberships or rankings else {}


def _sector_context(evidence: dict[str, Any], membership: dict[str, Any] | None = None) -> dict[str, Any]:
    row = _first_record(_observation(evidence, "sector_context", "sector_evidence"))
    if row:
        return {"primary": row}
    membership = membership if isinstance(membership, dict) else {}
    memberships = membership.get("memberships") if isinstance(membership.get("memberships"), list) else []
    primary = next((dict(item) for item in memberships if isinstance(item, dict) and item.get("name")), {})
    return {"primary": primary} if primary else {}


def _market_context(evidence: dict[str, Any]) -> dict[str, Any]:
    status = _observation(evidence, "market_context", "market_status")
    sentiment = _observation(evidence, "market_sentiment")
    merged: dict[str, Any] = {}
    if sentiment:
        merged.update(sentiment)
    if status:
        merged.update(status)
    return merged


def _margin_flow(rows: list[dict[str, Any]]) -> dict[str, Any]:
    balances: list[tuple[str, float]] = []
    for row in rows:
        if str(row.get("record_type") or "") != "margin_detail":
            continue
        date = str(row.get("date") or row.get("trade_date") or "")[:10]
        value = _number(row.get("margin_balance_yuan"))
        if date and value is not None:
            balances.append((date, value))
    balances.sort(reverse=True)
    if not balances:
        return {}
    latest_date, latest_value = balances[0]
    margin = {
        "as_of": latest_date,
        "latest_balance_yuan": latest_value,
    }
    if len(balances) > 1:
        previous_value = balances[1][1]
        margin.update(
            {
                "previous_balance_yuan": previous_value,
                "change_yuan": latest_value - previous_value,
            }
        )
    return margin


def _capital_flow(evidence: dict[str, Any]) -> dict[str, Any]:
    data = _observation(evidence, "stock_capital_flow", "capital_flow")
    rows = _records(data)
    margin = _margin_flow(rows)
    canonical_rows = _normalized_rows(
        evidence,
        tools=("stock_capital_flow", "capital_flow"),
        metrics=("main_net_flow",),
    )
    canonical_by_date: dict[str, float] = {}
    for item in canonical_rows:
        date = str(item.get("trade_date") or item.get("as_of") or "")[:10]
        value = _number(item.get("value"))
        if date and value is not None and date not in canonical_by_date:
            canonical_by_date[date] = value
    if canonical_by_date:
        ordered = sorted(canonical_by_date.items(), reverse=True)
        periods = {
            f"{sessions}d": sum(value for _, value in ordered[:sessions])
            for sessions in (1, 3, 5, 10)
            if len(ordered) >= sessions
        }
        result = {
            "periods": periods,
            "as_of": ordered[0][0],
            "unit": "yuan",
        }
        if margin:
            result["margin"] = margin
        return result

    periods: dict[str, Any] = {}
    if rows and rows[0].get("main_net_1d_yuan") is not None:
        row = rows[0]
        for sessions in (1, 3, 5, 10):
            key = f"main_net_{sessions}d_yuan"
            if row.get(key) is not None:
                periods[f"{sessions}d"] = row.get(key)
    for row in rows:
        period = str(row.get("period") or row.get("window") or "")
        value = row.get("main_net_inflow")
        if value is None:
            value = row.get("main_net_yuan")
        if period:
            periods[period] = value

    daily_by_date: dict[str, float] = {}
    for row in rows:
        if str(row.get("record_type") or "") != "daily_fund_flow":
            continue
        date = str(row.get("date") or "")[:10]
        value = _number(row.get("main_net_yuan"))
        if date and value is not None and date not in daily_by_date:
            daily_by_date[date] = value
    ordered_daily = sorted(daily_by_date.items(), reverse=True)
    for sessions in (1, 3, 5, 10):
        key = f"{sessions}d"
        if key not in periods and len(ordered_daily) >= sessions:
            periods[key] = sum(value for _, value in ordered_daily[:sessions])

    result: dict[str, Any] = {
        "periods": periods,
        "as_of": ordered_daily[0][0] if ordered_daily else "",
        "unit": "yuan",
    }
    if margin:
        result["margin"] = margin
    return result if periods or margin else {}


def _capital_timeline(evidence: dict[str, Any]) -> dict[str, Any]:
    rows = _records(_observation(evidence, "stock_capital_flow", "capital_flow"))
    timeline = build_capital_timeline(rows)
    return timeline if timeline.get("points") else {}


def _fundamentals(evidence: dict[str, Any]) -> dict[str, Any]:
    canonical = _latest_normalized_by_metric(
        evidence,
        tools=("stock_financials", "financials"),
        metrics=(
            "revenue",
            "net_profit",
            "gross_margin",
            "operating_cash_flow",
            "roe",
            "eps",
            "revenue_yoy",
            "net_profit_yoy",
        ),
    )
    if canonical:
        def value(metric: str) -> Any:
            item = canonical.get(metric) or {}
            return item.get("value")

        dated = max(
            canonical.values(),
            key=lambda item: str(
                item.get("report_period")
                or item.get("as_of")
                or item.get("trade_date")
                or ""
            ),
        )
        return {
            "latest_period": dated.get("report_period"),
            "as_of": dated.get("as_of") or dated.get("report_period"),
            "revenue": value("revenue"),
            "net_profit": value("net_profit"),
            "gross_margin": value("gross_margin"),
            "cash_flow": value("operating_cash_flow"),
            "roe_pct": value("roe"),
            "eps": value("eps"),
            "revenue_yoy_pct": value("revenue_yoy"),
            "net_profit_yoy_pct": value("net_profit_yoy"),
        }

    rows = _records(_observation(evidence, "stock_financials", "financials"))
    row = next(
        (item for item in rows if str(item.get("record_type") or "") == "financial_snapshot"),
        rows[0] if rows else {},
    )
    return {
        "latest_period": row.get("report_period"),
        "as_of": row.get("as_of") or row.get("publish_date") or row.get("report_period"),
        "revenue": row.get("revenue") if row.get("revenue") is not None else row.get("revenue_yuan"),
        "net_profit": (
            row.get("net_profit") if row.get("net_profit") is not None else row.get("net_profit_yuan")
        ),
        "gross_margin": (
            row.get("gross_margin") if row.get("gross_margin") is not None else row.get("gross_margin_pct")
        ),
        "cash_flow": (
            row.get("cash_flow") if row.get("cash_flow") is not None else row.get("operating_cash_flow_yuan")
        ),
        "roe_pct": row.get("roe_pct"),
        "eps": row.get("eps"),
        "revenue_yoy_pct": row.get("revenue_yoy_pct"),
        "net_profit_yoy_pct": row.get("net_profit_yoy_pct"),
    } if row else {}


def _dragon_tiger_detail(evidence: dict[str, Any]) -> dict[str, Any]:
    rows = _records(_observation(evidence, "stock_dragon_tiger_detail", "dragon_tiger"))
    detail = normalize_dragon_tiger(rows)
    if not detail.get("records"):
        return {}
    detail["classification"] = classify_dragon_tiger(detail)
    return detail


def _recent_records_for(evidence: dict[str, Any], tool: str, limit: int = 5) -> list[dict[str, Any]]:
    return _records(_observation(evidence, tool))[:limit]


def _sector_capital(evidence: dict[str, Any]) -> dict[str, Any]:
    periods: dict[str, Any] = {}
    data = _observation(evidence, "sector_capital_flow", "sector_flow")
    rows = _records(data)
    if not rows and data:
        rows = [data]
    for row in rows:
        period = str(row.get("period") or row.get("window") or "")
        value = row.get("main_net_inflow")
        if value is None:
            value = row.get("main_net_yuan")
        if value is None and row.get("main_flow_1d_yi") is not None:
            number = _number(row.get("main_flow_1d_yi"))
            value = number * 100000000 if number is not None else None
        if not period and value is not None:
            period = "1d"
        if period:
            periods[period] = value
    return {"periods": periods} if periods else {}


def build_stock_evidence_pack(evidence: dict[str, Any]) -> dict[str, Any]:
    membership = _industry(evidence)
    pack: dict[str, Any] = {
        "target": _target(evidence),
        "quote": _quote(evidence),
        "daily_technical": _technical(evidence),
        "sector_membership": membership,
        "sector_context": _sector_context(evidence, membership),
        "capital_flow": _capital_flow(evidence),
        "fundamentals": _fundamentals(evidence),
        "announcements": _recent_records_for(evidence, "stock_announcements"),
        "reports": _recent_records_for(evidence, "stock_reports"),
        "stock_news": _recent_records_for(evidence, "stock_news"),
        "stock_events": _recent_records_for(evidence, "stock_events", limit=12),
        "sector_news": (
            _recent_records_for(evidence, "sector_news_context")
            or _recent_records_for(evidence, "sector_news")
        ),
        "dragon_tiger": _observation(evidence, "stock_dragon_tiger_detail", "dragon_tiger"),
        "market_context": _market_context(evidence),
        "normalized_evidence": [
            dict(item)
            for item in evidence.get("normalized_evidence") or []
            if isinstance(item, dict)
        ],
    }
    dragon_tiger_detail = _dragon_tiger_detail(evidence)
    if dragon_tiger_detail:
        pack["dragon_tiger_detail"] = dragon_tiger_detail
    capital_timeline = _capital_timeline(evidence)
    if capital_timeline:
        pack["capital_timeline"] = capital_timeline
    pack["quality"] = _quality(pack)
    coverage = _coverage(pack)
    pack["coverage"] = coverage
    pack["missing_reasons"] = _missing_reasons(coverage)
    pack["source_dates"] = {
        key: _source_date_from(pack.get(key))
        for key in (
            "quote",
            "daily_technical",
            "capital_flow",
            "capital_timeline",
            "fundamentals",
            "announcements",
            "reports",
            "stock_news",
            "stock_events",
            "sector_news",
            "dragon_tiger",
            "market_context",
        )
    }
    pack["source_times"] = {
        key: _source_time_from(pack.get(key))
        for key in (
            "quote",
            "daily_technical",
            "capital_flow",
            "capital_timeline",
            "fundamentals",
            "announcements",
            "reports",
            "stock_news",
            "stock_events",
            "sector_news",
            "dragon_tiger",
            "market_context",
        )
    }
    pack["catalyst_attribution"] = _catalyst_attribution(pack)
    pack["catalyst_pack"] = build_catalyst_pack(pack)
    pack["catalyst_conviction"] = build_catalyst_conviction(pack["catalyst_pack"])
    pack["driver_attribution"] = build_stock_driver_attribution(pack)
    return pack


def build_sector_evidence_pack(evidence: dict[str, Any]) -> dict[str, Any]:
    row, board_rows = _sector_primary(evidence)
    leaders = row.get("leaders") if isinstance(row.get("leaders"), list) else []
    if not leaders:
        lead_stock = row.get("lead_stock")
        if lead_stock:
            leaders = [{"name": str(lead_stock), "source": row.get("source")}]
    pack: dict[str, Any] = {
        "sector": {
            "name": str(row.get("name") or evidence.get("target") or ""),
            "matched_alias": str(evidence.get("matched_alias") or ""),
            "classification": row.get("classification"),
        },
        "market": {
            "change_pct": row.get("change_pct"),
            "up_count": row.get("up_count"),
            "down_count": row.get("down_count"),
            "quote_time": row.get("quote_time"),
        },
        "leaders": [dict(item) for item in leaders[:5] if isinstance(item, dict)],
        "boards": board_rows[:10],
        "capital_flow": _sector_capital(evidence),
        "catalysts": (
            _recent_records_for(evidence, "sector_catalysts")
            or _recent_records_for(evidence, "sector_news_context")
        ),
    }
    pack["quality"] = _quality(pack)
    pack["source_times"] = {
        "market": _source_time_from(pack.get("market")),
        "capital_flow": _source_time_from(pack.get("capital_flow")),
        "catalysts": _source_time_from(pack.get("catalysts")),
    }
    pack["catalyst_pack"] = build_catalyst_pack(pack)
    pack["catalyst_conviction"] = build_catalyst_conviction(pack["catalyst_pack"])
    pack["driver_attribution"] = build_sector_driver_attribution(pack)
    return pack
