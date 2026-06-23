# T-05: 回复模板（response_templates.py）

## 目标
创建 `qq_bot/response_templates.py`，定义所有发送给 QQ 用户的消息格式。

所有模板最后必须调用 `compliance.finalize_output()`。

## 模板清单

### 1. 个股行情（Phase 1 基础查询）
```
📈 [股票名](代码)
现价：XXX  交易日：YYYY-MM-DD
────────────────
今开：XXX  最高：XXX  最低：XXX
成交额：XX亿
────────────────
量化评分：XX/100  等级：[A/B/C/未分级]
状态：observe_only / review_only / blocked_*
────────────────
[1-2句客观描述，来自 entry_reason / avoid_reason]
```

### 2. 个股深度分析（Phase 1 暂不区分会员）
```
📊 【深度观察】[股票名](代码)
────────────────
🎯 量化评分：XX/100  等级：[A/B/C]

📐 技术面观察：
• Professional：等级/分数
• AKQ：等级/分数
• RPS20/RPS60：XX/XX
• 缠论：[最近笔方向/中枢位置]

🧾 数据与验证：
• validation_status：pass/stale/unknown
• recent_signal_quality：...

📌 观察要点：[1-2句中性描述]
```

### 3. 市场状态
```
📊 【市场状态】
────────────────
交易日：YYYY-MM-DD
市场闸门：risk_on / risk_off / neutral
情绪温度：XX%
────────────────
上涨：XXX家  下跌：XXX家  平盘：XXX家
MA20上方占比：XX%
两市成交额：XXXX亿
────────────────
[来自 market.reason 的客观说明]
```

### 4. 板块排名
```
📊 【板块涨幅排名 Top10】
────────────────
1. [板块名]  [+/-]X.XX%  │  领涨：[股名]
2. [板块名]  [+/-]X.XX%  │  领涨：[股名]
...
10. [板块名] [+/-]X.XX%  │  领涨：[股名]
────────────────
数据来源：东方财富概念板块
```

### 5. 火箭发射推送
```
🚀 【火箭发射监测】
────────────────
[股名](代码)  X.XX% ↑
现价：XXX  成交额：XX亿
最新交易日：YYYY-MM-DD
────────────────
```

### 6. 每日复盘推送
```
📋 【A股量化复盘】YYYY-MM-DD
────────────────
📊 大盘回顾：[上证/深证/创业板涨跌摘要]

🔥 今日异动：
• [火箭发射/涨停等亮点]

🏆 板块观察：
• 涨幅前三：[板块名/板块名/板块名]

📌 明日观察：
• [1-2只今日强势且有信号的品种]

💡 量化模型信号：[信号数量/胜率参考]
```

### 7. 查询限额提示

Phase 1 暂缓会员管理，不实现查询限额提示。该模板保留到 T-07 会员系统恢复时再补。

### 8. 未识别消息
```
❓ 未识别您的查询。试试：
• 发股票代码或名称查行情（如 600519 或 茅台）
• 发"大盘"看指数
• 发"板块"看板块排名
• 发"涨停"查看今日涨停/跌停
```

## 实现接口

```python
def format_stock_quote(data: dict) -> str: ...
def format_market_index(data: dict) -> str: ...
def format_sector_ranking(data: list[dict]) -> str: ...
def format_rocket_alert(data: dict) -> str: ...
def format_daily_review(data: dict) -> str: ...
def format_help_reply() -> str: ...
```

每个函数最后都调用 `compliance.finalize_output()`。
