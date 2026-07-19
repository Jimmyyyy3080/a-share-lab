"""QQ response templates for Phase 1 stock-selection bot.

回复模板：用大白话，让不懂量化的散户也能看懂。
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from qq_bot.compliance import finalize_output
from qq_bot.qq_message_renderer import render_multi_sector_scan, render_rocket_launch, render_sector_anomaly


LINE = "——————————————"
STALE_DATA_WARNING = "数据过期警告：本报告基于旧行情数据，不适合用于今日复盘"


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
    if text.startswith("-"):
        return f"{text}%"
    return f"+{text}%"


def _emoji_pct(value: Any) -> str:
    """涨幅正负显示带颜色emoji"""
    try:
        v = float(value) if value is not None else 0
    except (ValueError, TypeError):
        return ""
    if v > 5:
            return " 🚀"
    if v > 2:
        return " 🔥"
    if v > 0:
        return " ↗️"
    if v < -5:
        return " 💥"
    if v < -2:
        return " ↘️"
    if v < 0:
        return " 📉"
    return " ➡️"


def _grade_label(grade: str) -> str:
    """评分等级翻译成大白话"""
    grade_map = {
        "A": "优秀",
        "B": "良好",
        "C": "一般",
        "D": "较差",
    }
    return grade_map.get(str(grade).upper(), str(grade))


def format_data_trust_status(data: dict[str, Any] | None) -> str:
    """Render compact data trust status without adding a disclaimer."""
    trust = data or {}
    status = _fmt(trust.get("status"), "unknown")
    latest = _fmt(trust.get("latest_trade_date"))
    realtime = trust.get("realtime") or {}
    daily = trust.get("daily_cache") or {}
    report = trust.get("report") or {}
    status_label = {
        "fresh": "可用",
        "degraded": "需复核",
        "stale": "待修复",
        "failed": "不可用",
    }.get(status, status)
    lines = [f"数据状态：{status}，可信日线：{latest}（{status_label}）。"]
    if realtime:
        rt_status = str(realtime.get("status") or "")
        rt_label = {
            "ok": "盘中行情可用",
            "market_closed": "已收盘",
            "open_not_checked": "盘中行情待核验",
            "failed": "盘中行情异常",
            "empty": "盘中行情暂空",
            "stale": "盘中行情延迟",
        }.get(rt_status, "盘中行情待确认")
        quote_time = _fmt(realtime.get("latest_quote_time"), "")
        lines.append(f"盘中行情：{rt_label}" + (f"，最近时间 {quote_time}" if quote_time else "。"))
    if daily:
        effective_date = _fmt(daily.get("effective_trade_date") or daily.get("trusted_effective_date") or latest)
        coverage_count = _fmt(daily.get("coverage_count") or daily.get("trusted_effective_count"), "0")
        raw_stock_count = daily.get("stock_count")
        try:
            stock_count_num = int(raw_stock_count or 0)
        except (TypeError, ValueError):
            stock_count_num = 0
        if stock_count_num > 0:
            stock_count = str(stock_count_num)
            coverage_text = f"{coverage_count}/{stock_count}"
        else:
            stock_count = "--"
            try:
                coverage_text = f"{coverage_count}（{float(daily.get('coverage_ratio') or daily.get('trusted_effective_ratio') or 0):.2%}）"
            except (TypeError, ValueError):
                coverage_text = coverage_count
        lines.append(f"日线基础：可信日线 {effective_date}，覆盖 {coverage_text}。")
        if daily.get("latest_cache_is_partial"):
            latest_cache_date = _fmt(daily.get("latest_cache_date"))
            latest_cache_count = _fmt(daily.get("latest_cache_stock_count"), "0")
            lines.append(f"最新缓存：{latest_cache_date} 覆盖不完整（{latest_cache_count}/{stock_count}），暂不作为正式日线。")
        elif daily.get("latest_cache_date"):
            lines.append(f"最新缓存：{_fmt(daily.get('latest_cache_date'))}，已通过覆盖检查。")
        action = str(daily.get("recommended_action") or "")
        if action:
            action_label = {
                "none": "暂无",
                "repair_recent_daily_coverage": "修复最近日线覆盖",
                "review_unexplained_missing": "复核无法解释的缺口",
                "inspect_daily_cache": "检查本地日线缓存",
            }.get(action, action)
            if action_label != "暂无":
                lines.append(f"建议动作：{action_label}。")
        reason = _fmt(daily.get("reason"), "")
        if reason and not any(token in reason for token in ("cache", "market_sync", "artifact", "fresh")):
            lines.append(f"说明：{reason}")
    elif trust.get("reason"):
        reason = _fmt(trust.get("reason"), "")
        if reason and not any(token in reason for token in ("cache", "market_sync", "artifact", "fresh")):
            lines.append(f"说明：{reason}")
    if report:
        report_label = {
            "fresh": "可用",
            "degraded": "部分可用，需复核",
            "stale": "待更新",
            "failed": "不可用",
        }.get(str(report.get("status") or ""), _fmt(report.get("status")))
        lines.append(f"报告状态：{report_label}。")
    lines.append("风险提示：仅供研究观察，需结合人工复核。")
    if status == "stale":
        lines.append(STALE_DATA_WARNING)
    if status == "failed":
        lines.append("数据故障：关键数据缺失，暂停正式推送，仅保留故障提示。")
    return "\n".join(lines)


def format_market_sync_status(data: dict[str, Any]) -> str:
    if not data.get("available"):
        return finalize_output(f"🔄 【最近同步状态】\n{_fmt(data.get('reason'), '尚无同步记录。')}")
    try:
        coverage = f"{float(data.get('coverage_ratio') or 0):.2%}"
    except (TypeError, ValueError):
        coverage = "--"
    lines = [
        "🔄 【最近同步状态】",
        f"结果：{_fmt(data.get('result'))}",
        f"目标交易日：{_fmt(data.get('target_date'))}",
        f"最终覆盖：{_fmt(data.get('final_count'), '0')}，缺失：{_fmt(data.get('missing_count'), '0')}",
        f"覆盖率：{coverage}",
        f"腾讯记录：{_fmt(data.get('tencent_count'), '0')}，mootdx补齐：{_fmt(data.get('mootdx_fill_count'), '0')}",
    ]
    if data.get("reason"):
        lines.append(f"说明：{_fmt(data.get('reason'))}")
    lines.append("说明：同步状态仅反映公开数据整理过程，不构成投资建议。")
    return finalize_output("\n".join(lines))


def format_data_unavailable_response(title: str, trust: dict[str, Any] | None) -> str:
    """Render stale/failed data warning for market-sensitive Q&A."""
    lines = [
        f"📌 【{_fmt(title, '数据状态提示')}】",
        format_data_trust_status(trust),
        "暂停正常分析：当前数据未达到正式问答标准。",
        "建议先更新数据并做人工复核，再阅读观察池或个股结论。",
    ]
    return finalize_output("\n".join(lines))


def format_permission_status(tier: str, allowed_features: list[str]) -> str:
    feature_text = "、".join(allowed_features[:12]) if allowed_features else "帮助"
    lines = [
        "🔐 【我的权限】",
        f"当前级别：{_fmt(tier)}",
        f"可用功能：{feature_text}",
        "说明：权限仅控制研究内容和数据整理服务，不代表投资顾问服务。",
    ]
    return finalize_output("\n".join(lines))


def format_runtime_status(data: dict[str, Any]) -> str:
    return finalize_output(
        "\n".join(
            [
                "🧭 【版本状态】",
                f"构建版本：{_fmt(data.get('build_version'), 'unknown')}",
                f"进程启动：{_fmt(data.get('started_at'), '--')}",
                f"研究 V2：{_fmt(data.get('research_v2_rollout'), 'off')}",
                f"大模型：{'已启用' if data.get('llm_enabled') else '未启用'} / {_fmt(data.get('llm_provider'), 'disabled')}",
                f"实时数据源：{_fmt(data.get('realtime_source'), 'local')}",
                f"盘中 V2：{'已启用' if data.get('intraday_v2_enabled') else '未启用'}",
            ]
        )
    )


def format_daily_report_status(data: dict[str, Any], *, limited: bool = False) -> str:
    trust = data.get("trust_status") or {}
    lines = ["📋 【今日报告状态】", format_data_trust_status(trust)]
    if limited:
        lines.append("有限状态：当前级别只展示报告是否可用；完整文件信息需 basic 或更高级别。")
        lines.append(f"报告可用：{'是' if data.get('available') else '否'}")
        return finalize_output("\n".join(lines))
    lines.append(f"报告可用：{'是' if data.get('available') else '否'}")
    if data.get("filename"):
        lines.append(f"报告文件：{data.get('filename')}")
    if data.get("modified_time"):
        lines.append(f"更新时间：{data.get('modified_time')}")
    if data.get("push_types"):
        lines.append(f"推送类型：{'、'.join(str(item) for item in data.get('push_types'))}")
    if data.get("reason"):
        lines.append(f"说明：{data.get('reason')}")
    return finalize_output("\n".join(lines))


def format_report_preference(mode: str) -> str:
    label = "摘要版" if mode == "summary" else "完整版"
    return finalize_output(f"📋 报告推送偏好已设置为：{label}。")


def format_watch_pool_explanation(data: dict[str, Any]) -> str:
    if not data or data.get("missing_evidence") == ["agent_stock_pool"]:
        return finalize_output("观察池解释：本地观察池暂无该标的记录。")
    lines = [
        f"🔎 【为什么进观察池】{_fmt(data.get('name'))}({_fmt(data.get('code'))})",
        f"评分/级别：{_fmt_num(data.get('score'))} / {_fmt(data.get('level'))}",
    ]
    reason = _fmt(data.get("entry_reason"), "")
    if reason:
        lines.append(f"观察理由：{reason[:160]}")
    factors = data.get("factor_contributions") or []
    if factors:
        lines.append("因子贡献：")
        for item in factors[:6]:
            lines.append(f"• {_fmt(item.get('name'))}: {_fmt(item.get('value'))}")
    sources = data.get("sources") or []
    if sources:
        lines.append(f"来源：{'、'.join(str(source) for source in sources)}")
    missing = data.get("missing_evidence") or []
    if missing:
        lines.append(f"缺失证据：{'、'.join(str(item) for item in missing)}")
    risks = data.get("risks") or []
    if risks:
        lines.append(f"风险与限制：{'；'.join(str(item) for item in risks[:3])}")
    return finalize_output("\n".join(lines))


def format_agent_evidence_sections(evidence: dict[str, Any]) -> str:
    """Render the same auditable evidence footer for deterministic and LLM replies."""
    lines: list[str] = []
    entity = evidence.get("resolved_target") or {}
    if entity:
        lines.append(
            f"解析对象：{_fmt(entity.get('name'))}({_fmt(entity.get('canonical_id'))})，"
            f"置信度={_fmt_num(evidence.get('entity_confidence'))}"
        )
    for item in (evidence.get("evidence_items") or [])[:10]:
        cache_label = "hit" if item.get("cache_hit") else "miss"
        lines.append(
            f"证据 {item.get('evidence_id')}：{_fmt(item.get('source'))} | "
            f"{_fmt(item.get('as_of'))} | { _fmt(item.get('status'))} | cache={cache_label}"
        )
    factors = evidence.get("factor_contributions") or {}
    for label, key in (("正向因子", "positive"), ("负向因子", "negative")):
        values = factors.get(key) or []
        if values:
            rendered = "；".join(
                f"{_fmt(item.get('factor'))}={_fmt(item.get('value'))}[{_fmt(item.get('source_tool'))}]"
                for item in values[:6]
            )
            lines.append(f"{label}：{rendered}")
    missing = factors.get("missing") or []
    if missing:
        lines.append(f"缺失因子：{'、'.join(str(item) for item in missing)}")
    conflicts = evidence.get("conflicts") or []
    if conflicts:
        lines.append(f"证据冲突：{'、'.join(str(item.get('metric')) for item in conflicts[:5])}，需人工复核。")
    lines.append("研究边界：仅做数据整理和研究观察，不构成投资建议，不提供自动交易或实盘下单。")
    return "\n".join(lines)


def format_agent_clarification(query: dict[str, Any]) -> str:
    reason = str(query.get("clarification_reason") or "")
    if reason == "missing_context":
        body = "需要你补充股票代码或名称，例如：天华新能财报、300390公告。"
    elif reason == "unsafe_or_unsupported_request":
        body = "该请求超出研究观察边界。机器人不提供交易指令、自动交易或实盘下单。"
    else:
        candidates = query.get("clarification_candidates") or []
        if candidates:
            rendered = []
            for item in candidates[:5]:
                name = _fmt(item.get("name"))
                canonical_id = _fmt(item.get("canonical_id"))
                if item.get("kind") == "sector":
                    rendered.append(f"板块：{name}")
                else:
                    rendered.append(f"股票：{name}({canonical_id})")
            options = "、".join(rendered)
            body = (
                f"需要你确认研究对象：{options}。"
                "QQ群中请再次 @机器人，回复完整板块名、股票名或 6 位代码。"
            )
        else:
            body = "需要你补充或确认股票/板块名称；当前没有足够把握自动匹配。"
    return finalize_output(f"🔎 【请确认研究对象】\n{body}")


def format_today_alert_summary(data: dict[str, Any]) -> str:
    latest = data.get("latest_event") or {}
    lines = [
        "📡 【今日预警摘要】",
        f"今日预警：{_fmt(data.get('count'), '0')} 条",
        f"最高级别：{_fmt(data.get('highest_severity'), '暂无')}",
    ]
    if latest:
        lines.extend(
            [
                f"最近事件：{_fmt(latest.get('target'))}",
                f"事件类型：{_fmt(latest.get('event_type'))}",
                f"事件来源：{_fmt(latest.get('source') or data.get('source'))}",
                f"触发原因：{_fmt(latest.get('reason'), '')[:160]}",
            ]
        )
    else:
        lines.append("最近事件：暂无")
    if data.get("data_status"):
        lines.append(f"数据状态：{_fmt(data.get('data_status'))}")
    lines.append("说明：预警只代表研究观察信号，最后动作必须人工复核。")
    return finalize_output("\n".join(lines))


def format_last_push_status(data: dict[str, Any]) -> str:
    if not data.get("available"):
        return finalize_output(f"📨 【最近一次推送状态】\n{_fmt(data.get('reason'), '暂无推送记录。')}")
    lines = [
        "📨 【最近一次推送状态】",
        f"时间：{_fmt(data.get('timestamp'))}",
        f"功能：{_fmt(data.get('feature_name'))}",
        f"目标：{_fmt(data.get('target_type'))}:{_fmt(data.get('target_id'))}",
        f"级别：{_fmt(data.get('tier'))}",
        f"数据状态：{_fmt(data.get('data_status'))}",
        f"发送结果：{'成功' if data.get('send_result') else '失败'}",
        "说明：状态来自本地审计记录，不包含消息正文或敏感凭据。",
    ]
    return finalize_output("\n".join(lines))


def format_realtime_source_health(data: dict[str, Any]) -> str:
    lines = [
        "🩺 【数据源健康状态】",
        f"总体状态：{_fmt(data.get('status'))}",
        f"实时源：{_fmt(data.get('source'))}",
        f"行情：{_fmt(data.get('quote_status'))}，stale={_fmt(data.get('quote_stale'))}",
        f"板块：{_fmt(data.get('sector_status'))}，stale={_fmt(data.get('sector_stale'))}",
        f"最新行情时间：{_fmt(data.get('latest_quote_time'))}",
        f"是否交易时间：{_fmt(data.get('trading_time'))}",
    ]
    if data.get("reason"):
        lines.append(f"说明：{_fmt(data.get('reason'))}")
    lines.append("说明：健康状态只用于判断数据可用性，不构成投资建议。")
    return finalize_output("\n".join(lines))


def format_watch_pool_trend(data: dict[str, Any]) -> str:
    lines = [
        "📌 【观察池变化趋势】",
        f"状态：{_fmt(data.get('status'))}",
        f"当前数量：{_fmt(data.get('current_count'), '0')}，上一轮：{_fmt(data.get('previous_count'), '0')}",
    ]
    for label, key in [("新增", "added"), ("移出", "removed"), ("变化", "changed")]:
        items = data.get(key) or []
        if items:
            text = "、".join(f"{_fmt(item.get('name'))}({_fmt(item.get('code'))})：{_fmt(item.get('reason'))}" for item in items[:5])
            lines.append(f"{label}：{text}")
        else:
            lines.append(f"{label}：暂无")
    if data.get("reason"):
        lines.append(f"说明：{_fmt(data.get('reason'))}")
    sources = data.get("sources") or []
    if sources:
        lines.append(f"来源：{'、'.join(str(source) for source in sources)}")
    lines.append("说明：观察池变化只用于研究复盘，需人工确认。")
    return finalize_output("\n".join(lines))


def _append_data_trust(lines: list[str], trust: dict[str, Any] | None) -> None:
    if trust:
        lines.append(LINE)
        lines.append(format_data_trust_status(trust))


def format_stock_quote(data: dict[str, Any]) -> str:
    """查个股行情 — 小白版"""
    if not data:
        return finalize_output("未找到这只股票，试试输入6位代码或者完整的中文名称。")

    name = _fmt(data.get("name"))
    code = _fmt(data.get("code"))
    price = _fmt_num(data.get("price"))
    change = data.get("change_pct")

    lines = [f"📈 {name}（{code}）"]
    if price and price != "--":
        if change is not None:
            lines.append(f"现价：{price}元  {_pct(change)}{_emoji_pct(change)}")
        else:
            lines.append(f"参考价：{price}元")
    else:
        lines.append(f"代码：{code}  最新交易日：{_fmt(data.get('latest_trade_date'))}")

    _append_data_trust(lines, data.get("data_trust_status"))

    lines.append(LINE)

    # 量价信息
    open_p = _fmt_num(data.get("open"))
    high = _fmt_num(data.get("high"))
    low = _fmt_num(data.get("low"))
    if open_p != "--":
        lines.append(f"今日区间：最高{high}  最低{low}  开盘{open_p}")
    amount = _fmt_num(data.get("amount_yi"))
    if amount != "--":
        lines.append(f"成交额：{amount}亿")

    lines.append(LINE)

    # 量化评分（简单说人话）
    score = data.get("final_score")
    grade = data.get("grade")
    if score is not None or grade:
        score_text = f"{_fmt_num(score)}分" if score is not None else ""
        grade_text = _grade_label(grade) if grade else ""
        label = f"{grade_text}（{score_text}）" if score_text else grade_text
        lines.append(f"📊 综合评估：{label}")

    # 观察理由
    reason = str(data.get("entry_reason") or data.get("avoid_reason") or "")
    if reason and reason not in ("--", "暂无明确观察理由", "nan", ""):
        # 把技术术语转成大白话
        reason = reason.replace("放量", "成交量明显放大")
        reason = reason.replace("缩量", "成交量缩小")
        reason = reason.replace("突破", "冲过了")
        reason = reason.replace("均线", "均价线")
        lines.append(f"💡 简单说：{reason[:100]}")

    return finalize_output("\n".join(lines))


def format_deep_analysis(data: dict[str, Any] | None) -> str:
    """深度分析 — 小白版"""
    if not data:
        return finalize_output("没找到这只股票的详细数据。")

    stock = data.get("stock") or {}
    name = _fmt(data.get("name"))
    code = _fmt(data.get("code"))
    score = stock.get("final_score")
    grade = _grade_label(stock.get("grade"))

    lines = [
        f"📊 【{name}（{code}）深度观察】",
        LINE,
        f"综合评分：{_fmt_num(score)}分 —— {grade}",
    ]
    _append_data_trust(lines, data.get("data_trust_status"))
    lines.extend(["", "📐 技术面怎么看："])

    # 技术面 — 翻译成人话
    professional = data.get("professional") or {}
    akquant = data.get("akquant") or {}
    chan = data.get("chan") or {}

    prof_level = professional.get("professional_level") or stock.get("professional_level") or ""
    akq_level = akquant.get("akquant_factor_level") or stock.get("akq_level") or ""

    # 简单说明
    if prof_level:
        level_text = {"strong": "较强", "weak": "偏弱", "neutral": "中性", "A": "强", "B": "中等", "C": "偏弱", "D": "弱"}
        lines.append(f"• 趋势信号：{level_text.get(str(prof_level).lower(), prof_level)}")

    if akq_level:
        level_text = {"strong": "表现不错", "weak": "表现偏弱", "neutral": "表现一般", "A": "各项指标不错", "B": "中等水平", "C": "偏弱", "D": "较弱"}
        lines.append(f"• 综合指标：{level_text.get(str(akq_level).lower(), akq_level)}")

    # 观察理由
    reason = str(stock.get("entry_reason") or stock.get("avoid_reason") or "")
    if reason and reason not in ("--", "暂无明确观察理由", "nan", "", "None"):
        lines.append("")
        lines.append(f"📌 关注理由：{reason[:120]}")

    return finalize_output("\n".join(lines))


def format_market_index(data: dict[str, Any]) -> str:
    """市场状态 — 大白话版"""
    regime = _fmt(data.get("regime"))
    temp = data.get("temperature")

    temp_text = ""
    if temp is not None:
        try:
            t = float(temp)
            if t > 70:
                temp_text = "🔥 市场偏热，注意风险"
            elif t > 50:
                temp_text = "🌤️ 市场情绪不错"
            elif t > 30:
                temp_text = "☁️ 市场偏冷，观望为主"
            else:
                temp_text = "❄️ 市场冷清，谨慎为上"
        except (ValueError, TypeError):
            pass

    lines = ["📊 【今日市场速览】", LINE]
    if regime and regime != "unknown":
        lines.append(f"市场状态：{regime}")
    if temp_text:
        lines.append(temp_text)

    _append_data_trust(lines, data.get("data_trust_status"))

    lines.append(LINE)
    up = _fmt(data.get("up_count"))
    down = _fmt(data.get("down_count"))
    flat = _fmt(data.get("flat_count"))
    lines.append(f"涨：{up}家    跌：{down}家    平：{flat}家")

    amount = _fmt_num(data.get("total_amount_yi"))
    if amount != "--":
        lines.append(f"两市成交：{amount}亿")

    ma20 = data.get("above_ma20_ratio")
    if ma20 is not None:
        try:
            r = float(ma20) * 100
            lines.append(f"站上20日均线的股票：{r:.1f}%")
        except (ValueError, TypeError):
            pass

    return finalize_output("\n".join(lines))


def format_sector_ranking(data: list[dict[str, Any]], data_trust_status: dict[str, Any] | None = None) -> str:
    """板块排名 — 小白版"""
    if not data:
        lines = ["暂无板块排名数据。"]
        _append_data_trust(lines, data_trust_status)
        return finalize_output("\n".join(lines))

    lines = ["📊 【今日哪些板块涨得好】", LINE]
    _append_data_trust(lines, data_trust_status)
    lines.append(LINE)
    for index, item in enumerate(data[:10], start=1):
        name = _fmt(item.get("name"))
        pct = _pct(item.get("change_pct"))
        lead = _fmt(item.get("lead_stock"))
        lead_text = f" 领涨：{lead}" if lead != "--" else ""
        lines.append(f"{index}. {name}  {pct}{lead_text}")

    lines.append("")
    lines.append("⚡ 板块轮动快，仅供参考观察")
    return finalize_output("\n".join(lines))


def format_sector_topic(data: dict[str, Any]) -> str:
    """Format concept/sector topic answer from local artifacts."""
    topic = _fmt(data.get("topic"), "主题")
    boards = data.get("boards") or []
    stocks = data.get("stocks") or []
    sources = data.get("sources") or []
    lines = [
        f"📊 【{topic}方向研究观察】",
    ]
    trust = data.get("data_trust_status") if isinstance(data.get("data_trust_status"), dict) else {}
    _append_data_trust(lines, trust)
    effective_date = str(data.get("latest_trade_date") or trust.get("latest_trade_date") or "")
    if effective_date:
        lines.append(f"行情有效日：{effective_date}。")
    if sources:
        lines.append(f"主要来源：{'、'.join(str(source) for source in sources)}")
    lines.append(LINE)

    if boards:
        lines.append("相关板块：")
        for item in boards[:5]:
            lead = _fmt(item.get("lead_stock"))
            lead_text = f"，领涨：{lead}" if lead != "--" else ""
            lines.append(f"• {_fmt(item.get('name'))} {_pct(item.get('change_pct'))}{lead_text}")
    else:
        lines.append("相关板块：本地板块摘要里暂无直接命中。")

    if stocks:
        lines.append("")
        lines.append("观察池相关标的：")
        for item in stocks[:5]:
            level = _fmt(item.get("level"), "未分级")
            score = _fmt_num(item.get("score"))
            lines.append(f"• {_fmt(item.get('name'))}({_fmt(item.get('code'))}) {level}，评分 {score}")
    else:
        lines.append("")
        lines.append("观察池相关标的：暂无直接命中。")

    lines.extend([
        "",
        f"风险提示：{_fmt(data.get('risk_note'), '板块轮动快，仅供研究观察，需人工复核。')}",
    ])
    return finalize_output("\n".join(lines))


def format_rocket_alert(data: dict[str, Any]) -> str:
    """火箭发射监测 — 小白版"""
    if not data or not data.get("code"):
        return finalize_output("🚀 【火箭监测】\n当前没有观察到符合条件的异动。")

    name = _fmt(data.get("name"))
    code = _fmt(data.get("code"))
    pct = _pct(data.get("pct_20d"))
    price = _fmt_num(data.get("price"))
    amount = _fmt_num(data.get("amount_yi"))

    lines = [
        f"🚀 【火箭监测】{name}（{code}）",
        LINE,
        f"近期走势：{pct} ↑",
    ]
    if price != "--":
        lines.append(f"参考价：{price}元")
    if amount != "--":
        lines.append(f"成交额：{amount}亿")
    _append_data_trust(lines, data.get("data_trust_status"))

    return finalize_output("\n".join(lines))


_DIGEST_THEME_KEYWORDS = {
    "医药": ("生物制品", "医疗", "医药", "制药", "药"),
    "半导体": ("半导体", "芯片"),
}


def _alert_id_short(event: dict[str, Any]) -> str:
    value = _fmt(event.get("event_id"))
    return value if value == "--" else value[:8]


def _alert_time_hm(value: Any) -> str:
    text = _fmt(value)
    try:
        return datetime.fromisoformat(text).strftime("%H:%M")
    except ValueError:
        match = re.search(r"\b(\d{2}:\d{2})", text)
        return match.group(1) if match else "--"


def _compact_alert_data_line(data_trust_status: dict[str, Any] | None) -> str:
    trust = data_trust_status or {}
    latest = _fmt(trust.get("latest_trade_date"), "")
    date_text = f"日线截至 {latest}" if latest else "数据日期待确认"
    realtime = trust.get("realtime") or {}
    realtime_status = str(realtime.get("status") or "").lower()
    quote_time = _alert_time_hm(realtime.get("latest_quote_time"))
    if realtime_status in {"fresh", "ok"} and quote_time != "--":
        realtime_text = f"盘中行情截至 {quote_time}"
    else:
        realtime_text = "盘中实时行情尚未核验"
    return f"数据：{date_text}；{realtime_text}。"


def _digest_targets(event: dict[str, Any]) -> list[str]:
    targets = [str(item.get("target") or "").strip() for item in event.get("events") or []]
    targets = [target for target in targets if target]
    if targets:
        return targets
    reason = str(event.get("reason") or "")
    if "：" in reason:
        return [part.strip() for part in reason.split("：", 1)[1].split("、") if part.strip()]
    return []


def _digest_theme(targets: list[str]) -> tuple[str, str]:
    themes = [
        theme
        for theme, keywords in _DIGEST_THEME_KEYWORDS.items()
        if any(any(keyword in target for keyword in keywords) for target in targets)
    ]
    if themes == ["医药", "半导体"]:
        return "医药与半导体同步升温", "热点主要集中在医药和半导体方向，先观察是否持续扩散。"
    if len(themes) == 1:
        return f"{themes[0]}方向升温", f"热点主要集中在{themes[0]}方向，先观察是否持续扩散。"
    return "多板块出现异动", "多个方向同时出现变化，先观察热点是否继续扩散。"


def _sector_numbers(event: dict[str, Any]) -> tuple[float | None, int | None]:
    evidence = event.get("evidence") or {}
    change = evidence.get("change_pct")
    breadth = evidence.get("breadth")
    reason = str(event.get("reason") or "")
    if change is None:
        match = re.search(r"涨幅\s*([+-]?\d+(?:\.\d+)?)%", reason)
        change = float(match.group(1)) if match else None
    if breadth is None:
        match = re.search(r"扩散家数\s*(\d+)", reason)
        breadth = int(match.group(1)) if match else None
    try:
        parsed_change = float(change) if change is not None else None
    except (TypeError, ValueError):
        parsed_change = None
    try:
        parsed_breadth = int(breadth) if breadth is not None else None
    except (TypeError, ValueError):
        parsed_breadth = None
    return parsed_change, parsed_breadth


def _alert_footer(event: dict[str, Any]) -> str:
    return f"时间：{_alert_time_hm(event.get('event_time'))}｜编号：{_alert_id_short(event)}"


def _render_digest_alert(event: dict[str, Any], data_trust_status: dict[str, Any] | None) -> list[str]:
    targets = _digest_targets(event)
    title, view = _digest_theme(targets)
    target_text = "、".join(targets) if targets else "多个方向"
    return [
        f"📡【盘中观察｜{title}】",
        f"本轮出现 {len(targets) or 1} 条板块异动：{target_text}。",
        f"怎么看：{view}",
        _compact_alert_data_line(data_trust_status),
        _alert_footer(event),
    ]


def _render_sector_alert(event: dict[str, Any], data_trust_status: dict[str, Any] | None) -> list[str]:
    target = _fmt(event.get("target"), "板块")
    change, breadth = _sector_numbers(event)
    evidence = event.get("evidence") or {}
    leaders = evidence.get("lead_stocks") or []
    catalyst_news = evidence.get("catalyst_news") or []
    if change is not None and breadth is not None:
        fact = f"板块上涨 {change:.2f}%，{breadth} 只个股同步走强。"
        if leaders:
            names = "、".join(leaders[:3])
            if len(leaders) > 3:
                names += "等"
            fact += f"领涨：{names}。"
    else:
        fact = _fmt(event.get("reason"), "板块出现盘中异动")
    if change is not None and breadth is not None:
        if change >= 5:
            view = "板块涨幅较大，短线情绪较强，重点观察能否持续放量及领涨股是否封板。"
        elif change >= 3:
            if (breadth or 0) >= 20:
                view = "涨幅适中但扩散面较广，短线热度有所提升，重点观察持续性。"
            else:
                view = "涨幅适中，关注后续资金是否持续跟进及板块内个股是否形成合力。"
        elif change >= 1.5:
            view = "板块温和异动，观察后续是否有进一步资金流入的信号。"
        else:
            view = "板块出现盘中异动，重点观察持续性和扩散情况。"
    else:
        view = "板块出现盘中异动，重点观察持续性和扩散情况。"
    cat_config = [
        ("海外催化", "海外催化"),
        ("政策消息", "政策催化"),
        ("行业消息", "行业消息"),
        ("公司公告", "公司公告"),
    ]
    catalyst_lines = ["原因："]
    for key, label in cat_config:
        items = (catalyst_news or {}).get(key, [])
        if items:
            text = items[0]["title"]
            if len(items) > 1:
                text += "等"
            catalyst_lines.append(f"  {label}：{text}")
        else:
            catalyst_lines.append(f"  {label}：无")
    catalyst_block = "\n".join(catalyst_lines)
    return [
        f"📊【板块异动｜{target}】",
        f"发生了什么：{fact}",
        f"怎么看：{view}",
        catalyst_block,
        _compact_alert_data_line(data_trust_status),
        _alert_footer(event),
    ]


def _render_generic_intraday_alert(
    event: dict[str, Any],
    data_trust_status: dict[str, Any] | None,
) -> list[str]:
    event_type = _fmt(event.get("event_type"), "intraday")
    target = _fmt(event.get("target"), "盘中事件")
    reason = _fmt(event.get("reason"), "出现盘中变化")
    if event_type == "source_fault":
        source = _fmt(event.get("source"), "未知来源")
        return [
            f"📡【数据源异常｜{source}】",
            f"发生了什么：{reason}",
            "影响：相关盘中预警暂时无法正常更新。",
            _compact_alert_data_line(data_trust_status),
            _alert_footer(event),
        ]
    if event_type == "data_status":
        return [
            "⏸️【预警暂停｜数据未通过检查】",
            f"发生了什么：{reason}",
            "影响：盘中预警暂停，避免使用过期或不完整数据。",
            _compact_alert_data_line(data_trust_status),
            _alert_footer(event),
        ]
    if event_type in {"watch_pool_stock", "watch_pool_stock_move"}:
        return [
            f"📈【个股异动｜{target}】",
            f"发生了什么：{reason}",
            "怎么看：异动幅度较大，需要结合成交持续性和实时行情复核。",
            _compact_alert_data_line(data_trust_status),
            _alert_footer(event),
        ]
    return [
        f"📡【盘中观察｜{target}】",
        f"发生了什么：{reason}",
        "怎么看：这是模型捕捉到的盘中变化，需要结合实时行情确认。",
        _compact_alert_data_line(data_trust_status),
        _alert_footer(event),
    ]


def format_intraday_alert(event: dict[str, Any], data_trust_status: dict[str, Any] | None = None) -> str:
    """Render a concise intraday observation without leaking internal event fields."""
    event_type = _fmt(event.get("event_type"), "intraday")
    if event_type == "rocket_launch":
        trust = data_trust_status or {}
        return finalize_output(
            render_rocket_launch(
                event,
                daily_trade_date=str(trust.get("latest_trade_date") or ""),
            )
        )
    if event_type == "alert_digest":
        industries: list[dict[str, Any]] = []
        themes: list[dict[str, Any]] = []
        child_events = event.get("events") or []
        for child in child_events:
            if not isinstance(child, dict):
                continue
            evidence = child.get("evidence") or {}
            item = {
                "name": child.get("target") or "未命名方向",
                "change_pct": evidence.get("change_pct"),
                "main_flow_1d_yi": evidence.get("main_flow_1d_yi"),
            }
            category = str(evidence.get("sector_kind") or child.get("category") or "industry")
            (themes if category in {"theme", "concept"} else industries).append(item)
        if not industries and not themes:
            industries = [{"name": target} for target in _digest_targets(event)]
        sentiment = event.get("sentiment") if isinstance(event.get("sentiment"), dict) else {}
        leading_themes = sentiment.get("leading_themes") if isinstance(sentiment, dict) else []
        top_theme = leading_themes[0] if isinstance(leading_themes, list) and leading_themes else {}
        top_theme_name = str(top_theme.get("theme") or "") if isinstance(top_theme, dict) else ""
        judgment = (
            f"{top_theme_name}的封板聚集度暂时领先，资金更接近集中进攻；仍要观察炸板率是否回落。"
            if top_theme_name
            else "多个方向同时活跃，当前先按快速轮动观察。"
        )
        return render_multi_sector_scan(
            {
                "industries": industries,
                "themes": themes,
                "sentiment": sentiment,
                "judgment": judgment,
                "watch_points": ["观察哪个方向继续扩散并形成主线"],
            }
        )
    elif event_type in {"sector_lift", "concept_lift"}:
        change, breadth = _sector_numbers(event)
        evidence = event.get("evidence") or {}
        catalyst_titles: list[str] = []
        catalyst_news = evidence.get("catalyst_news") or {}
        if isinstance(catalyst_news, dict):
            for items in catalyst_news.values():
                if not isinstance(items, list):
                    continue
                catalyst_titles.extend(
                    str(item.get("title") or "").strip()
                    for item in items
                    if isinstance(item, dict) and str(item.get("title") or "").strip()
                )
        if change is not None and change >= 5:
            judgment = "板块涨幅较大、短线情绪较强，需继续确认量能与前排稳定性。"
        elif change is not None and change >= 3 and (breadth or 0) >= 20:
            judgment = "涨幅与扩散面同步改善，更接近资金集中活跃。"
        else:
            judgment = "当前先按短线资金试探观察，持续性仍需验证。"
        return render_sector_anomaly(
            {
                "sector": event.get("target") or "板块",
                "change_pct": change,
                "advancing_count": breadth,
                "member_count": evidence.get("member_count"),
                "main_flow_1d_yi": evidence.get("main_flow_1d_yi"),
                "leaders": evidence.get("lead_stocks") or [],
                "catalysts": catalyst_titles,
                "judgment": judgment,
                "watch_points": ["观察是否继续放量", "观察前排和板块扩散能否延续"],
            }
        )
    else:
        lines = _render_generic_intraday_alert(event, data_trust_status)
    return finalize_output("\n".join(lines))


def format_alert_feedback(data: dict[str, Any]) -> str:
    if not data.get("ok"):
        return finalize_output(f"📊 【预警反馈】\n反馈未记录：{_fmt(data.get('reason'))}")
    label = "有用" if data.get("label") == "useful" else "无效"
    return finalize_output(
        f"📊 【预警反馈】\n预警编号：{_fmt(data.get('event_id'))}\n反馈：{label}\n"
        "反馈将用于生成阈值建议，任何调整仍需 internal 用户手动确认。"
    )


def format_alert_evaluation_status(data: dict[str, Any]) -> str:
    latency = data.get("processing_latency_ms") or {}
    quote_age = data.get("quote_age_seconds") or {}
    rate = data.get("labeled_false_positive_rate")
    rate_text = "样本不足" if rate is None else f"{float(rate):.1%}"
    replay = data.get("replay") or {}
    return finalize_output(
        "\n".join(
            [
                "📊 【预警评测状态】",
                f"轮询次数：{int(data.get('poll_count') or 0)}",
                f"发送/抑制：{int(data.get('emitted_count') or 0)} / {int(data.get('suppressed_count') or 0)}",
                f"已标注误报率：{rate_text}",
                f"处理延迟平均/P95：{_fmt_num(latency.get('average'))} / {_fmt_num(latency.get('p95'))} ms",
                f"行情年龄平均/P95：{_fmt_num(quote_age.get('average'))} / {_fmt_num(quote_age.get('p95'))} 秒",
                f"数据源切换（个股/板块）：{int(data.get('stock_source_switches') or 0)} / {int(data.get('sector_source_switches') or 0)}",
                f"fallback/源故障：{int(data.get('fallback_count') or 0)} / {int(data.get('source_failure_count') or 0)}",
                f"回放估算漏报：{int(replay.get('missed_alert_estimate') or 0)}",
            ]
        )
    )


def format_alert_threshold_recommendation(data: dict[str, Any]) -> str:
    recommendations = data.get("recommendations") or []
    if not recommendations:
        return finalize_output("📐 【预警阈值建议】\n当前有效反馈样本不足，至少需要同类 10 条反馈。")
    lines = ["📐 【预警阈值建议】"]
    for item in recommendations:
        invalid_percent = float(item.get("invalid_ratio") or 0) * 100
        lines.append(
            f"{_fmt(item.get('id'))}：{_fmt(item.get('event_type'))}，样本 {int(item.get('sample_count') or 0)}，"
            f"无效比例 {_pct(invalid_percent)}"
        )
    lines.append("发送“应用预警阈值建议+编号”后才会生效。")
    return finalize_output("\n".join(lines))


def format_alert_threshold_change(data: dict[str, Any]) -> str:
    if not data.get("ok"):
        return finalize_output(f"📐 【预警阈值】\n操作未执行：{_fmt(data.get('reason'))}")
    return finalize_output(
        f"📐 【预警阈值】\n操作：{_fmt(data.get('action'))}\n"
        f"当前阈值：{data.get('active_thresholds') or {}}\n仅影响研究预警，不涉及任何交易操作。"
    )


def format_daily_review(data: dict[str, Any]) -> str:
    """每日复盘 — 小白版"""
    date = _fmt(data.get("date") or data.get("latest_trade_date"))
    market = data.get("market") or {}
    sectors = data.get("sectors") or []
    picks = data.get("picks") or []
    signal = _fmt(data.get("signal_summary"), "以本地数据为准")

    sector_names = "、".join(_fmt(s.get("name")) for s in sectors[:3]) if sectors else "暂无"
    pick_names = "、".join(f"{_fmt(p.get('name'))}({_fmt(p.get('code'))})" for p in picks[:3]) if picks else "暂无"

    lines = [
        f"📋 【A股复盘】{date}",
        LINE,
        f"大盘：{_fmt(market.get('regime'), '正常波动')}",
    ]
    _append_data_trust(lines, data.get("data_trust_status"))

    temp = market.get("temperature")
    if temp is not None:
        try:
            t = float(temp)
            if t > 60:
                lines.append("情绪：偏热 🌤️")
            elif t > 40:
                lines.append("情绪：正常 ✅")
            else:
                lines.append("情绪：偏冷 ❄️")
        except (ValueError, TypeError):
            pass

    lines.extend([
        "",
        f"🏆 热门板块：{sector_names}",
        "",
        f"📌 值得留意：{pick_names}",
        "",
        f"💡 量化信号：{signal}",
    ])

    return finalize_output("\n".join(lines))


def format_daily_push(data: dict[str, Any]) -> str:
    """Daily scheduled push template."""
    title = _fmt(data.get("title"), "A股研究观察")
    report_type = _fmt(data.get("report_type"), "daily")
    payload = dict(data)
    payload["signal_summary"] = _fmt(data.get("signal_summary") or data.get("risk_note"), "以本地数据为准")
    text = format_daily_review(payload)
    return text.replace("📋 【A股复盘】", f"📋 【{title}】", 1).replace("A股复盘", report_type, 1)


def format_premarket_review(data: dict[str, Any]) -> str:
    payload = dict(data)
    payload.setdefault("title", "早盘前瞻")
    payload.setdefault("report_type", "premarket")
    return format_daily_push(payload)


def format_midday_review(data: dict[str, Any]) -> str:
    payload = dict(data)
    payload.setdefault("title", "午间复盘")
    payload.setdefault("report_type", "midday")
    return format_daily_push(payload)


def format_close_review(data: dict[str, Any]) -> str:
    """Render the strict, concise after-close review."""
    review_date = _fmt(data.get("data_date") or data.get("latest_trade_date"))
    regime = str(data.get("market_regime") or "unknown").strip().lower()
    regime_text = {
        "risk_off": "防守为主，市场承接偏弱，控制节奏更重要。",
        "risk_on": "情绪偏强，机会有所增加，但仍需筛选持续性。",
        "neutral": "多空相对均衡，优先观察确定性更高的方向。",
    }.get(regime, "市场分化仍在，先看主线能否形成持续性。")
    sectors = "、".join(_fmt(item.get("name")) for item in (data.get("sectors") or [])[:3]) or "暂未形成清晰主线"
    picks = "、".join(
        f"{_fmt(item.get('name'))}({_fmt(item.get('code'))})" for item in (data.get("picks") or [])[:3]
    ) or "暂无通过当日量化筛选的标的"
    lines = [
        f"📋【收盘复盘｜{review_date}】",
        f"市场判断：{regime_text}",
        f"强势方向：{sectors}。",
        f"明日观察：{picks}。",
        f"数据确认：行情与量化信号均已更新至 {review_date}。",
    ]
    return finalize_output("\n".join(lines))


def format_report_missing(data_trust_status: dict[str, Any] | None = None) -> str:
    lines = ["📋 【完整日报】", "完整日报尚未生成，请先确认本地日报流水线是否完成。"]
    _append_data_trust(lines, data_trust_status)
    return finalize_output("\n".join(lines))


def format_help_reply() -> str:
    """帮助菜单 — 简单直白"""
    text = "\n".join([
        "🤖 【帮助】你好！我是你的A股观察助手",
        "",
        "你可以问我这些：",
        "• 查股票 — 直接发代码或名称，比如 300390 或 茅台",
        "• 看大盘 — 发 \"大盘\" 看今天市场怎么样",
        "• 看板块 — 发 \"板块\" 看今天哪些板块涨得好",
        "• 看方向 — 发 \"今天锂电怎么看\" 这类问题",
        "• 深度看 — 发 \"分析+股票\"，比如 分析300390",
        "• 看观察池 — 发 \"选股\"、\"观察池\" 或 \"信号\"",
        "• 查状态 — 发 \"今日预警摘要\"、\"最近一次推送状态\"、\"数据源健康状态\"",
        "• 看变化 — 发 \"观察池变化趋势\" 或 \"观察池解释\"",
        "",
        "💡 数据仅供研究参考，不构成投资建议",
    ])
    return finalize_output(text)
