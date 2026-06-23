from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"

PRICE_FILE = OUT / "full_market_recent_price_cache.csv"
SIGNAL_FILE = OUT / "professional_signals.csv"

OUT_CSV = OUT / "signal_forward_return_analysis.csv"
OUT_MD = OUT / "signal_forward_return_analysis.md"


def normalize_code(code):
    """统一股票代码格式，只保留 6 位数字。"""
    if pd.isna(code):
        return ""
    s = str(code).strip()
    s = s.replace("sh.", "").replace("sz.", "")
    s = s.replace(".SH", "").replace(".SZ", "")
    return s.zfill(6)[-6:]


def safe_float(x):
    try:
        return float(x)
    except Exception:
        return np.nan


def calc_forward_returns(price_df, signal_df):
    results = []

    price_df["stock_code"] = price_df["stock_code"].apply(normalize_code)
    signal_df["stock_code"] = signal_df["stock_code"].apply(normalize_code)

    price_df["date"] = pd.to_datetime(price_df["date"])
    price_df["close"] = price_df["close"].apply(safe_float)

    # 使用每只股票最新一天作为信号日
    latest_date = price_df["date"].max()

    horizons = [1, 3, 5, 10, 20]

    for _, sig in signal_df.iterrows():
        code = sig.get("stock_code", "")
        name = sig.get("stock_name", "")
        level = sig.get("professional_level", "")
        score = sig.get("professional_score", "")
        signal_types = sig.get("signal_types", "")
        market_regime = sig.get("market_regime", "")
        risk_flags = sig.get("risk_flags", "")

        one = price_df[price_df["stock_code"] == code].sort_values("date").copy()
        if one.empty:
            continue

        # 找到最新交易日的位置
        one = one.reset_index(drop=True)
        latest_idx = one.index[one["date"] == latest_date].tolist()

        if not latest_idx:
            # 如果这只股票没有最新日期，就用它自己的最后一天
            idx = len(one) - 1
            signal_date = one.loc[idx, "date"]
        else:
            idx = latest_idx[-1]
            signal_date = latest_date

        entry_close = one.loc[idx, "close"]

        row = {
            "stock_code": code,
            "stock_name": name,
            "signal_date": signal_date.date().isoformat(),
            "entry_close": entry_close,
            "professional_level": level,
            "professional_score": score,
            "signal_types": signal_types,
            "market_regime": market_regime,
            "risk_flags": risk_flags,
        }

        for h in horizons:
            future_idx = idx + h
            if future_idx < len(one):
                future_close = one.loc[future_idx, "close"]
                ret = (future_close / entry_close - 1) * 100
                row[f"return_{h}d"] = round(ret, 3)
                row[f"future_close_{h}d"] = future_close
            else:
                row[f"return_{h}d"] = np.nan
                row[f"future_close_{h}d"] = np.nan

        results.append(row)

    return pd.DataFrame(results)


def summarize(df):
    lines = []
    lines.append("# 专业信号未来收益验证报告\n")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    lines.append("> 本报告仅用于历史统计和信号验证，不构成投资建议，不做自动交易，不做实盘下单。\n")

    if df.empty:
        lines.append("未生成有效结果。可能原因：股票代码不匹配、行情缓存缺失、professional_signals.csv 为空。\n")
        return "\n".join(lines)

    horizons = ["return_1d", "return_3d", "return_5d", "return_10d", "return_20d"]

    lines.append("## 一、样本概况\n")
    lines.append(f"- 样本数量：{len(df)}")
    lines.append(f"- 信号日期范围：{df['signal_date'].min()} ~ {df['signal_date'].max()}")
    lines.append("")

    if "professional_level" in df.columns:
        lines.append("### 专业等级分布\n")
        lines.append("```text")
        lines.append(str(df["professional_level"].value_counts(dropna=False)))
        lines.append("```\n")

    lines.append("## 二、按专业等级统计未来收益\n")

    for level, g in df.groupby("professional_level", dropna=False):
        lines.append(f"### {level}\n")
        lines.append(f"- 样本数量：{len(g)}")

        for col in horizons:
            valid = g[col].dropna()
            if valid.empty:
                lines.append(f"- {col}：暂无未来数据")
            else:
                win_rate = (valid > 0).mean() * 100
                lines.append(
                    f"- {col}：平均 {valid.mean():.2f}%｜中位数 {valid.median():.2f}%｜胜率 {win_rate:.1f}%｜最大亏损 {valid.min():.2f}%｜最大收益 {valid.max():.2f}%"
                )
        lines.append("")

    lines.append("## 三、按信号类型统计\n")

    if "signal_types" in df.columns:
        exploded = df.copy()
        exploded["signal_types"] = exploded["signal_types"].fillna("").astype(str)
        exploded = exploded.assign(signal_type=exploded["signal_types"].str.split(",")).explode("signal_type")
        exploded["signal_type"] = exploded["signal_type"].str.strip()
        exploded = exploded[exploded["signal_type"] != ""]

        if exploded.empty:
            lines.append("暂无 signal_types 可统计。\n")
        else:
            for st, g in exploded.groupby("signal_type"):
                lines.append(f"### {st}\n")
                lines.append(f"- 样本数量：{len(g)}")
                for col in ["return_1d", "return_3d", "return_5d", "return_10d"]:
                    valid = g[col].dropna()
                    if valid.empty:
                        lines.append(f"- {col}：暂无未来数据")
                    else:
                        win_rate = (valid > 0).mean() * 100
                        lines.append(f"- {col}：平均 {valid.mean():.2f}%｜胜率 {win_rate:.1f}%")
                lines.append("")

    lines.append("## 四、按市场状态统计\n")

    if "market_regime" in df.columns:
        for regime, g in df.groupby("market_regime", dropna=False):
            lines.append(f"### {regime}\n")
            lines.append(f"- 样本数量：{len(g)}")
            for col in ["return_1d", "return_3d", "return_5d", "return_10d"]:
                valid = g[col].dropna()
                if valid.empty:
                    lines.append(f"- {col}：暂无未来数据")
                else:
                    win_rate = (valid > 0).mean() * 100
                    lines.append(f"- {col}：平均 {valid.mean():.2f}%｜胜率 {win_rate:.1f}%")
            lines.append("")

    lines.append("## 五、重要说明\n")
    lines.append("- 如果当前信号日已经是缓存最新交易日，则未来收益可能暂时为空。")
    lines.append("- 这不是脚本错误，而是因为还没有未来行情。")
    lines.append("- 后续每天更新行情后，可以重新运行本脚本，逐步积累真实 forward return。")
    lines.append("- 第一阶段用 pandas 做信号验证；第二阶段再接 RQAlpha 做组合回测。")

    return "\n".join(lines)


def main():
    if not PRICE_FILE.exists():
        raise FileNotFoundError(f"行情缓存不存在：{PRICE_FILE}")

    if not SIGNAL_FILE.exists():
        raise FileNotFoundError(f"专业信号文件不存在：{SIGNAL_FILE}")

    price_df = pd.read_csv(PRICE_FILE)
    signal_df = pd.read_csv(SIGNAL_FILE)

    result = calc_forward_returns(price_df, signal_df)
    result.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    md = summarize(result)
    OUT_MD.write_text(md, encoding="utf-8")

    print(f"已生成 CSV：{OUT_CSV}")
    print(f"已生成 Markdown：{OUT_MD}")


if __name__ == "__main__":
    main()