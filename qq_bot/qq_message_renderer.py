"""QQ-native research briefing rendering without backend field leakage."""

from __future__ import annotations

from typing import Iterable

from qq_bot.config import DISCLAIMER, QQ_BOT_MESSAGE_CHUNK_CHARS


FIXED_RISK_LINE = DISCLAIMER
NO_CATALYST_LINE = "当前暂无明确事件催化，更偏资金轮动，持续性需要继续验证。"
FLOW_UNAVAILABLE_LINE = "资金数据暂未通过校验，本次先看价格和扩散度。"
REGIME_LABELS = {
    "risk_on": "风险偏好回升",
    "risk_off": "风险偏好降温",
    "neutral": "多空相对均衡",
}


def _bullets(lines: Iterable[str]) -> str:
    return "\n".join(f"• {str(line).strip()}" for line in lines if str(line).strip())


def render_sections(
    *,
    title: str,
    conclusion: str,
    evidence_lines: list[str],
    judgment: str,
    watch_lines: list[str],
    evidence_label: str = "【盘面表现】",
) -> str:
    blocks = [str(title).strip(), f"【结论】\n{str(conclusion).strip()}"]
    evidence = _bullets(evidence_lines)
    if evidence:
        blocks.append(f"{evidence_label}\n{evidence}")
    if str(judgment).strip():
        blocks.append(f"【我的判断】\n{str(judgment).strip()}")
    watch = _bullets(watch_lines)
    if watch:
        blocks.append(f"【后续观察】\n{watch}")
    blocks.append(FIXED_RISK_LINE)
    return "\n\n".join(block for block in blocks if block)


def split_qq_message(
    text: str,
    *,
    max_chars: int = QQ_BOT_MESSAGE_CHUNK_CHARS,
) -> list[str]:
    """Split long QQ text at paragraph or sentence boundaries without data loss."""
    remaining = str(text or "")
    limit = max(20, int(max_chars))
    if not remaining:
        return []
    chunks: list[str] = []
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = window.rfind("\n\n")
        cut = cut + 2 if cut >= limit // 3 else -1
        if cut < 0:
            sentence = max(window.rfind(mark) for mark in ("。", "！", "？", ";", "；", "\n"))
            cut = sentence + 1 if sentence >= limit // 3 else limit
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        chunks.append(remaining)
    return chunks


def _number(value: object, digits: int = 2) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"
    return f"{number:.{digits}f}".rstrip("0").rstrip(".")


def _signed_number(value: object, digits: int = 2) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"
    return f"{number:+.{digits}f}".rstrip("0").rstrip(".")


def _optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _change_phrase(value: object) -> str:
    return "涨跌幅未核验" if value in (None, "") else f"涨跌幅 {_signed_number(value)}%"


def _flow_line(value: object) -> str:
    if value in (None, ""):
        return FLOW_UNAVAILABLE_LINE
    try:
        number = float(value)
    except (TypeError, ValueError):
        return FLOW_UNAVAILABLE_LINE
    direction = "净流入" if number >= 0 else "净流出"
    return f"板块主力{direction} {_number(abs(number))} 亿元。"


def _names(values: object) -> list[str]:
    if not isinstance(values, list):
        return []
    names: list[str] = []
    for item in values:
        name = item.get("name") if isinstance(item, dict) else item
        if str(name or "").strip():
            names.append(str(name).strip())
    return names


def _observation(evidence: dict[str, object], tool_name: str) -> dict[str, object]:
    for item in evidence.get("observations") or []:
        if isinstance(item, dict) and item.get("tool_name") == tool_name:
            data = item.get("data")
            return data if isinstance(data, dict) else {}
    return {}


def _attention_observation(evidence: dict[str, object], tool_name: str) -> dict[str, object]:
    direct = _observation(evidence, tool_name)
    if direct:
        return direct
    combined = _observation(evidence, "market_attention_context")
    nested = combined.get(tool_name) if isinstance(combined, dict) else None
    if not isinstance(nested, dict):
        industry = _observation(evidence, "stock_industry")
        nested = industry.get(tool_name) if isinstance(industry, dict) else None
    return nested if isinstance(nested, dict) else {}


def _result_texts(result: dict[str, object], key: str) -> list[str]:
    values = result.get(key)
    if not isinstance(values, list):
        return []
    texts: list[str] = []
    for item in values:
        value = item.get("text") if isinstance(item, dict) else item
        if str(value or "").strip():
            texts.append(str(value).strip())
    return texts


