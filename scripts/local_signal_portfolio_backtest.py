#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地信号组合简化回测。

重要声明：
- 本脚本使用 outputs/full_market_recent_price_cache.csv 做 CSV 简化组合验证；
- 这不是 RQAlpha 回测，不伪装成 RQAlpha bundle；
- 不构成投资建议；
- 不做自动交易，不做实盘下单，不调用真实账户；
- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
SIGNALS_CSV = OUTPUT_DIR / "professional_signals.csv"
PRICE_CACHE_CSV = OUTPUT_DIR / "full_market_recent_price_cache.csv"
OUT_CSV = OUTPUT_DIR / "local_signal_portfolio_backtest.csv"
OUT_MD = OUTPUT_DIR / "local_signal_portfolio_backtest.md"
OUT_STATUS = OUTPUT_DIR / "local_signal_portfolio_backtest_status.json"

MAX_HOLDINGS = 10
MIN_A_COUNT = 5
REBALANCE_DAYS = 5


@dataclass
class PortfolioStock:
    """记录本地简化回测使用的股票池。"""

    stock_code: str
    stock_name: str
    professional_score: float
    professional_level: str
    signal_types: str


def normalize_code(value: Any) -> str:
    """归一化股票代码为 6 位数字。"""

    match = re.search(r"\d{6}", str(value))
    return match.group(0) if match else ""


def is_supported_a_share(code: str) -> bool:
    """第一版只纳入沪深 A 股，跳过北交所或暂不支持市场。"""

    return code.startswith(("000", "001", "002", "003", "300", "301", "600", "601", "603", "605", "688"))


def select_stock_pool() -> tuple[list[PortfolioStock], list[dict[str, Any]], str]:
    """选择 A 级股票；A 级不足时用 B 级补足。"""

    if not SIGNALS_CSV.exists():
        raise FileNotFoundError(f"未找到专业信号文件：{SIGNALS_CSV}")

    df = pd.read_csv(SIGNALS_CSV, dtype={"stock_code": str}).fillna("")
    required = {"stock_code", "stock_name", "professional_score", "professional_level", "signal_types", "risk_flags"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"professional_signals.csv 缺少字段：{missing}")

    df["stock_code"] = df["stock_code"].apply(normalize_code)
    df["professional_score"] = pd.to_numeric(df["professional_score"], errors="coerce").fillna(0)
    a_df = df[df["professional_level"] == "A 级重点观察"].sort_values("professional_score", ascending=False)
    b_df = df[df["professional_level"] == "B 级普通观察"].sort_values("professional_score", ascending=False)

    selected: list[PortfolioStock] = []
    skipped: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add_from(frame: pd.DataFrame, source: str, target_count: int) -> None:
        """从指定等级里补充股票，过滤 ST 与不支持市场。"""

        for _, row in frame.iterrows():
            if len(selected) >= target_count:
                break
            code = normalize_code(row.get("stock_code", ""))
            name = str(row.get("stock_name", ""))
            risk_flags = str(row.get("risk_flags", ""))
            if not code or code in seen:
                continue
            if not is_supported_a_share(code):
                skipped.append({"stock_code": code, "stock_name": name, "source": source, "reason": "北交所或暂不支持市场"})
                continue
            if "ST" in name.upper() or "ST" in risk_flags.upper():
                skipped.append({"stock_code": code, "stock_name": name, "source": source, "reason": "ST/*ST 或风险标记包含 ST"})
                continue
            selected.append(
                PortfolioStock(
                    stock_code=code,
                    stock_name=name,
                    professional_score=round(float(row.get("professional_score", 0)), 3),
                    professional_level=str(row.get("professional_level", "")),
                    signal_types=str(row.get("signal_types", "")),
                )
            )
            seen.add(code)

    add_from(a_df, "A 级重点观察", MAX_HOLDINGS)
    if len(selected) < MIN_A_COUNT:
        add_from(b_df, "B 级普通观察补足", MAX_HOLDINGS)
        source = f"A 级可用股票不足 {MIN_A_COUNT} 只，已用 B 级补足"
    else:
        source = "A 级重点观察"
    return selected, skipped, source


