# T-08: 盯盘轮询引擎（market_watcher.py）

## 目标
创建 `qq_bot/market_watcher.py`，定期扫描本地数据文件，检测火箭发射、板块异动等事件，通过 NapCat API 推送到指定群。

## ⚠️ 重要前提

当前 `full_market_recent_price_cache.csv` 是日频/批量更新产物，不是真正 30 秒实时行情流。
所以 Phase 1 的盯盘策略调整为：

- **盘中轮询频率：** 每 5 分钟（300秒），而非 30 秒
- **检测逻辑：** 每次读取全量 CSV，对比上次快照，发现**新出现**的 >5% 涨幅股票
- **盘中检测仅在交易时段（9:15-15:00）运行**

等后续盘中实时数据流到位后，再缩短轮询间隔。

## 核心架构

```
APScheduler ── 每300秒 ──> check_rockets() ──> 读取 full_market_recent_price_cache.csv
（仅交易时段）                              └─> 对比上次快照 → 新检测到 → send_alert()
                                            
（非交易时段只有每日固定推送，见 T-09）
```

## 检测规则

### 火箭发射检测（交易时段 300秒轮询）
```python
def check_rockets(target_groups: list[int]) -> list[dict]:
    """
    从 full_market_recent_price_cache.csv 扫描所有股票，检测：
    - 涨幅 > ROCKET_THRESHOLD_PCT（5%）
    - 成交额 > 1亿（过滤地量拉升）
    - 对比上次快照，只推送新出现的
    
    返回符合条件且有变化（新进入的）的股票列表。
    需要缓存"已推送列表"，避免同一只股票重复推送（30分钟内不重复）。
    """
```

### 每日定时推送
在 `push_scheduler.py`（另一文件，T-09）中实现，但要在 `bot.py` 中统一启动。

## 防重复推送

实现一个简单的内存缓存：
```python
from datetime import datetime, timedelta
from typing import Any

class DebounceCache:
    """防止同一事件在冷却期内重复推送。"""
    def __init__(self, cooldown_seconds: int = 1800):  # 默认30分钟
        self._cache: dict[str, datetime] = {}  # key → last_push_time
        self.cooldown = timedelta(seconds=cooldown_seconds)

    def should_push(self, key: str) -> bool:
        now = datetime.now()
        if key in self._cache and (now - self._cache[key]) < self.cooldown:
            return False
        self._cache[key] = now
        return True
```

## 推送调用

```python
def push_to_groups(groups: list[int], message: str):
    """向多个群发送消息（通过 NapCat HTTP API）。"""
    for gid in groups:
        send_message("group", gid, message)
```

## 启动/停止

```python
watcher = MarketWatcher()

# 启动
watcher.start(groups=[123456789])  # 要推送的目标群号列表

# 停止
watcher.stop()
```

## 验证
```python
from qq_bot.market_watcher import MarketWatcher

w = MarketWatcher()
w.start(groups=[123456789])  # 仅测试打印，不真的发

# 等60秒后观察输出
# 然后 w.stop()
```