def render_stock_analysis(result: dict[str, object], evidence: dict[str, object]) -> str:
    if isinstance(evidence.get("research_pro_pack"), dict):
        from qq_bot.research_pro.writer import render_stock_research_pro

        return render_stock_research_pro(evidence)

    target = str(evidence.get("target") or "研究对象")
    resolved = evidence.get("resolved_target")
    name = str(resolved.get("name") or target) if isinstance(resolved, dict) else target
    realtime = _observation(evidence, "realtime_quote")
    quotes = realtime.get("quotes") if isinstance(realtime, dict) else {}
    quote = next(iter(quotes.values()), {}) if isinstance(quotes, dict) else {}
    metrics = evidence.get("metrics") if isinstance(evidence.get("metrics"), dict) else {}
    snapshot = _observation(evidence, "stock_research_snapshot")
    factors = snapshot.get("factors") if isinstance(snapshot, dict) else {}
    stock_factors = factors.get("stock") if isinstance(factors, dict) else {}

    daily = evidence.get("daily_basis") if isinstance(evidence.get("daily_basis"), dict) else {}
    overlay = evidence.get("intraday_overlay") if isinstance(evidence.get("intraday_overlay"), dict) else {}
    if not overlay and isinstance(quote, dict) and quote.get("price") is not None:
        amount_yi = quote.get("amount_yi")
        if amount_yi is None and isinstance(metrics, dict):
            amount_yi = metrics.get("amount_yi")
            if amount_yi is None and metrics.get("amount") is not None:
                try:
                    amount_yi = float(metrics["amount"]) / 100_000_000
                except (TypeError, ValueError):
                    amount_yi = None
        overlay = {
            "status": "stale" if quote.get("stale") else "ok",
            "as_of": str(evidence.get("quote_time") or quote.get("latest_quote_time") or "--"),
            "price": quote.get("price"),
            "change_pct": quote.get("change_pct"),
            "amount_yi": amount_yi,
            "temporary": True,
            "stale": bool(quote.get("stale")),
        }

    historical_lines: list[str] = []
    if daily and daily.get("status") == "ok":
        history = f"截至 {daily.get('as_of') or '--'}，收盘 {_number(daily.get('close'))} 元"
        if daily.get("ma5") is not None:
            history += f"，5日均线 {_number(daily.get('ma5'))} 元"
        historical_lines.append(history + "。")
        changes: list[str] = []
        if daily.get("return_5d_pct") is not None:
            changes.append(f"近5日 {_signed_number(daily['return_5d_pct'])}%")
        if daily.get("return_20d_pct") is not None:
            changes.append(f"近20日 {_signed_number(daily['return_20d_pct'])}%")
        if daily.get("drawdown_20d_pct") is not None:
            changes.append(f"距近20日高点 {_number(daily['drawdown_20d_pct'])}%")
        if changes:
            historical_lines.append("，".join(changes) + f"；趋势判断为{daily.get('trend') or '待确认'}。")
    else:
        historical_lines.append(str(daily.get("reason") or "可信历史日线暂不可用。"))

    intraday_lines: list[str] = []
    if overlay and overlay.get("status") in {"ok", "stale"} and overlay.get("price") is not None:
        intraday_lines.append(
            f"实时价格 {_number(overlay.get('price'))} 元，{_change_phrase(overlay.get('change_pct'))}，"
            f"行情时间 {overlay.get('as_of') or '--'}。"
        )
        if overlay.get("amount_yi") is not None:
            intraday_lines.append(f"实时成交额 {_number(overlay.get('amount_yi'))} 亿元。")
        intraday_lines.append("以上为盘中临时数据，不作为当日确认收盘价。")
    else:
        intraday_lines.append(str(overlay.get("reason") or "盘中实时行情暂不可用，历史分析仍然有效。"))

    research_lines: list[str] = []
    if isinstance(stock_factors, dict) and stock_factors.get("final_score") is not None:
        research_lines.append(f"本地量化综合分 {_number(stock_factors.get('final_score'))}，仅作研究排序参考。")

    missing = {str(item) for item in evidence.get("missing_evidence") or []}
    domain_labels = {
        "stock_announcements": "公告",
        "stock_financials": "财报",
        "stock_capital_flow": "资金",
        "stock_industry": "行业",
        "stock_reports": "研报",
    }
    for tool_name, label in domain_labels.items():
        data = _observation(evidence, tool_name)
        if tool_name in missing:
            research_lines.append(f"{label}证据暂不可用。")
            continue
        if not data:
            continue
        records = data.get("records") if isinstance(data, dict) else None
        count = len(records) if isinstance(records, list) else 1
        research_lines.append(f"{label}证据已取得，共 {count} 条通过当前数据层返回。")

    heat_lines: list[str] = []
    heat = _attention_observation(evidence, "market_heat")
    heat_records = heat.get("records") if isinstance(heat, dict) else None
    if isinstance(heat_records, list) and heat_records:
        item = heat_records[0] if isinstance(heat_records[0], dict) else {}
        rank = int(float(item.get("rank") or 0))
        rank_change = int(float(item.get("rank_change") or 0))
        direction = f"较前次上升 {rank_change} 位" if rank_change > 0 else f"较前次下降 {abs(rank_change)} 位" if rank_change < 0 else "排名持平"
        concepts = _names(item.get("concept_labels"))
        if not concepts and isinstance(item.get("concept_labels"), list):
            concepts = [str(value) for value in item.get("concept_labels") if str(value)]
        heat_lines.append(
            f"人气排名第 {rank}，{direction}，热度分 {_number(item.get('popularity_score'))}。"
            + (f"热门标签：{'、'.join(concepts[:5])}。" if concepts else "")
        )
        heat_lines.append("这是关注度证据，不等同于上涨原因。")

    concepts_data = _attention_observation(evidence, "concept_hit")
    concept_records = concepts_data.get("records") if isinstance(concepts_data, dict) else None
    if isinstance(concept_records, list) and concept_records:
        descriptions = []
        for item in concept_records[:8]:
            if not isinstance(item, dict):
                continue
            heat_value = int(float(item.get("heat") or 0))
            descriptions.append(
                f"{str(item.get('name') or '未命名概念')}" + (f"（热度 {heat_value}）" if heat_value > 0 else "")
            )
        if descriptions:
            heat_lines.append(f"概念归属：{'、'.join(descriptions)}。")

    interaction_lines: list[str] = []
    interaction = _attention_observation(evidence, "investor_interaction")
    interaction_records = interaction.get("records") if isinstance(interaction, dict) else None
    if isinstance(interaction_records, list):
        for item in interaction_records:
            if not isinstance(item, dict) or not item.get("answer"):
                continue
            interaction_lines.append(
                f"{str(item.get('answer_date') or '日期待确认')[:10]}：{str(item.get('answer') or '')[:180]}"
            )
            if len(interaction_lines) >= 3:
                break

    interpretations = result.get("interpretations") or []
    judgment = "；".join(
        str(item.get("text") if isinstance(item, dict) else item).strip().rstrip("。；")
        for item in interpretations
        if str(item.get("text") if isinstance(item, dict) else item).strip()
    )
    watch_points = [
        str(item.get("text") if isinstance(item, dict) else item).strip()
        for item in result.get("watch_points") or []
        if str(item.get("text") if isinstance(item, dict) else item).strip()
    ]
    summary = str(result.get("summary") or "").strip()
    if not summary and overlay.get("price") is not None:
        summary = (
            f"{name}最新价 {_number(overlay.get('price'))} 元，"
            f"{_change_phrase(overlay.get('change_pct'))}。"
        )
        summary += "历史基础与盘中行情已分层核验。"
    elif not summary and daily.get("status") == "ok":
        summary = f"{name}历史日线趋势为{daily.get('trend') or '待确认'}，盘中行情暂缺不影响历史判断。"

    blocks = [
        f"🔎 个股研究｜{name}（{target}）",
        f"【结论】\n{summary or '当前先按已核验证据观察，缺失部分不作推断。'}",
        f"【历史日线基础】\n{_bullets(historical_lines)}",
        f"【盘中实时观察】\n{_bullets(intraday_lines)}",
    ]
    confirmed_facts = _result_texts(result, "confirmed_facts")
    if confirmed_facts:
        blocks.append(f"【确认事实】\n{_bullets(confirmed_facts)}")
    if research_lines:
        blocks.append(f"【研究证据】\n{_bullets(research_lines)}")
    if heat_lines:
        blocks.append(f"【市场热度】\n{_bullets(heat_lines)}")
    if interaction_lines:
        blocks.append(f"【公司互动】\n{_bullets(interaction_lines)}")
    cross_section = _result_texts(result, "cross_section")
    if cross_section:
        blocks.append(f"【横向对比】\n{_bullets(cross_section)}")
    capital_migration = _result_texts(result, "capital_migration")
    if capital_migration:
        blocks.append(f"【资金迁移】\n{_bullets(capital_migration)}")
    elif cross_section or _result_texts(result, "data_gaps"):
        blocks.append("【资金迁移】\n本次未取到可横向比较的板块资金记录，先不判断迁移方向。")

    scenario_lines: list[str] = []
    trigger_conditions = _result_texts(result, "trigger_conditions")
    failure_signals = _result_texts(result, "failure_signals")
    scenarios = result.get("scenarios")
    if isinstance(scenarios, list):
        for index, item in enumerate(scenarios[:3]):
            if not isinstance(item, dict) or not str(item.get("text") or "").strip():
                continue
            path = str(item.get("path") or chr(ord("A") + index)).upper()
            confidence = str(item.get("confidence") or "待确认")
            line = f"路径{path}（置信度：{confidence}）：{str(item.get('text')).strip()}"
            trigger = str(item.get("trigger") or "").strip()
            failure = str(item.get("failure_signal") or "").strip()
            if trigger:
                line += f"；触发：{trigger}"
            if failure:
                line += f"；失效：{failure}"
            scenario_lines.append(line + "。")
    if not scenario_lines and cross_section and failure_signals:
        trigger_text = trigger_conditions[0].rstrip("。") if trigger_conditions else "领涨核心与扩散结构继续维持"
        failure_text = failure_signals[0].rstrip("。")
        scenario_lines = [
            f"路径A（延续）：若{trigger_text}，当前强势结构延续观察。",
            "路径B（分化）：若核心尚稳但跟随方向转弱，按板块内部轮动观察。",
            f"路径C（失效）：若{failure_text}，本轮强势结构视为失效。",
        ]
        if not trigger_conditions:
            trigger_conditions = ["领涨核心与扩散结构继续维持。"]
    if scenario_lines:
        blocks.append(f"【路径推演】\n{_bullets(scenario_lines)}")
    if trigger_conditions:
        blocks.append(f"【触发条件】\n{_bullets(trigger_conditions)}")
    if failure_signals:
        blocks.append(f"【失败信号】\n{_bullets(failure_signals)}")
    blocks.extend(
        [
            f"【我的判断】\n{judgment or '当前证据只支持研究观察，不支持确定性方向判断。'}",
            f"【后续观察】\n{_bullets(watch_points or ['观察实时量价能否延续，并等待缺失证据补齐。'])}",
        ]
    )
    data_gaps = _result_texts(result, "data_gaps")
    if data_gaps:
        blocks.append(f"【数据缺口】\n{_bullets(data_gaps)}")
    if "simultaneous_flow" in {str(value) for value in evidence.get("blocked_claim_types") or []}:
        blocks.append("【数据时间】\n价格与资金数据时间不一致，本次不把它们解释为同步信号。")
    blocks.append(FIXED_RISK_LINE)
    return "\n\n".join(block for block in blocks if block)


