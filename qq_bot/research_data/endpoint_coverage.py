"""Declarative coverage map for the local a-stock-data integration."""

from __future__ import annotations

from typing import Any


ASTOCK_ENDPOINTS: list[dict[str, str]] = [
    {
        "id": "quote.tencent",
        "name": "腾讯实时行情",
        "status": "implemented",
        "domain": "realtime_quote",
        "improves": "盘中价格、涨跌幅、火箭发射预警",
    },
    {
        "id": "quote.mootdx",
        "name": "mootdx 行情兜底",
        "status": "implemented",
        "domain": "realtime_quote",
        "improves": "腾讯行情不可用时的实时行情兜底",
    },
    {
        "id": "stock.fund_flow",
        "name": "个股资金流向",
        "status": "implemented",
        "domain": "capital_flow",
        "improves": "近 1/3/5/10 日资金时间线和主题资金判断",
    },
    {
        "id": "stock.margin",
        "name": "融资融券明细",
        "status": "implemented",
        "domain": "capital_flow",
        "improves": "杠杆资金、情绪过热或降温判断",
    },
    {
        "id": "stock.announcements",
        "name": "公司公告元数据",
        "status": "implemented",
        "domain": "announcements",
        "improves": "公告催化、风险事件、财报披露提示",
    },
    {
        "id": "stock.financials",
        "name": "财报摘要",
        "status": "implemented",
        "domain": "financials",
        "improves": "基本面评分、业绩预期证据",
    },
    {
        "id": "stock.reports.metadata",
        "name": "研报列表元数据",
        "status": "implemented",
        "domain": "reports",
        "improves": "机构关注、评级变化、EPS 预测摘要",
    },
    {
        "id": "sector.flow",
        "name": "行业/概念板块资金与扩散度",
        "status": "implemented",
        "domain": "sector_flow",
        "improves": "多资金线扫描、横向板块对比",
    },
    {
        "id": "stock.news",
        "name": "个股新闻",
        "status": "implemented",
        "domain": "stock_news",
        "improves": "事件催化、行业消息、公司近期变化",
    },
    {
        "id": "global.fast_news",
        "name": "全球快讯",
        "status": "implemented",
        "domain": "global_news",
        "improves": "海外映射、宏观事件、风险偏好解释",
    },
    {
        "id": "stock.block_trade",
        "name": "大宗交易",
        "status": "implemented",
        "domain": "stock_events",
        "improves": "机构交易线索、折溢价、筹码变化",
    },
    {
        "id": "stock.shareholders",
        "name": "股东户数",
        "status": "implemented",
        "domain": "stock_events",
        "improves": "筹码集中度和散户化风险判断",
    },
    {
        "id": "stock.dividend",
        "name": "分红送转",
        "status": "implemented",
        "domain": "stock_events",
        "improves": "权益分派、股东回报事件",
    },
    {
        "id": "stock.unlock",
        "name": "限售解禁",
        "status": "implemented",
        "domain": "stock_events",
        "improves": "未来供给压力、事件风险日历",
    },
    {
        "id": "dragon_tiger.daily",
        "name": "全市场龙虎榜",
        "status": "implemented",
        "domain": "dragon_tiger",
        "improves": "强势股复盘、市场情绪和游资活跃度",
    },
    {
        "id": "dragon_tiger.seats",
        "name": "龙虎榜席位明细",
        "status": "implemented",
        "domain": "dragon_tiger_detail",
        "improves": "机构/席位行为、强势股资金结构",
    },
    {
        "id": "strong_stocks.reason",
        "name": "涨停池与涨停原因",
        "status": "implemented",
        "domain": "strong_stocks",
        "improves": "题材归因、连板梯队、收盘复盘",
    },
    {
        "id": "strong_stocks.open_board",
        "name": "东财炸板池",
        "status": "deferred",
        "domain": "strong_stocks",
        "improves": "炸板率、封板失败、短线情绪退潮判断",
    },
    {
        "id": "strong_stocks.limit_down",
        "name": "东财跌停池",
        "status": "deferred",
        "domain": "strong_stocks",
        "improves": "亏钱效应、风险扩散、退潮期识别",
    },
    {
        "id": "strong_stocks.yesterday_limit_up",
        "name": "东财昨涨停池",
        "status": "deferred",
        "domain": "strong_stocks",
        "improves": "晋级率、接力赚钱效应、隔日反馈",
    },
    {
        "id": "strong_stocks.ths_limit_reason",
        "name": "同花顺涨停揭秘",
        "status": "deferred",
        "domain": "strong_stocks",
        "improves": "涨停原因题材、板型、封板质量交叉验证",
    },
    {
        "id": "interaction.cninfo",
        "name": "互动易问答",
        "status": "deferred",
        "domain": "interaction",
        "improves": "公司回复、订单/产能/客户等问答线索",
    },
    {
        "id": "hot_rank.ths",
        "name": "同花顺热榜",
        "status": "deferred",
        "domain": "market_heat",
        "improves": "人气排名、概念标签、排名变化",
    },
    {
        "id": "hot_rank.eastmoney",
        "name": "东财人气榜",
        "status": "deferred",
        "domain": "market_heat",
        "improves": "人气排名、排名变化、短线关注度",
    },
    {
        "id": "concept_hit.eastmoney",
        "name": "东财个股概念命中",
        "status": "deferred",
        "domain": "concept_hit",
        "improves": "个股所属热点概念、题材映射、横向对比",
    },
    {
        "id": "reports.pdf",
        "name": "研报 PDF 下载",
        "status": "deferred",
        "domain": "reports",
        "improves": "深度研报原文证据",
    },
    {
        "id": "iwencai.search",
        "name": "同花顺 iWenCai 检索",
        "status": "blocked",
        "domain": "iwencai",
        "improves": "更宽的题材、事件和问句召回",
    },
    {
        "id": "options.contracts",
        "name": "ETF 期权合约清单",
        "status": "deferred",
        "domain": "derivatives",
        "improves": "50ETF/300ETF/科创50ETF/500ETF 期权覆盖",
    },
    {
        "id": "options.t_quote",
        "name": "ETF 期权 T 型报价",
        "status": "deferred",
        "domain": "derivatives",
        "improves": "期权盘面、买卖五档、持仓量和行权价观察",
    },
    {
        "id": "options.greeks_iv",
        "name": "ETF 期权希腊字母与 IV",
        "status": "deferred",
        "domain": "derivatives",
        "improves": "波动率、Delta/Gamma/Theta/Vega 观察",
    },
]


def build_endpoint_coverage(enabled_domains: set[str] | list[str] | tuple[str, ...]) -> dict[str, Any]:
    enabled = {str(item) for item in enabled_domains}
    items: list[dict[str, Any]] = []
    for endpoint in ASTOCK_ENDPOINTS:
        domain = endpoint.get("domain", "")
        item = dict(endpoint)
        item["enabled"] = domain in enabled or domain in {"realtime_quote", "derivatives", "iwencai"}
        if endpoint["status"] == "implemented" and not item["enabled"]:
            item["runtime_status"] = "registered_elsewhere" if domain == "realtime_quote" else "not_registered"
        else:
            item["runtime_status"] = endpoint["status"]
        items.append(item)
    summary: dict[str, Any] = {
        "implemented_count": sum(1 for item in items if item["status"] == "implemented"),
        "enabled_implemented_count": sum(
            1 for item in items if item["status"] == "implemented" and item["enabled"]
        ),
        "deferred_count": sum(1 for item in items if item["status"] == "deferred"),
        "blocked_count": sum(1 for item in items if item["status"] == "blocked"),
    }
    return {"summary": summary, "items": items}
