# -*- coding: utf-8 -*-
"""
本策略仅用于本地历史回测。
不构成投资建议。
不做自动交易。
不做实盘下单。

策略说明：
- 股票池来自 outputs/professional_signals.csv 的专业量化观察信号。
- 每 5 个交易日做一次等权调仓。
- 不使用未来函数，只读取当前 bar_dict 中的日线 bar。
"""

from rqalpha.apis import *


STOCK_POOL = [
    "300390.XSHE",
    "300057.XSHE",
    "300657.XSHE",
    "600184.XSHG",
    "603527.XSHG",
    "688392.XSHG",
    "603269.XSHG",
    "001389.XSHE",
    "688629.XSHG",
    "688802.XSHG"
]


def init(context):
    # 固定股票池由适配器生成，RQAlpha 回测期间不动态读取外部文件。
    context.stock_pool = STOCK_POOL
    context.rebalance_days = 5
    context.day_count = 0
    update_universe(context.stock_pool)


def handle_bar(context, bar_dict):
    # 使用 bar 计数控制调仓频率，不读取未来价格或未来信号。
    context.day_count += 1
    if context.day_count == 1 or (context.day_count - 1) % context.rebalance_days == 0:
        rebalance(context, bar_dict)


def _is_tradable(order_book_id, bar_dict):
    # RQAlpha 日线 bar 的 is_trading 通常由 volume > 0 推导，停牌或无成交则跳过。
    try:
        bar = bar_dict[order_book_id]
    except Exception:
        return False
    if getattr(bar, "is_trading", True) is False:
        return False
    close_price = getattr(bar, "close", None)
    if close_price is None or close_price != close_price or close_price <= 0:
        return False
    volume = getattr(bar, "volume", None)
    if volume is not None and volume == volume and volume <= 0:
        return False

    # 涨跌停附近的股票可成交性较差，第一版回测样例中直接跳过本次调仓。
    limit_up = getattr(bar, "limit_up", None)
    limit_down = getattr(bar, "limit_down", None)
    if limit_up is not None and limit_up == limit_up and limit_up > 0 and close_price >= limit_up * 0.999:
        return False
    if limit_down is not None and limit_down == limit_down and limit_down > 0 and close_price <= limit_down * 1.001:
        return False
    return True


def rebalance(context, bar_dict):
    # 本策略仅做普通股票账户等权目标仓位，不做融资融券、不做 T+0。
    if not context.stock_pool:
        return

    tradable_pool = [order_book_id for order_book_id in context.stock_pool if _is_tradable(order_book_id, bar_dict)]
    if not tradable_pool:
        return

    target_weight = 1.0 / len(tradable_pool)

    # 清理不在当前股票池中的历史持仓，避免策略文件重生成后遗留仓位。
    current_positions = getattr(context.portfolio, "positions", {})
    for order_book_id in list(current_positions.keys()):
        if order_book_id not in context.stock_pool:
            order_target_percent(order_book_id, 0)

    # 对可交易股票做等权配置；不可交易股票保持原状，由下一次调仓再处理。
    for order_book_id in tradable_pool:
        order_target_percent(order_book_id, target_weight)