def render_rocket_launch(event: dict[str, object], *, daily_trade_date: str = "") -> str:
    evidence = event.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    raw_window = str(evidence.get("window") or "")
    window_label = {
        "1m": "1 分钟",
        "3m": "3 分钟",
        "5m": "5 分钟",
    }.get(raw_window, raw_window or "短时")
    evidence_lines = [
        f"{window_label}涨幅：{float(evidence.get('price_move_pct') or 0):+.2f}%"
    ]
    amount = evidence.get("amount_delta_yuan")
    if amount is None:
        evidence_lines.append("成交额暂未取得。")
    else:
        evidence_lines.append(
            f"1 分钟新增成交额：{float(amount) / 100_000_000:.2f} 亿元"
        )
    if evidence.get("amount_burst_ratio") is not None:
        evidence_lines.append(f"量能倍率：{float(evidence['amount_burst_ratio']):.1f} 倍")
    if evidence.get("price") is not None:
        evidence_lines.append(f"当前价格：{float(evidence['price']):.2f} 元")
    if evidence.get("daily_change_pct") is not None:
        evidence_lines.append(
            f"当日涨跌幅：{float(evidence['daily_change_pct']):+.2f}%（仅作背景）"
        )
    quote_time = str(event.get("latest_trade_time") or "")
    quote_clock = quote_time[11:19] if len(quote_time) >= 19 else quote_time or "待确认"
    source = str(event.get("source") or "未知来源")
    freshness = "行情已过期" if evidence.get("stale") else "行情未过期"
    daily_text = f"；日线截至 {daily_trade_date}" if daily_trade_date else ""
    evidence_lines.append(
        f"盘中行情截至 {quote_clock}，来源 {source}，{freshness}{daily_text}。"
    )
    breakout = "，并突破近 5 分钟高点" if evidence.get("breakout_5m") else ""
    return render_sections(
        title=f"🚀 火箭发射｜{str(event.get('target') or '个股')}",
        conclusion=f"最近 {window_label} 出现价格加速和量能确认{breakout}。",
        evidence_lines=evidence_lines,
        evidence_label="【触发证据】",
        judgment="这是短时价格加速信号，不代表趋势已经形成。",
        watch_lines=["观察拉升后量能能否维持，以及是否快速回落。"],
    )


