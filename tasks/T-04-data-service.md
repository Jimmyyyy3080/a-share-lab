# T-04: 查询数据接口（复用现有分析脚本输出）

## 目标
创建 `qq_bot/data_service.py`，封装对现有 `outputs/` 数据的读取接口。**不调用现有 scripts/ 脚本**，只读取它们已经生成好的 CSV/JSON 文件。

## 原理
现有分析管线每天运行，把结果写入 `outputs/` 目录中的 CSV 和 JSON 文件。机器人直接读取这些文件，不需要自己查行情。

## 需要实现的接口

### 1. 查个股行情
```python
def query_stock(code_or_name: str) -> Optional[dict]
```
**数据来源**：优先读取 `outputs/agent_stock_pool.json`，必要时补充 `outputs/full_market_recent_price_cache.csv` 的最新交易日行情。

> 注意：`full_market_recent_price_cache.csv` 是历史长表，字段为 `stock_code/date/open/high/low/close/volume/amount`，不是 `price/change_pct` 这种快照字段。实现时需要先筛选最新交易日，再按 `stock_code` 查找。

返回格式：
```python
{
    "code": "600519",
    "name": "贵州茅台",
    "price": 1580.00,           # 对应 close
    "change_pct": 2.35,         # 如可从股票池 pct_20d/行情计算得到；无则 None
    "open": 1545.00,
    "high": 1590.00,
    "low": 1540.00,
    "amount_yi": 3.2,           # 成交额（亿），由 amount / 1e8 得到
    "volume": 123456789,
    "final_score": 88.83,
    "grade": "A 级重点观察",
    "allowed_action": "observe_only",
    "entry_reason": "...",
    "avoid_reason": "...",
    "latest_trade_date": "2026-06-22",
    "sources": ["agent_stock_pool", "full_market_recent_price_cache"]
}
```

### 2. 查大盘
```python
def query_market_index() -> dict
```
**数据来源**：`outputs/visual_dashboard_data.json` 中的 `market` 字段。

### 3. 查板块排名
```python
def query_sector_ranking(top_n: int = 10) -> list[dict]
```
**数据来源**：`outputs/eastmoney_concept_board_summary.csv`

### 4. 查涨停/跌停
```python
def query_limit_up_down() -> dict
```
**数据来源**：`outputs/daily_strategy_observation.json`（如果包含涨停数据）
或 `outputs/professional_signals.csv`

### 5. 查火箭发射候选
```python
def query_rocket_candidates() -> list[dict]
```
**数据来源**：`outputs/full_market_recent_price_cache.csv` + `outputs/agent_stock_pool.json`
筛选条件：涨幅 > 5% 且 成交额 > 1亿

### 6. 个股深度分析
```python
def query_deep_analysis(code: str) -> Optional[dict]
```
**数据来源**：合并 `outputs/akquant_factor_scores.csv` + `outputs/chan_structure_scores.csv` + `outputs/technical_factor_scores.csv`

返回更完整的技术面+资金面+缠论分析。

## 需要读取的 CSV/JSON 文件清单

| 文件名 | 格式 | 用途 | CSV 列名（关键） |
|--------|------|------|-----------------|
| `full_market_recent_price_cache.csv` | CSV | ⭐稳定主行情源（历史长表，需要筛最新日期） | stock_code, date, open, high, low, close, volume, amount |
| `agent_stock_pool.json` | JSON | ⭐标准股票池（优先用这个做自选/筛选） | items[].stock_code, items[].stock_name, final_score, allowed_action |
| `visual_dashboard_data.json` | JSON | 市场状态、板块、新闻和数据质量 | market, sector.items, news.items, data_quality |
| `akquant_factor_scores.csv` | CSV | AKQuant 因子评分 | 结构和列名待读取确认 |
| `chan_structure_scores.csv` | CSV | 缠论结构评分 | 结构和列名待读取确认 |
| `technical_factor_scores.csv` | CSV | 技术因子评分 | 结构和列名待读取确认 |
| `eastmoney_concept_board_summary.csv` | CSV | 板块概念排名 | 结构和列名待读取确认 |
| `professional_signals.csv` | CSV | 专业信号 | 结构和列名待读取确认 |
| `daily_strategy_observation.json` | JSON | 每日策略观察 | 结构和列名待读取确认 |

> ⚠️ 注意：主行情源是 `full_market_recent_price_cache.csv` 而非 `recent_price_cache.csv`（后者是旧缓存，可能已过时）

## 实现建议

1. 先用 `pandas.read_csv()` 或 `json.load()` 读取
2. 加缓存（`functools.lru_cache` 或 60秒TTL缓存），避免频繁IO
3. 每种查询最后更新时间 = 文件的 mtime
4. 查不到返回空/None，不抛异常
5. 所有查询接口只读 `outputs/`，不调用 `scripts/`，不触发行情更新

## 验证
```python
from qq_bot.data_service import query_stock, query_market_index, query_sector_ranking

# 查茅台
print(query_stock("600519"))

# 查大盘
print(query_market_index())

# 查板块
print(query_sector_ranking(5))
```
