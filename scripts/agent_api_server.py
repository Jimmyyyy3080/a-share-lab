#!/usr/bin/env python3
"""Read-only local API for the A-Share Lab agent.

This server exposes local dashboard JSON as tool-like endpoints for the
frontend AI agent. It never places orders and does not require model keys.
"""

from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
WEB_ASSETS = ROOT / "web" / "assets"


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def dashboard() -> dict:
    return read_json(OUTPUTS / "visual_dashboard_data.json")


def screener() -> dict:
    return read_json(OUTPUTS / "visual_screener_data.json")


def agent_stock_pool() -> dict:
    pool = read_json(OUTPUTS / "agent_stock_pool.json")
    items = pool.get("items") if isinstance(pool, dict) else []
    if isinstance(items, list) and items:
        return pool
    fallback = screener()
    return {
        "meta": {
            "source": "visual_screener_data_fallback",
            **(fallback.get("meta", {}) if isinstance(fallback.get("meta"), dict) else {}),
        },
        "items": fallback.get("items", []) if isinstance(fallback.get("items"), list) else [],
    }


def kline(code: str) -> dict:
    clean = "".join(ch for ch in code if ch.isdigit())[:6]
    return read_json(WEB_ASSETS / "kline" / f"{clean}.json")


def num(value, default=0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def clean_metric(row: dict, field: str, default=None):
    clean = row.get(f"{field}_clean")
    return clean if clean is not None else row.get(field, default)


def stock_by_code(code: str) -> dict:
    clean = "".join(ch for ch in code if ch.isdigit())[:6]
    for item in screener().get("items", []):
        if str(item.get("stock_code")) == clean:
            return item
    return {}


def first_agent_pool_code() -> str:
    for item in agent_stock_pool().get("items", []):
        if not isinstance(item, dict):
            continue
        action = str(item.get("allowed_action") or "")
        code = str(item.get("stock_code") or "")
        if code and not action.startswith("blocked"):
            return code
    return ""


def chanlun_by_code(code: str) -> dict:
    clean = "".join(ch for ch in code if ch.isdigit())[:6]
    for item in dashboard().get("chanlun", {}).get("items", []):
        if str(item.get("stock_code")) == clean:
            return item
    return {}


def search_screener(query: dict[str, list[str]]) -> list[dict]:
    rows = list(screener().get("items", []))
    text = (query.get("q", [""])[0] or "").strip()
    if text:
        rows = [
            row for row in rows
            if any(text in str(row.get(field, "")) for field in ("stock_code", "stock_name", "industry", "sector", "concept"))
        ]
    if query.get("hide_abnormal", ["1"])[0] != "0":
        rows = [row for row in rows if row.get("repair_status") != "unrepaired"]
    field = query.get("sort", ["visual_screener_score"])[0]
    rows.sort(key=lambda row: num(clean_metric(row, field)), reverse=True)
    limit = max(1, min(int(query.get("limit", ["30"])[0] or 30), 200))
    return rows[:limit]


def compact_market(market: dict) -> dict:
    return {
        "latest_trade_date": market.get("latest_trade_date"),
        "regime": market.get("regime"),
        "reason": market.get("reason"),
        "temperature": market.get("temperature"),
        "up_count": market.get("up_count"),
        "down_count": market.get("down_count"),
        "above_ma20_ratio": market.get("above_ma20_ratio"),
        "median_return_5d": market.get("median_return_5d"),
        "total_amount_yi": market.get("total_amount_yi"),
    }


def detect_focus_code(question: str, fallback: str = "") -> str:
    match = re.search(r"(?<!\d)(\d{6})(?!\d)", question or "")
    return match.group(1) if match else fallback


def classify_intent(question: str, focus_code: str = "") -> dict:
    q = question or ""
    intents: list[str] = []
    if focus_code or any(word in q for word in ["个股", "股票", "风险", "修复", "K线", "k线", "买点", "卖点"]):
        intents.append("stock_research")
    if any(word in q for word in ["市场", "大盘", "risk_off", "risk_on", "情绪", "温度"]):
        intents.append("market_review")
    if any(word in q for word in ["行业", "板块", "主题", "共振"]):
        intents.append("sector_scan")
    if any(word in q for word in ["新闻", "消息", "催化", "政策"]):
        intents.append("news_scan")
    if any(word in q for word in ["质量", "异常", "修复", "缺失", "ST"]):
        intents.append("data_quality")
    if any(word in q for word in ["缠论", "二买", "2买", "三买", "3买", "中枢", "分型", "背驰", "笔"]):
        intents.append("chanlun_scan")
    if any(word in q for word in ["报告", "导出", "研报", "复盘"]):
        intents.append("report")
    if not intents:
        intents = ["market_review", "stock_research"]
    return {
        "primary": intents[0],
        "intents": intents,
        "focus_code": focus_code,
        "needs_report": "report" in intents or any(word in q for word in ["报告", "导出", "研报"]),
    }


def select_tools(intent: dict) -> list[str]:
    tools = ["market.snapshot"]
    intents = set(intent.get("intents", []))
    if "stock_research" in intents or intent.get("focus_code"):
        tools += ["screener.lookup", "stock.profile", "evidence.stock"]
    if "sector_scan" in intents:
        tools.append("sector.rank")
    if "news_scan" in intents or "stock_research" in intents:
        tools.append("news.latest")
    if "data_quality" in intents or "stock_research" in intents:
        tools.append("quality.summary")
    if "chanlun_scan" in intents:
        tools.append("chanlun.scan")
    if "report" in intents:
        tools.append("report.compose")
    return list(dict.fromkeys(tools))


def top_sector_items(limit: int = 8) -> list[dict]:
    items = dashboard().get("sector", {}).get("items", [])
    return sorted(items, key=lambda item: num(item.get("sector_strength_score")), reverse=True)[:limit]


def chanlun_items(limit: int = 20) -> list[dict]:
    items = dashboard().get("chanlun", {}).get("items", [])
    return sorted(items, key=lambda item: num(item.get("total_score_100")), reverse=True)[:limit]


def execute_tool(tool: str, focus_code: str) -> dict:
    data = dashboard()
    market = data.get("market", {})
    if tool == "market.snapshot":
        return {"tool": tool, "params": {}, "result": compact_market(market)}
    if tool == "screener.lookup":
        stock = stock_by_code(focus_code)
        return {"tool": tool, "params": {"stock_code": focus_code}, "result": {"found": bool(stock), "stock_name": stock.get("stock_name"), "repair_status": stock.get("repair_status", "clean")}}
    if tool == "stock.profile":
        profile = stock_profile(focus_code)
        stock = profile.get("stock", {})
        return {"tool": tool, "params": {"stock_code": focus_code}, "result": {"risk_plan": profile.get("risk_plan", {}), "rps60": stock.get("rps60"), "distance_ma20_pct": clean_metric(stock, "distance_ma20_pct")}}
    if tool == "evidence.stock":
        evidence = evidence_for_stock(focus_code)
        return {"tool": tool, "params": {"stock_code": focus_code}, "result": {"nodes": len(evidence.get("evidence_chain", [])), "posture": evidence.get("decision", {}).get("posture")}}
    if tool == "sector.rank":
        sectors = top_sector_items(8)
        return {"tool": tool, "params": {"limit": 8}, "result": [{"industry": item.get("industry"), "score": item.get("sector_strength_score"), "pct20": item.get("avg_pct_20d")} for item in sectors]}
    if tool == "news.latest":
        news = data.get("news", {}).get("items", [])[:5]
        return {"tool": tool, "params": {"limit": 5}, "result": [{"title": item.get("title"), "theme": item.get("theme"), "impact": item.get("impact")} for item in news]}
    if tool == "quality.summary":
        quality = data.get("data_quality", {})
        return {"tool": tool, "params": {}, "result": {"score": quality.get("score"), **quality.get("summary", {})}}
    if tool == "chanlun.scan":
        items = chanlun_items(20)
        return {
            "tool": tool,
            "params": {"limit": 20},
            "result": [
                {
                    "stock_code": item.get("stock_code"),
                    "stock_name": item.get("stock_name"),
                    "second_buy": item.get("approx_second_buy"),
                    "third_buy": item.get("approx_third_buy"),
                    "breakout": item.get("breakout_center_upper"),
                    "divergence": item.get("divergence_risk"),
                    "standard_level": item.get("chan_standard_level"),
                    "stroke_count": item.get("stroke_count"),
                    "center_count": item.get("center_count"),
                    "multi_period": item.get("multi_period_alignment"),
                    "why_second_buy": item.get("why_second_buy"),
                    "why_not_third_buy": item.get("why_not_third_buy"),
                    "divergence_explanation": item.get("chan_divergence_explanation"),
                    "score": item.get("total_score_100"),
                }
                for item in items
            ],
        }
    if tool == "report.compose":
        return {"tool": tool, "params": {"format": "markdown"}, "result": {"status": "ready"}}
    return {"tool": tool, "params": {}, "result": {}}


def stock_profile(code: str) -> dict:
    stock = stock_by_code(code)
    kl = kline(code)
    rows = kl.get("items", [])
    recent = rows[-20:]
    lows = [num(row.get("low")) for row in recent if row.get("low") is not None]
    highs = [num(row.get("high")) for row in recent if row.get("high") is not None]
    close = num((rows[-1] if rows else stock).get("close"))
    support = min(lows) if lows else close * 0.94
    resistance = max(highs) if highs else close * 1.08
    stop_loss_pct = min(max(abs(num(stock.get("volatility_20d"))) * 0.9 or 8, 5), 15)
    return {
        "stock": stock,
        "kline": rows[-120:],
        "latest_kline": rows[-1] if rows else {},
        "risk_plan": {
            "support": round(support, 4),
            "resistance": round(resistance, 4),
            "stop_loss": round(close * (1 - stop_loss_pct / 100), 4),
            "stop_loss_pct": round(stop_loss_pct, 2),
        },
    }


def evidence_for_stock(code: str) -> dict:
    data = dashboard()
    market = data.get("market", {})
    news = data.get("news", {}).get("items", [])[:4]
    quality = data.get("data_quality", {})
    profile = stock_profile(code) if code else {"stock": {}, "risk_plan": {}, "latest_kline": {}}
    stock = profile.get("stock", {})
    chan = chanlun_by_code(code) if code else {}
    risk = profile.get("risk_plan", {})
    latest = profile.get("latest_kline", {})
    sector = next((item for item in data.get("sector", {}).get("items", []) if item.get("industry") == stock.get("industry")), {})
    close = num(latest.get("close") or stock.get("close"))
    reward = num(risk.get("resistance")) - close
    risk_span = close - num(risk.get("stop_loss"))
    reward_risk = round(reward / max(risk_span, 0.01), 2) if close else 0
    repair_status = stock.get("repair_status", "clean")
    risk_flags = str(stock.get("risk_flags") or "无")

    buy_point = stock.get("buy_point_status") or "--"
    evidence = [
        {
            "type": "market",
            "level": "warn" if market.get("regime") == "risk_off" else "pass",
            "title": "市场闸门",
            "verdict": market.get("regime", "--"),
            "facts": [
                f"情绪温度 {market.get('temperature', '--')}%",
                f"MA20上方 {market.get('above_ma20_ratio', '--')}%",
                f"上涨/下跌 {market.get('up_count', 0)}/{market.get('down_count', 0)}",
                market.get("reason", ""),
            ],
            "citations": ["outputs/visual_dashboard_data.json#market"],
        },
        {
            "type": "stock_price",
            "level": "pass" if num(clean_metric(stock, "distance_ma20_pct")) >= 0 else "warn",
            "title": "价格结构",
            "verdict": f"距MA20 {clean_metric(stock, 'distance_ma20_pct', '--')}%",
            "facts": [
                f"收盘 {close or stock.get('close', '--')}",
                f"20日涨跌 {clean_metric(stock, 'pct_20d', '--')}%",
                f"20日动量clean {clean_metric(stock, 'momentum_20d', '--')}%",
                f"RPS60 {stock.get('rps60', '--')}",
            ],
            "citations": [f"web/assets/kline/{code}.json", "outputs/visual_screener_data.json"],
        },
        {
            "type": "factor",
            "level": "pass" if (str(stock.get("professional_level", "")).find("A") >= 0 or stock.get("akquant_factor_level") == "AKQ-A") else "warn",
            "title": "因子与信号",
            "verdict": f"{stock.get('professional_level', '--')} / {stock.get('akquant_factor_level', '--')}",
            "facts": [
                f"Professional {stock.get('professional_score', '--')}",
                f"AKQ {stock.get('akquant_factor_score', '--')}",
                f"共振 {stock.get('professional_cross_signal', '--')}",
                f"买点 {buy_point}",
            ],
            "citations": ["outputs/professional_signals.csv", "outputs/akquant_factor_scores.csv"],
        },
        {
            "type": "sector",
            "level": "pass" if num(sector.get("sector_strength_score")) >= 60 else "warn",
            "title": "行业环境",
            "verdict": stock.get("industry", "--"),
            "facts": [
                f"行业强度 {sector.get('sector_strength_score', '--')}",
                f"行业20日均涨 {sector.get('avg_pct_20d', '--')}%",
                f"观察池命中 {sector.get('watchlist_count', 0)}",
            ],
            "citations": ["outputs/visual_dashboard_data.json#sector"],
        },
        {
            "type": "risk",
            "level": "fail" if repair_status == "unrepaired" or ("ST" in risk_flags.upper()) else ("warn" if risk_flags != "无" else "pass"),
            "title": "风险控制",
            "verdict": risk_flags,
            "facts": [
                f"20日支撑 {risk.get('support', '--')}",
                f"压力 {risk.get('resistance', '--')}",
                f"风控线 {risk.get('stop_loss', '--')}",
                f"收益风险比 {reward_risk}",
            ],
            "citations": [f"web/assets/kline/{code}.json", "outputs/visual_screener_data.json"],
        },
        {
            "type": "data_quality",
            "level": "pass" if repair_status == "clean" else ("warn" if repair_status == "repaired" else "fail"),
            "title": "数据质量",
            "verdict": repair_status,
            "facts": [
                f"全局质量分 {quality.get('score', '--')}",
                f"原始20日动量 {stock.get('momentum_20d_raw', stock.get('momentum_20d', '--'))}",
                f"修复后20日动量 {clean_metric(stock, 'momentum_20d', '--')}",
                f"修复动作 {stock.get('repair_actions') or '无'}",
            ],
            "citations": ["outputs/visual_dashboard_data.json#data_quality", "outputs/visual_screener_data.json"],
        },
    ]
    if chan:
        chan_warn = chan.get("divergence_risk") == "是" or chan.get("multi_period_ready") != "是"
        evidence.append(
            {
                "type": "chanlun",
                "level": "warn" if chan_warn else "pass",
                "title": "缠论结构",
                "verdict": f"{chan.get('chan_standard_level', '--')} · 二买{chan.get('standard_second_buy', chan.get('approx_second_buy', '--'))} · 三买{chan.get('standard_third_buy', chan.get('approx_third_buy', '--'))}",
                "facts": [
                    f"包含处理K线 {chan.get('inclusion_bar_count', '--')}，分型 {chan.get('fractal_count', '--')}，笔 {chan.get('stroke_count', '--')}，中枢 {chan.get('center_count', '--')}",
                    chan.get("why_second_buy", ""),
                    chan.get("why_not_third_buy", ""),
                    chan.get("chan_divergence_explanation", ""),
                    chan.get("multi_period_summary", ""),
                ],
                "citations": ["outputs/chan_structure_scores.csv", "outputs/chan_signal_backtest.csv"],
            }
        )
    if news:
        evidence.append(
            {
                "type": "news",
                "level": "warn",
                "title": "新闻证据",
                "verdict": f"{len(news)} 条摘要",
                "facts": [item.get("title", "") for item in news[:3]],
                "citations": [data.get("news", {}).get("file", "outputs/news")],
            }
        )

    fail_count = sum(1 for item in evidence if item.get("level") == "fail")
    warn_count = sum(1 for item in evidence if item.get("level") == "warn")
    if fail_count:
        posture = "blocked_review"
        summary = "存在阻断级风险或未修复数据，智能体只允许复核，不进入观察池优先级。"
    elif market.get("regime") == "risk_off":
        posture = "observe_only"
        summary = "市场闸门为 risk_off，即使个股有亮点也只做观察和复盘。"
    elif warn_count >= 3:
        posture = "watch_with_limits"
        summary = "证据存在多项黄色风险，只能低权重观察并等待确认。"
    else:
        posture = "research_watch"
        summary = "证据链未出现阻断项，可进入研究观察清单。"

    return {
        "stock": stock,
        "risk_plan": risk,
        "evidence_chain": evidence,
        "decision": {
            "posture": posture,
            "summary": summary,
            "fail_count": fail_count,
            "warn_count": warn_count,
            "allowed_actions": ["解释", "复盘", "导出证据", "加入人工观察"],
            "blocked_actions": ["自动交易", "实盘下单", "无风控买卖指令"],
        },
    }


def general_evidence(intent: dict) -> dict:
    data = dashboard()
    market = data.get("market", {})
    quality = data.get("data_quality", {})
    sectors = top_sector_items(6)
    news = data.get("news", {}).get("items", [])[:4]
    evidence = [
        {
            "type": "market",
            "level": "warn" if market.get("regime") == "risk_off" else "pass",
            "title": "市场闸门",
            "verdict": market.get("regime", "--"),
            "facts": [
                f"情绪温度 {market.get('temperature', '--')}%",
                f"MA20上方 {market.get('above_ma20_ratio', '--')}%",
                f"上涨/下跌 {market.get('up_count', 0)}/{market.get('down_count', 0)}",
                market.get("reason", ""),
            ],
            "citations": ["outputs/visual_dashboard_data.json#market"],
        },
        {
            "type": "sector",
            "level": "pass" if sectors and num(sectors[0].get("sector_strength_score")) >= 60 else "warn",
            "title": "行业强度",
            "verdict": sectors[0].get("industry", "--") if sectors else "--",
            "facts": [f"{item.get('industry')}：强度 {item.get('sector_strength_score')}，20日 {item.get('avg_pct_20d')}%" for item in sectors[:4]],
            "citations": ["outputs/visual_dashboard_data.json#sector"],
        },
        {
            "type": "data_quality",
            "level": "warn" if quality.get("summary", {}).get("abnormal_rows", 0) else "pass",
            "title": "数据质量",
            "verdict": f"score {quality.get('score', '--')}",
            "facts": [
                f"异常 {quality.get('summary', {}).get('abnormal_rows', 0)}",
                f"修复 {quality.get('summary', {}).get('repaired_rows', 0)}",
                f"未修复阻断 {quality.get('summary', {}).get('unrepaired_rows', 0)}",
            ],
            "citations": ["outputs/visual_dashboard_data.json#data_quality"],
        },
    ]
    if "news_scan" in intent.get("intents", []) or news:
        evidence.append(
            {
                "type": "news",
                "level": "warn",
                "title": "新闻证据",
                "verdict": f"{len(news)} 条摘要",
                "facts": [item.get("title", "") for item in news[:3]],
                "citations": [data.get("news", {}).get("file", "outputs/news")],
            }
        )
    if "chanlun_scan" in intent.get("intents", []):
        chan_items = chanlun_items(6)
        evidence.append(
            {
                "type": "chanlun",
                "level": "warn",
                "title": "缠论结构",
                "verdict": f"{len(chan_items)} 个候选",
                "facts": [
                    f"{item.get('stock_name')}({item.get('stock_code')})：{item.get('chan_standard_level')}，笔 {item.get('stroke_count')}，中枢 {item.get('center_count')}，二买 {item.get('standard_second_buy', item.get('approx_second_buy'))}，三买 {item.get('standard_third_buy', item.get('approx_third_buy'))}，背驰 {item.get('divergence_risk')}，{item.get('multi_period_alignment')}"
                    for item in chan_items[:4]
                ],
                "citations": ["outputs/chan_structure_scores.csv", "outputs/chan_structure_scores.md"],
            }
        )
    fail_count = sum(1 for item in evidence if item.get("level") == "fail")
    warn_count = sum(1 for item in evidence if item.get("level") == "warn")
    posture = "observe_only" if market.get("regime") == "risk_off" else ("watch_with_limits" if warn_count >= 2 else "research_watch")
    summary = "市场闸门为 risk_off，当前以行业观察、证据复盘和报告整理为主。" if posture == "observe_only" else "市场闸门未阻断，可继续做主题筛选和个股下钻。"
    return {
        "stock": {},
        "risk_plan": {},
        "evidence_chain": evidence,
        "decision": {
            "posture": posture,
            "summary": summary,
            "fail_count": fail_count,
            "warn_count": warn_count,
            "allowed_actions": ["解释", "复盘", "导出证据", "行业下钻"],
            "blocked_actions": ["自动交易", "实盘下单", "无风控买卖指令"],
        },
    }


def agent_answer(question: str) -> dict:
    data = dashboard()
    market = data.get("market", {})
    q = question or "今天市场状态如何？"
    explicit_focus = detect_focus_code(q)
    intent = classify_intent(q, explicit_focus)
    focus = explicit_focus
    if not focus and "stock_research" in intent.get("intents", []):
        focus = first_agent_pool_code()
    selected_tools = select_tools(intent)
    evidence_payload = evidence_for_stock(focus) if focus else general_evidence(intent)
    stock = evidence_payload.get("stock", {})
    risk = evidence_payload.get("risk_plan", {})
    decision = evidence_payload.get("decision", {})
    tool_calls = [execute_tool(tool, focus) for tool in selected_tools]
    citations = [
        "outputs/visual_dashboard_data.json",
        "outputs/visual_screener_data.json",
        f"web/assets/kline/{focus}.json" if focus else "",
    ]
    if stock:
        chan = chanlun_by_code(focus)
        answer = [
            f"当前市场闸门为 {market.get('regime', '--')}。{market.get('reason', '')}",
            f"重点标的是 {stock.get('stock_name', '--')}({stock.get('stock_code', focus or '--')})，Professional 为 {stock.get('professional_level', '--')} / {stock.get('professional_score', '--')}，AKQ 为 {stock.get('akquant_factor_level', '--')} / {stock.get('akquant_factor_score', '--')}。",
            f"价格结构：距 MA20 {clean_metric(stock, 'distance_ma20_pct', '--')}%，RPS60 {stock.get('rps60', '--')}，20日动量 {clean_metric(stock, 'momentum_20d', stock.get('pct_20d', '--'))}%。",
            (
                f"缠论结构：{chan.get('chan_standard_level', '--')}，笔 {chan.get('stroke_count', '--')}，中枢 {chan.get('center_count', '--')}；"
                f"二买 {chan.get('standard_second_buy', chan.get('approx_second_buy', '--'))}，三买 {chan.get('standard_third_buy', chan.get('approx_third_buy', '--'))}，背驰 {chan.get('divergence_risk', '--')}；"
                f"{chan.get('why_second_buy', '')} {chan.get('why_not_third_buy', '')} {chan.get('chan_divergence_explanation', '')}"
                if chan
                else "缠论结构：该标的当前未进入缠论候选输出。"
            ),
            f"数据质量：{stock.get('repair_status', 'clean')}。{stock.get('repair_actions') or '无修复动作'}",
            f"风险计划：20日支撑 {risk.get('support', '--')}，压力 {risk.get('resistance', '--')}，风控线 {risk.get('stop_loss', '--')}。",
            f"智能体结论：{decision.get('posture', '--')}。{decision.get('summary', '')}",
            "结论只用于研究解释和模拟复盘，不构成投资建议，也不会触发自动交易。",
        ]
    else:
        top_sectors = top_sector_items(4)
        chan_items = chanlun_items(4)
        quality = data.get("data_quality", {})
        answer = [
            f"已识别为 {intent.get('primary')}，本次没有绑定单一个股，优先调用匹配的问题工具。",
            f"市场闸门为 {market.get('regime', '--')}。{market.get('reason', '')}",
            "当前强势行业：" + "；".join(f"{item.get('industry')}({item.get('sector_strength_score')})" for item in top_sectors),
            "缠论候选：" + ("；".join(f"{item.get('stock_name')}({item.get('stock_code')}) {item.get('chan_standard_level')} 笔{item.get('stroke_count')} 中枢{item.get('center_count')} 二买{item.get('standard_second_buy', item.get('approx_second_buy'))} 三买{item.get('standard_third_buy', item.get('approx_third_buy'))} 背驰{item.get('divergence_risk')} 多周期:{item.get('multi_period_alignment')}" for item in chan_items) if "chanlun_scan" in intent.get("intents", []) else "本问题未触发缠论扫描。"),
            f"数据质量：总分 {quality.get('score', '--')}，异常 {quality.get('summary', {}).get('abnormal_rows', 0)}，已修复 {quality.get('summary', {}).get('repaired_rows', 0)}，未修复阻断 {quality.get('summary', {}).get('unrepaired_rows', 0)}。",
            f"智能体结论：{decision.get('posture', '--')}。{decision.get('summary', '')}",
            "结论只用于研究解释和模拟复盘，不构成投资建议，也不会触发自动交易。",
        ]
    report_lines = [
        f"# A-Share Lab 智能体证据报告",
        "",
        f"- 问题：{q}",
        f"- 意图：{intent.get('primary')} / {', '.join(intent.get('intents', []))}",
        f"- 标的：{stock.get('stock_name', '--')}({stock.get('stock_code', focus or '--')})",
        f"- 市场：{market.get('regime', '--')}，情绪温度 {market.get('temperature', '--')}%",
        f"- 结论姿态：{decision.get('posture', '--')}，{decision.get('summary', '')}",
        "",
        "## 证据链",
    ]
    for item in evidence_payload.get("evidence_chain", []):
        report_lines.append(f"- [{item.get('level')}] {item.get('title')}：{item.get('verdict')}；{'；'.join(str(fact) for fact in item.get('facts', []) if fact)}")
    report_lines += [
        "",
        "## 工具调用",
        *[f"- {item.get('tool')}：{json.dumps(item.get('params', {}), ensure_ascii=False)}" for item in tool_calls],
        "",
        "边界：仅用于研究解释和模拟复盘，不构成投资建议，不触发自动交易。",
    ]
    return {
        "question": q,
        "intent": intent,
        "answer": answer,
        "market": compact_market(market),
        "stock": stock,
        "risk_plan": risk,
        "decision": decision,
        "tool_calls": tool_calls,
        "evidence_chain": evidence_payload.get("evidence_chain", []),
        "research_report": {
            "title": f"{stock.get('stock_name', '市场')} 证据报告",
            "format": "markdown",
            "content": "\n".join(report_lines),
        },
        "citations": [item for item in citations if item],
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        path = parsed.path.rstrip("/") or "/"
        if path == "/api/health":
            self.send_json({"ok": True, "service": "a-share-agent-api"})
        elif path == "/api/market":
            self.send_json(dashboard().get("market", {}))
        elif path == "/api/screener":
            self.send_json({"items": search_screener(query)})
        elif path == "/api/agent/stock-pool":
            self.send_json(agent_stock_pool())
        elif path.startswith("/api/stock/"):
            self.send_json(stock_profile(unquote(path.split("/")[-1])))
        elif path.startswith("/api/evidence/stock/"):
            self.send_json(evidence_for_stock(unquote(path.split("/")[-1])))
        elif path == "/api/news":
            self.send_json(dashboard().get("news", {}))
        elif path == "/api/agent":
            self.send_json(agent_answer(query.get("q", [""])[0]))
        else:
            self.send_json({"error": "not found"}, status=404)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_cors()
        self.end_headers()

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, fmt: str, *args) -> None:
        print(f"[agent-api] {self.address_string()} {fmt % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local read-only A-Share agent API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"A-Share agent API listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