def render_sector_anomaly(data: dict[str, object]) -> str:
    sector = str(data.get("sector") or "板块")
    change_value = data.get("change_pct")
    change = _number(change_value)
    advancing = _optional_int(data.get("advancing_count"))
    members = _optional_int(data.get("member_count"))
    flow_value = data.get("main_flow_1d_yi")
    if advancing is None:
        breadth_text = "上涨家数未核验"
    elif members is not None and members > 0:
        breadth_text = f"约 {advancing}/{members} 只成分股同步走强"
    else:
        breadth_text = f"约 {advancing} 只成分股同步走强"
    change_text = f"板块上涨 {change}%" if change_value not in (None, "") else "板块涨幅未核验"
    conclusion = (
        f"{sector}今天活跃度提升，{change_text}，"
        f"{breadth_text}。"
    )
    if advancing is None:
        breadth_line = f"{sector}{f'上涨 {change}%' if change_value not in (None, '') else '涨幅未核验'}，上涨家数未核验。"
    elif members is not None and members > 0:
        breadth_line = f"{sector}{f'上涨 {change}%' if change_value not in (None, '') else '涨幅未核验'}，上涨家数 {advancing}/{members}。"
    else:
        breadth_line = f"{sector}{f'上涨 {change}%' if change_value not in (None, '') else '涨幅未核验'}，约 {advancing} 只个股同步走强。"
    evidence_lines = [breadth_line, _flow_line(flow_value)]
    leaders = _names(data.get("leaders"))
    if leaders:
        evidence_lines.append(f"前排个股：{'、'.join(leaders[:5])}。")
    catalysts = _names(data.get("catalysts"))
    evidence_lines.append(
        f"已确认催化：{'；'.join(catalysts[:3])}。" if catalysts else NO_CATALYST_LINE
    )
    judgment = str(data.get("judgment") or "当前先按短线资金活跃观察，持续性仍需量价验证。")
    watch_points = _names(data.get("watch_points")) or [
        "观察是否继续放量",
        "观察前排与板块扩散能否延续",
    ]
    return render_sections(
        title=f"📌 盘中异动｜{sector}资金开始活跃",
        conclusion=conclusion,
        evidence_lines=evidence_lines,
        judgment=judgment,
        watch_lines=watch_points,
    )


