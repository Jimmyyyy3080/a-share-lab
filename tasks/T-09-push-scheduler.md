# T-09: 定时推送调度（push_scheduler.py）

## 目标
创建 `qq_bot/push_scheduler.py`，使用 APScheduler 调度每日定时推送任务。

## 推送时间线

| 时间 | 推送内容 | 数据源 |
|------|---------|--------|
| 08:45 | 开盘前瞻 | outputs/daily_strategy_observation.json + outputs/market_news_YYYY-MM-DD.md |
| 11:30 | 午间复盘 | outputs/agent_stock_pool.json + outputs/visual_dashboard_data.json |
| 15:00 | 收盘异动总结 | outputs/full_market_recent_price_cache.csv 最新交易日 + outputs/agent_stock_pool.json |
| 15:30 | 今日量化信号+明日关注 | outputs/daily_strategy_observation.json + outputs/paper_trading_report.md |
| 20:00 | 完整日报 | 优先 outputs/a_share_daily_report_full_YYYY-MM-DD.md，其次 outputs/a_share_daily_report_YYYY-MM-DD.md |

## 代码结构

```python
# qq_bot/push_scheduler.py

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger


class PushScheduler:
    def __init__(self, target_groups: list[int]):
        self.scheduler = BackgroundScheduler()
        self.groups = target_groups

    def start(self):
        """注册所有定时任务并启动调度器。"""

        # 08:45 开盘前瞻
        self.scheduler.add_job(
            self._push_premarket,
            CronTrigger(hour=8, minute=45),
            id="premarket_push",
        )

        # 11:30 午间复盘
        self.scheduler.add_job(
            self._push_midday,
            CronTrigger(hour=11, minute=30),
            id="midday_push",
        )

        # 15:00 收盘异动总结
        self.scheduler.add_job(
            self._push_close_alert,
            CronTrigger(hour=15, minute=0),
            id="close_alert_push",
        )

        # 15:30 量化信号+明日关注
        self.scheduler.add_job(
            self._push_signal_summary,
            CronTrigger(hour=15, minute=30),
            id="signal_push",
        )

        # 20:00 完整日报
        self.scheduler.add_job(
            self._push_daily_report,
            CronTrigger(hour=20, minute=0),
            id="daily_report_push",
        )

        self.scheduler.start()

    def stop(self):
        self.scheduler.shutdown(wait=False)

    def _push_to_groups(self, message: str):
        """向所有目标群推送消息（通过 NapCat HTTP API）。"""
        from qq_bot.compliance import finalize_output
        from qq_bot.message_handler import send_message

        message = finalize_output(message)
        for gid in self.groups:
            send_message("group", gid, message)

    def _push_premarket(self):
        # 读取 outputs/market_news_YYYY-MM-DD.md 和 daily_strategy_observation.json
        # 拼成开盘前瞻格式
        ...

    def _push_midday(self):
        # 取标准股票池中分数较高且非 blocked 的观察标的，结合市场状态生成午间摘要
        ...

    def _push_close_alert(self):
        # 基于 full_market_recent_price_cache.csv 最新交易日 + agent_stock_pool 生成收盘异动摘要
        ...

    def _push_signal_summary(self):
        # 读取 daily_strategy_observation.json + paper_trading_report.md
        ...

    def _push_daily_report(self):
        # 读取 outputs/a_share_daily_report_full_YYYY-MM-DD.md 或 outputs/a_share_daily_report_YYYY-MM-DD.md
        # 如果文件不存在则跳过
        ...
```

## 各推送函数的内容格式（请复用 T-05 中的模板）

- `_push_premarket` → 开盘前瞻模板
- `_push_midday` → 午间复盘模板（标准股票池 + 市场状态）
- `_push_close_alert` → 火箭发射汇总模板
- `_push_signal_summary` → 量化信号模板
- `_push_daily_report` → 直接读取已生成的日报 markdown 文件

## Phase 1 边界

- 不触发行情更新，不调用 `scripts/`；
- 不假装实时行情，只基于现有 `outputs/` 文件生成摘要；
- 如果关键文件不存在，记录日志并跳过该条推送，不抛异常中断机器人。

## 验证
```python
from qq_bot.push_scheduler import PushScheduler

scheduler = PushScheduler(target_groups=[123456789])
scheduler.start()
# 观察日志输出
# scheduler.stop()
```