def load_price_panel(selected: list[PortfolioStock]) -> tuple[pd.DataFrame, dict[str, str]]:
    """读取选中股票最近 60 个自然日的收盘价矩阵。"""

    if not PRICE_CACHE_CSV.exists():
        raise FileNotFoundError(f"未找到行情缓存：{PRICE_CACHE_CSV}")

    codes = [item.stock_code for item in selected]
    df = pd.read_csv(PRICE_CACHE_CSV, dtype={"stock_code": str})
    df["stock_code"] = df["stock_code"].apply(normalize_code)
    df = df[df["stock_code"].isin(codes)].copy()
    if df.empty:
        raise ValueError("行情缓存中没有选中股票的数据。")

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["date", "close"])
    end_date = df["date"].max().date()
    start_date = max(df["date"].min().date(), end_date - timedelta(days=60))
    df = df[(df["date"].dt.date >= start_date) & (df["date"].dt.date <= end_date)]
    panel = df.pivot_table(index="date", columns="stock_code", values="close", aggfunc="last").sort_index()
    meta = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "available_start_date": df["date"].min().date().isoformat(),
        "available_end_date": df["date"].max().date().isoformat(),
    }
    return panel, meta


def run_backtest(panel: pd.DataFrame, selected: list[PortfolioStock]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """执行等权、每 5 个交易日调仓的简化组合回测。"""

    if len(panel) < 2:
        raise ValueError("回测区间有效交易日不足 2 天，无法计算收益。")

    selected_codes = [item.stock_code for item in selected]
    returns = panel[selected_codes].pct_change()
    current_holdings: list[str] = []
    portfolio_value = 1.0
    rows: list[dict[str, Any]] = []

    # 第一个交易日只建立初始持仓，不计算收益。
    dates = list(panel.index)
    for idx, date in enumerate(dates):
        if idx == 0 or (idx % REBALANCE_DAYS == 0):
            # 调仓时只纳入当前有收盘价的股票，缺数据则跳过。
            current_holdings = [code for code in selected_codes if pd.notna(panel.loc[date, code])]

        if idx == 0:
            rows.append(
                {
                    "date": date.date().isoformat(),
                    "daily_return": 0.0,
                    "cumulative_return": 0.0,
                    "portfolio_value": portfolio_value,
                    "holding_count": len(current_holdings),
                    "holdings": ",".join(current_holdings),
                }
            )
            continue

        valid_returns = returns.loc[date, current_holdings].dropna()
        # 缺数据股票本日跳过，剩余可计算股票等权再平衡，属于简化处理。
        daily_ret = float(valid_returns.mean()) if not valid_returns.empty else 0.0
        portfolio_value *= 1 + daily_ret
        rows.append(
            {
                "date": date.date().isoformat(),
                "daily_return": daily_ret,
                "cumulative_return": portfolio_value - 1,
                "portfolio_value": portfolio_value,
                "holding_count": int(valid_returns.shape[0]),
                "holdings": ",".join(valid_returns.index.tolist()),
            }
        )

    result = pd.DataFrame(rows)
    metrics = calc_metrics(result)
    return result, metrics


def calc_metrics(result: pd.DataFrame) -> dict[str, Any]:
    """计算简化绩效指标。"""

    daily_returns = result["daily_return"].astype(float)
    cumulative = float(result["portfolio_value"].iloc[-1] - 1)
    running_max = result["portfolio_value"].cummax()
    drawdown = result["portfolio_value"] / running_max - 1
    max_drawdown = float(drawdown.min())
    mean_ret = float(daily_returns.mean())
    vol = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    sharpe = float(mean_ret / vol * math.sqrt(252)) if vol > 0 else 0.0
    return {
        "cumulative_return": cumulative,
        "max_drawdown": max_drawdown,
        "daily_return_mean": mean_ret,
        "daily_return_volatility": vol,
        "simple_sharpe": sharpe,
        "trade_days": int(len(result)),
    }


def pct(value: float) -> str:
    """格式化百分比。"""

    return f"{value * 100:.2f}%"


def write_outputs(
    result: pd.DataFrame,
    metrics: dict[str, Any],
    selected: list[PortfolioStock],
    skipped: list[dict[str, Any]],
    source: str,
    dates: dict[str, str],
) -> None:
    """写出 CSV、Markdown 和 JSON 状态。"""

    result.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    status = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "backtest_type": "local_csv_simplified_portfolio_backtest",
        "is_rqalpha_backtest": False,
        "project_boundary": {
            "modify_sequoia_core": False,
            "write_sequoia_db": False,
            "auto_trading": False,
            "live_order": False,
            "broker_account": False,
            "telegram": False,
        },
        "inputs": {"signals_csv": str(SIGNALS_CSV), "price_cache_csv": str(PRICE_CACHE_CSV)},
        "outputs": {"csv": str(OUT_CSV), "markdown": str(OUT_MD), "status": str(OUT_STATUS)},
        "selection_source": source,
        "selected": [asdict(item) for item in selected],
        "skipped": skipped,
        "dates": dates,
        "metrics": metrics,
        "assumptions": [
            "不考虑真实滑点",
            "不考虑交易冲击成本",
            "不考虑涨跌停成交约束",
            "不考虑停牌细节，缺数据则跳过",
            "每 5 个交易日按可用股票等权调仓",
        ],
    }
    OUT_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = []
    lines.append("# 本地信号组合简化回测")
    lines.append("")
    lines.append(f"生成时间：{status['generated_at']}")
    lines.append("")
    lines.append("## 一、重要声明")
    lines.append("")
    lines.append("- 这是本地 CSV 简化组合回测，不是 RQAlpha 回测。")
    lines.append("- 本结果不构成投资建议。")
    lines.append("- 本脚本不做自动交易，不做实盘下单，不调用真实账户。")
    lines.append("- 本脚本不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库。")
    lines.append("")
    lines.append("## 二、回测配置")
    lines.append("")
    lines.append(f"- 股票池来源：{source}")
    lines.append(f"- 回测区间：{dates['start_date']} ~ {dates['end_date']}")
    lines.append(f"- 调仓频率：每 {REBALANCE_DAYS} 个交易日")
    lines.append(f"- 持仓数量上限：{MAX_HOLDINGS}")
    lines.append(f"- 实际持仓股票数：{len(selected)}")
    lines.append("")
    lines.append("## 三、简化绩效")
    lines.append("")
    lines.append(f"- 组合累计收益：{pct(metrics['cumulative_return'])}")
    lines.append(f"- 最大回撤：{pct(metrics['max_drawdown'])}")
    lines.append(f"- 日收益均值：{pct(metrics['daily_return_mean'])}")
    lines.append(f"- 日收益波动：{pct(metrics['daily_return_volatility'])}")
    lines.append(f"- 简易夏普：{metrics['simple_sharpe']:.3f}")
    lines.append(f"- 有效交易日：{metrics['trade_days']}")
    lines.append("")
    lines.append("## 四、持仓股票池")
    lines.append("")
    lines.append("| stock_code | stock_name | professional_score | professional_level | signal_types |")
    lines.append("|---|---|---:|---|---|")
    for item in selected:
        lines.append(
            f"| {item.stock_code} | {item.stock_name} | {item.professional_score} | {item.professional_level} | {item.signal_types} |"
        )
    lines.append("")
    if skipped:
        lines.append("## 五、跳过说明")
        lines.append("")
        for item in skipped[:20]:
            lines.append(f"- {item.get('stock_code')} {item.get('stock_name')}：{item.get('reason')}")
        lines.append("")
    lines.append("## 六、简化假设与限制")
    lines.append("")
    lines.append("- 不考虑真实滑点。")
    lines.append("- 不考虑交易冲击成本。")
    lines.append("- 不考虑涨跌停成交约束。")
    lines.append("- 不考虑停牌细节，缺数据则跳过。")
    lines.append("- 这是在 RQAlpha bundle 暂不可用时的替代验证，不是 RQAlpha 回测。")
    lines.append("")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """主入口。"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        selected, skipped, source = select_stock_pool()
        if not selected:
            raise ValueError("没有可用于本地简化组合回测的股票。")
        panel, dates = load_price_panel(selected)
        result, metrics = run_backtest(panel, selected)
        write_outputs(result, metrics, selected, skipped, source, dates)
        print(f"本地信号组合简化回测 CSV 已生成：{OUT_CSV}")
        print(f"本地信号组合简化回测报告已生成：{OUT_MD}")
        print("注意：这是本地 CSV 简化组合回测，不是 RQAlpha 回测。")
        return 0
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，输出清楚状态。
        status = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "backtest_type": "local_csv_simplified_portfolio_backtest",
            "is_rqalpha_backtest": False,
            "success": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "project_boundary": {
                "modify_sequoia_core": False,
                "write_sequoia_db": False,
                "auto_trading": False,
                "live_order": False,
                "broker_account": False,
                "telegram": False,
            },
        }
        OUT_STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        OUT_MD.write_text(
            "\n".join(
                [
                    "# 本地信号组合简化回测",
                    "",
                    "本地简化组合回测未成功生成。",
                    "",
                    f"- 失败原因：{status['reason']}",
                    "- 这是本地 CSV 简化组合回测，不是 RQAlpha 回测。",
                    "- 不构成投资建议，不做自动交易，不做实盘下单。",
                ]
            ),
            encoding="utf-8",
        )
        print(f"本地信号组合简化回测失败：{status['reason']}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