def _direction_lines(label: str, rows: object) -> list[str]:
    result = [f"{label}："]
    if not isinstance(rows, list) or not rows:
        return result + ["暂无通过校验的方向。"]
    for item in rows[:8]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "未命名方向")
        change = _number(item.get("change_pct"))
        flow = _flow_line(item.get("main_flow_1d_yi")).removesuffix("。")
        result.append(f"{name}上涨 {change}%，{flow}。")
    return result


def render_multi_sector_scan(data: dict[str, object]) -> str:
    industry_lines = _direction_lines("行业方向", data.get("industries"))[1:]
    theme_lines = _direction_lines("主题方向", data.get("themes"))[1:]
    sentiment = data.get("sentiment") if isinstance(data.get("sentiment"), dict) else {}
    leading_themes = sentiment.get("leading_themes") if isinstance(sentiment, dict) else []
    leading_stocks = sentiment.get("leading_stocks") if isinstance(sentiment, dict) else []
    top_theme = leading_themes[0] if isinstance(leading_themes, list) and leading_themes else {}
    top_theme_name = str(top_theme.get("theme") or "") if isinstance(top_theme, dict) else ""
    top_theme_count = int(float(top_theme.get("count") or 0)) if isinstance(top_theme, dict) else 0
    conclusion = "多个方向同时出现资金试探，说明短线情绪正在发生变化。"
    if top_theme_name and top_theme_count > 0:
        conclusion += f"其中{top_theme_name}方向有 {top_theme_count} 只涨停，封板聚集度暂时领先。"

    sentiment_lines: list[str] = []
    if isinstance(sentiment, dict) and sentiment:
        limit_up_count = int(float(sentiment.get("limit_up_count") or 0))
        open_board_count = int(float(sentiment.get("open_board_count") or 0))
        open_board_rate = float(sentiment.get("open_board_rate_pct") or 0.0)
        sentiment_lines.append(
            f"涨停 {limit_up_count} 只、炸板 {open_board_count} 只，炸板率 {open_board_rate:.1f}%，"
            f"封板质量{str(sentiment.get('board_quality') or '待确认')}。"
        )
        if top_theme_name and top_theme_count > 0:
            sentiment_lines.append(f"{top_theme_name}方向有 {top_theme_count} 只涨停，题材聚集度居前。")
        if isinstance(leading_stocks, list):
            leader_descriptions: list[str] = []
            for item in leading_stocks[:5]:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "未命名个股")
                code = str(item.get("code") or "")
                boards = int(float(item.get("board_count") or 0))
                reason = str(item.get("reason") or "原因待更多证据确认")
                leader_descriptions.append(
                    f"{name}{f'({code})' if code else ''} {f'{boards}板' if boards else '首板待确认'}，{reason}"
                )
            if leader_descriptions:
                sentiment_lines.append(f"带队个股：{'；'.join(leader_descriptions)}。")
    judgment = str(data.get("judgment") or "当前更像快速轮动，尚未形成唯一主线。")
    if isinstance(sentiment, dict) and sentiment.get("board_quality"):
        judgment = f"{judgment} 当前封板质量{sentiment.get('board_quality')}，需结合炸板率判断分歧是否收敛。"
    blocks = [
        "📡 盘中扫描｜多条资金线同时异动",
        f"【结论】\n{conclusion}",
        _render_labeled_block("行业方向", industry_lines),
        _render_labeled_block("主题方向", theme_lines),
        _render_labeled_block("涨停情绪", sentiment_lines),
        f"【我的判断】\n{judgment}",
        _render_labeled_block(
            "后续观察",
            _names(data.get("watch_points")) or ["观察哪个方向继续扩散并形成主线"],
        ),
        FIXED_RISK_LINE,
    ]
    return "\n\n".join(block for block in blocks if block)


