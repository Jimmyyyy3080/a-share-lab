from pathlib import Path
from datetime import date
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
DATA = ROOT / "data"

today = date.today().isoformat()

pro_path = OUT / "professional_signals.csv"
watch_path = OUT / "final_watchlist.csv"
news_path = DATA / f"daily_news_{today}.md"
fresh_path = OUT / "data_freshness.md"
out_path = OUT / f"a_share_brief_report_{today}.md"

pro = pd.read_csv(pro_path) if pro_path.exists() else pd.DataFrame()
watch = pd.read_csv(watch_path) if watch_path.exists() else pd.DataFrame()


def pick_level(df, col, key, n=10):
    if df.empty or col not in df.columns:
        return pd.DataFrame()
    filtered = df[df[col].astype(str).str.contains(key, na=False, regex=False)]
    score_col = "professional_score" if "professional_score" in filtered.columns else "candidate_score"
    if score_col in filtered.columns:
        filtered = filtered.sort_values(score_col, ascending=False)
    return filtered.head(n)


def fmt_stock_rows(df, title):
    if df.empty:
        return f"## {title}\n\n暂无。\n"

    lines = [f"## {title}\n"]
    for _, r in df.iterrows():
        code = r.get("stock_code", "")
        name = r.get("stock_name", "")
        score = r.get("professional_score", r.get("candidate_score", ""))
        level = r.get("professional_level", r.get("watchlist_level", ""))
        industry = r.get("industry", "")
        close = r.get("close", "")
        rps20 = r.get("rps20", "")
        rps60 = r.get("rps60", "")
        rps120 = r.get("rps120", "")
        signal = r.get("signal_types", r.get("candidate_type", ""))
        risk = r.get("risk_flags", "")
        watch_point = r.get("next_day_watch_point", "")

        lines.append(f"""### {name}（{code}）

- 等级：{level}
- 评分：{score}
- 收盘价：{close}
- 行业：{industry}
- 触发信号：{signal}
- RPS20 / RPS60 / RPS120：{rps20} / {rps60} / {rps120}
- 风险标记：{risk}
- 次日观察点：{watch_point}
""")
    return "\n".join(lines)


a = pick_level(pro, "professional_level", "A 级重点观察", 10)
b = pick_level(pro, "professional_level", "B 级普通观察", 10)
c = pick_level(pro, "professional_level", "C 级备选观察", 10)

if a.empty and not watch.empty:
    a = pick_level(watch, "watchlist_level", "core_watchlist", 10)
if b.empty and not watch.empty:
    b = pick_level(watch, "watchlist_level", "secondary_watchlist", 10)
if c.empty and not watch.empty:
    c = pick_level(watch, "watchlist_level", "backup_watchlist", 10)

news_text = news_path.read_text(encoding="utf-8") if news_path.exists() else "今日重大消息文件缺失，请人工补充。"
fresh_text = fresh_path.read_text(encoding="utf-8")[:1200] if fresh_path.exists() else "数据新鲜度文件缺失。"

if not pro.empty and "professional_level" in pro.columns:
    level_counts = pro["professional_level"].value_counts(dropna=False).to_string()
else:
    level_counts = "暂无专业信号数据。"

section_a = fmt_stock_rows(a, "四、A 级重点观察 Top 10")
section_b = fmt_stock_rows(b, "五、B 级普通观察 Top 10")
section_c = fmt_stock_rows(c, "六、C 级备选观察 Top 10")

md = f"""# A股每日复盘与量化观察精简日报

报告日期：{today}

> 本报告只用于研究复盘和观察池，不构成投资建议，不做自动交易，不做实盘下单。

---

## 一、数据状态摘要

- 主行情源：outputs/full_market_recent_price_cache.csv
- 当前使用未复权价格
- Sequoia-X 数据库未完整更新
- 专业信号来源：outputs/professional_signals.csv
- 观察池来源：outputs/final_watchlist.csv
- 完整研究版：outputs/a_share_daily_report_{today}.docx

### 数据新鲜度摘要

{fresh_text}

---

## 二、今日重大消息摘要

{news_text}

---

## 三、专业信号分布

```text
{level_counts}
```

---

{section_a}

---

{section_b}

---

{section_c}

---

## 七、风险提示

- 当前市场状态若为 risk_off，应降低突破类信号权重。
- 涨幅过高、RSI 过热、量能不足、跌破 MA20/MA60 的股票需要谨慎。
- 缠论结构为近似判断，需要人工复核。
- 本报告不构成投资建议，不做自动交易，不做实盘下单。
"""

out_path.write_text(md, encoding="utf-8")
print(f"已生成：{out_path}")
