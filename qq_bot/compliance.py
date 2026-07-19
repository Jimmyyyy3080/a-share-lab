"""Compliance filters for all QQ bot messages."""

from __future__ import annotations

from qq_bot.config import DISCLAIMER


PAID_SERVICE_DISCLAIMER = (
    "订阅服务仅提供研究内容与数据整理，不提供个性化投资顾问服务，"
    "不承诺任何收益，所有结论需自行判断并人工复核。"
)


BANNED_WORDS = {
    "推荐",
    "买入",
    "卖出",
    "建仓",
    "清仓",
    "上车",
    "抄底",
    "追高",
    "出货",
    "加仓",
    "减仓",
    "重仓",
    "满仓",
    "全仓",
    "梭哈",
    "割肉",
    "带单",
    "指导操作",
    "买点",
    "卖点",
    "包赚",
    "稳赚",
    "保证收益",
    "内幕",
    "内部消息",
}

REPLACEMENTS = {
    "推荐股票": "观察到的品种",
    "荐股": "观察品种",
    "推荐": "观察到",
    "买入": "关注",
    "卖出": "观察",
    "建仓": "关注",
    "清仓": "退出观察",
    "上车": "关注",
    "抄底": "观察到低位",
    "追高": "观察到高位",
    "出货": "观察到抛压",
    "加仓": "追加关注",
    "减仓": "减少关注",
    "重仓": "集中关注",
    "满仓": "全部关注",
    "全仓": "全部配置",
    "梭哈": "全部配置",
    "割肉": "止损信号",
    "带单": "观察带动",
    "指导操作": "研究观察",
    "买点": "观察点",
    "卖点": "风险观察点",
    "包赚": "收益不确定",
    "稳赚": "收益不确定",
    "保证收益": "收益不确定",
    "内幕": "公开信息",
    "内部消息": "公开信息",
}


def contains_banned_words(text: str) -> list[str]:
    """Return banned words found in text, preserving a stable order."""
    return [word for word in BANNED_WORDS if word in text]


def sanitize_output(text: str) -> str:
    """Replace banned trading-language terms with neutral wording."""
    sanitized = text
    for banned, replacement in REPLACEMENTS.items():
        sanitized = sanitized.replace(banned, replacement)
    return sanitized


def append_disclaimer(text: str) -> str:
    """Append the compliance disclaimer once."""
    if DISCLAIMER in text:
        return text
    return f"{text}\n{DISCLAIMER}"


def append_paid_service_disclaimer(text: str) -> str:
    """Append commercial packaging disclaimer once."""
    if PAID_SERVICE_DISCLAIMER in text:
        return text
    return f"{text}\n{PAID_SERVICE_DISCLAIMER}"


def finalize_output(text: str) -> str:
    """Sanitize a message and append the mandatory disclaimer."""
    return append_disclaimer(sanitize_output(text))


def finalize_paid_output(text: str) -> str:
    """Sanitize paid-tier output and append both commercial and risk disclaimers."""
    return append_disclaimer(append_paid_service_disclaimer(sanitize_output(text)))