def _flow_sentence(value: object, *, subject: str = "板块", period: str = "") -> str:
    if value in (None, ""):
        return FLOW_UNAVAILABLE_LINE
    try:
        number = float(value)
    except (TypeError, ValueError):
        return FLOW_UNAVAILABLE_LINE
    direction = "净流入" if number >= 0 else "净流出"
    prefix = f"{period}主力" if period else f"{subject}主力"
    return f"{prefix}{direction} {_number(abs(number))} 亿元。"


def _render_labeled_block(label: str, lines: list[str]) -> str:
    body = _bullets(lines)
    return f"【{label}】\n{body}" if body else ""


def render_midday_review(data: dict[str, object]) -> str:
    regime = REGIME_LABELS.get(str(data.get("regime") or "neutral"), REGIME_LABELS["neutral"])
    summary = str(data.get("market_summary") or "上午市场以结构性轮动为主。")

    hot_lines: list[str] = []
    hot_sectors = data.get("hot_sectors")
    if isinstance(hot_sectors, list):
        for item in hot_sectors[:6]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "未命名方向")
            change = _number(item.get("change_pct"))
            flow = _flow_sentence(item.get("main_flow_1d_yi"), subject=name).removesuffix("。")
            hot_lines.append(f"{name}上涨 {change}%，{flow}。")
    if not hot_lines:
        hot_lines.append("暂未发现通过校验的强势方向。")

    stock_lines: list[str] = []
    stocks = data.get("stocks")
    if isinstance(stocks, list):
        for item in stocks[:6]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "未命名个股")
            reason = str(item.get("reason") or "进入观察范围，等待更多证据")
            stock_lines.append(f"{name}：{reason}。")
    if not stock_lines:
        stock_lines.append("当前没有通过校验的重点个股。")

    watch_lines = _names(data.get("afternoon_watch")) or ["观察成交额与强势方向扩散度"]
    blocks = [
        f"📋 午间复盘｜{regime}",
        f"【结论】\n{summary}",
        f"【市场状态】\n{regime}。{str(data.get('judgment') or '盘面仍需量能和持续性确认。')}",
        _render_labeled_block("热门方向", hot_lines),
        _render_labeled_block("值得跟踪", stock_lines),
        _render_labeled_block("下午看点", watch_lines),
        FIXED_RISK_LINE,
    ]
    return "\n\n".join(block for block in blocks if block)


def render_theme_query(data: dict[str, object]) -> str:
    theme = str(data.get("theme") or "主题")
    change_value = data.get("change_pct")
    change = _number(change_value)
    breadth_value = data.get("breadth_ratio")
    breadth = _number(float(breadth_value) * 100, digits=1) if breadth_value not in (None, "") else ""
    persistence = _optional_int(data.get("persistence_days"))
    flow_lines: list[str] = []
    missing_flow = False
    for days in (1, 3, 5, 10):
        value = data.get(f"main_flow_{days}d_yi")
        if value in (None, ""):
            missing_flow = True
            continue
        flow_lines.append(_flow_sentence(value, period=f"近{days}日"))
    if missing_flow:
        flow_lines.append("其余资金窗口暂未通过校验，本次不补写为 0。")
    change_text = f"涨幅 {change}%" if change_value not in (None, "") else "涨幅未核验"
    breadth_text = f"上涨扩散度 {breadth}%" if breadth_value not in (None, "") else "上涨扩散度未核验"
    persistence_text = f"连续活跃 {persistence} 个交易日" if persistence is not None else "连续活跃天数未核验"
    blocks = [
        f"🔎 主题查询｜{theme}近期表现",
        f"【结论】\n{str(data.get('conclusion') or data.get('judgment') or '当前证据仍需继续跟踪。')}",
        (
            "【数据状态】\n"
            f"数据截至 {str(data.get('as_of') or '日期待确认')}，"
            f"{str(data.get('trust_text') or '可信度待确认')}。"
        ),
        (
            "【系统观察】\n"
            f"{theme}{change_text}，{breadth_text}，{persistence_text}。"
        ),
        _render_labeled_block("资金流向", flow_lines),
        f"【我的判断】\n{str(data.get('judgment') or '暂按观察池处理，等待资金和价格进一步确认。')}",
        _render_labeled_block(
            "后续跟踪",
            _names(data.get("watch_points")) or ["观察资金持续性与板块扩散度"],
        ),
        FIXED_RISK_LINE,
    ]
    return "\n\n".join(block for block in blocks if block)


def _rows(data: dict[str, object], key: str) -> list[dict[str, object]]:
    values = data.get(key)
    if not isinstance(values, list):
        return []
    return [item for item in values if isinstance(item, dict)]


def render_close_review(data: dict[str, object]) -> str:
    as_of = str(data.get("as_of") or data.get("report_date") or "日期待确认")
    summary = str(data.get("market_summary") or "收盘结构仍需更多已校验证据确认。")
    blocks = [
        f"📊 收盘总结｜{as_of} 市场结构复盘",
        f"【结论】\n{summary}",
        f"【市场结构】\n{summary}",
    ]
    missing: list[str] = []

    strong_lines: list[str] = []
    for item in _rows(data, "strong_stocks")[:8]:
        name = str(item.get("name") or "未命名个股")
        theme = str(item.get("theme") or "题材待确认")
        reason = str(item.get("reason") or "强势原因待更多证据确认")
        strong_lines.append(f"{name}｜{theme}：{reason}。")
    if strong_lines:
        blocks.append(_render_labeled_block("强势股与题材", strong_lines))
    else:
        missing.append("强势股与题材")

    northbound = str(data.get("northbound_text") or "").strip()
    if northbound:
        blocks.append(f"【北向资金】\n{northbound.removesuffix('。')}。")
    else:
        missing.append("北向资金")

    sector_lines: list[str] = []
    for item in _rows(data, "sector_flows")[:8]:
        name = str(item.get("name") or "未命名板块")
        sector_lines.append(_flow_sentence(item.get("main_flow_1d_yi"), subject=name))
    if sector_lines:
        blocks.append(_render_labeled_block("板块资金", sector_lines))
    else:
        missing.append("板块资金")

    dragon_lines: list[str] = []
    for item in _rows(data, "dragon_tiger")[:8]:
        name = str(item.get("name") or "未命名个股")
        reason = str(item.get("reason") or "上榜原因待确认")
        flow = _flow_sentence(item.get("net_buy_yi"), subject="席位").removesuffix("。")
        dragon_lines.append(f"{name}：{flow}，{reason}。")
    if dragon_lines:
        blocks.append(_render_labeled_block("龙虎榜", dragon_lines))
    else:
        missing.append("龙虎榜")

    sentiment = data.get("sentiment")
    if isinstance(sentiment, dict):
        limit_up_count = int(float(sentiment.get("limit_up_count") or 0))
        open_board_count = int(
            float(sentiment.get("open_board_count") or sentiment.get("failed_limit_count") or 0)
        )
        open_board_rate_value = sentiment.get("open_board_rate_pct")
        open_board_rate = (
            float(open_board_rate_value)
            if open_board_rate_value not in (None, "")
            else (open_board_count / (limit_up_count + open_board_count) * 100.0)
            if limit_up_count + open_board_count > 0
            else 0.0
        )
        previous_count = int(float(sentiment.get("previous_limit_up_count") or 0))
        promotion_rate = float(sentiment.get("previous_promotion_rate_pct") or 0.0)
        sentiment_lines = [
            f"涨停池：涨停 {limit_up_count} 只，炸板 {open_board_count} 只，炸板率 {open_board_rate:.1f}%。",
            f"跌停 {int(float(sentiment.get('limit_down_count') or 0))} 只。",
            f"昨日涨停 {previous_count} 只，昨日涨停晋级率 {promotion_rate:.1f}%。",
            f"封板质量：{str(sentiment.get('board_quality') or '等待更多数据确认')}。",
        ]
        blocks.append(_render_labeled_block("情绪温度", sentiment_lines))

        ladder_lines: list[str] = []
        ladder = sentiment.get("board_ladder")
        if isinstance(ladder, dict):
            for height, names in sorted(
                ladder.items(), key=lambda item: int(str(item[0])) if str(item[0]).isdigit() else 0, reverse=True
            ):
                ladder_names = _names(names)
                if ladder_names:
                    ladder_lines.append(f"{height}连板：{'、'.join(ladder_names)}。")
        leading_stocks = sentiment.get("leading_stocks")
        if not ladder_lines and isinstance(leading_stocks, list):
            for item in leading_stocks[:8]:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "未命名个股")
                code = str(item.get("code") or "")
                board_count = int(float(item.get("board_count") or 0))
                change_pct = _number(item.get("change_pct"))
                reason = str(item.get("reason") or "涨停原因待更多证据确认")
                board_text = f"{board_count}板" if board_count > 0 else "首板待确认"
                ladder_lines.append(
                    f"{name}{f'({code})' if code else ''}：{board_text}，涨幅 {change_pct}%，{reason}。"
                )
        if ladder_lines:
            blocks.append(_render_labeled_block("连板梯队", ladder_lines))
        else:
            missing.append("连板梯队")

        reason_lines: list[str] = []
        reason_themes = sentiment.get("leading_themes") or sentiment.get("reason_themes")
        if isinstance(reason_themes, list):
            for item in reason_themes[:8]:
                if not isinstance(item, dict):
                    continue
                reason_lines.append(
                    f"{str(item.get('theme') or '未命名题材')}：{int(float(item.get('count') or 0))} 只涨停。"
                )
        if reason_lines:
            blocks.append(_render_labeled_block("涨停原因题材", reason_lines))
        else:
            missing.append("涨停原因题材")
    else:
        missing.extend(["涨停池/炸板/跌停/昨日涨停", "连板梯队", "涨停原因题材"])

    if missing:
        blocks.append(f"【证据缺口】\n暂缺通过校验的{'、'.join(missing)}数据，本次不作补推。")
    blocks.extend(
        [
            f"【我的判断】\n{str(data.get('judgment') or '市场结构仍需下一交易日继续验证。')}",
            _render_labeled_block(
                "后续观察",
                _names(data.get("watch_points")) or ["观察情绪修复与主线资金持续性"],
            ),
            FIXED_RISK_LINE,
        ]
    )
    return "\n\n".join(block for block in blocks if block)
