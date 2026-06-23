# A股日常自动运行说明

本文档说明如何手动测试极速日常更新、完整日常流水线，以及如何安装/卸载 Mac crontab 定时任务。

## 一、手动测试极速日常更新

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python scripts/update_market_daily_fast.py --source auto --days 3 --resume
```

极速更新器默认只补最近 3 个自然日数据。`--source auto` 会按以下优先级尝试：

1. Eastmoney direct：用 `requests` 直连东方财富 push2 API，不依赖 AkShare；
2. AkShare / 东方财富全市场快照；
3. baostock 逐只股票增量更新。

Eastmoney direct 和 AkShare 快照都不会使用系统日期硬填行情日期。如果快照无法确认日期，脚本只生成报告，不强行写入主缓存。baostock 仍是最稳兜底，但速度较慢。

查看极速更新报告：

```bash
open outputs/akshare_latest_snapshot_report.md
open outputs/eastmoney_direct_snapshot_report.md
open outputs/daily_fast_update_report.md
open outputs/baostock_latest_probe.md
```

## 二、手动测试完整日常流水线

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
scripts/auto_daily_a_share_pipeline.sh
```

流水线会依次执行：

1. `python scripts/update_market_daily_fast.py --source auto --days 3 --resume`
2. `python scripts/check_data_freshness.py`
3. `SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh`
4. `scripts/run_rqalpha_backtest_pipeline.sh`

RQAlpha / 本地组合回测 pipeline 是弱依赖，失败不会中断日报主流程。

## 三、收盘后自动尝试流水线

baostock 是当前最稳的数据源，但逐只股票请求较慢。为了避免晚上人工等待，可以使用收盘后自动尝试流水线：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
chmod +x scripts/after_close_auto_pipeline.sh
scripts/after_close_auto_pipeline.sh --target-date 2026-06-12 --force
```

行为说明：

1. 先用 baostock 单股探测目标交易日是否已经可返回；
2. 如果数据源尚未更新到目标日期，自动写日志后退出，不运行全市场更新；
3. 如果目标日期可用，则运行 `python scripts/update_market_daily_fast.py --source baostock --target-date 目标日期 --resume --only-missing-target-date`；
4. 增量更新只补目标日期缺失股票，不清空旧缓存；
5. 更新后运行 `scripts/check_data_freshness.py`；
6. 只有目标日期覆盖股票数达到 4500 或当前股票池 85% 以上，才自动生成日报；
7. RQAlpha / 本地组合回测失败不会中断主流程；
8. 如果 `config/telegram.env` 已配置，会发送“观察池/研究报告已生成”的完成通知；未配置则跳过。

防重复状态文件：

```text
outputs/after_close_auto_status.json
```

如果某个目标日期已经成功生成过报告，后续同一天 cron 再触发会直接退出。需要强制重跑时使用 `--force`。

查看收盘后流水线日志：

```bash
ls logs
tail -100 logs/after_close_auto_*.log
```

## 四、查看日志

```bash
ls logs
tail -100 logs/auto_daily_a_share_$(date +%F).log
```

## 五、安装每日自动运行

默认每天晚上 20:00 自动运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
chmod +x scripts/install_daily_cron.sh
scripts/install_daily_cron.sh
```

查看是否安装成功：

```bash
crontab -l
```

安装脚本会保留用户已有 crontab，只替换以下标记之间的任务：

```text
A_SHARE_DAILY_PIPELINE_START
A_SHARE_DAILY_PIPELINE_END
```

## 六、安装收盘后多时段自动尝试

收盘后自动任务默认在以下时间尝试：

```text
15:40、16:30、17:30、18:30、20:00
```

安装命令：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
chmod +x scripts/install_after_close_cron.sh
scripts/install_after_close_cron.sh
crontab -l
```

安装脚本会保留用户已有 crontab，只替换以下标记之间的任务：

```text
A_SHARE_AFTER_CLOSE_START
A_SHARE_AFTER_CLOSE_END
```

## 七、卸载收盘后多时段自动尝试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
chmod +x scripts/uninstall_after_close_cron.sh
scripts/uninstall_after_close_cron.sh
crontab -l
```

卸载脚本只删除 `A_SHARE_AFTER_CLOSE_START` 到 `A_SHARE_AFTER_CLOSE_END` 之间的任务，保留用户其他 crontab。

## 八、卸载每日自动运行

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
chmod +x scripts/uninstall_daily_cron.sh
scripts/uninstall_daily_cron.sh
crontab -l
```

卸载脚本只删除 `A_SHARE_DAILY_PIPELINE_START` 到 `A_SHARE_DAILY_PIPELINE_END` 之间的任务，保留用户其他 crontab。

## 九、Mac 运行注意事项

- Mac 必须开机并能联网。
- 如果 Mac 完全关机，cron 不会执行。
- 如果 Mac 深度睡眠，cron 可能不会按时执行。
- 如果需要更可靠的唤醒执行，后续可单独评估 launchd 或电源计划。

## 十、全量更新与极速更新的区别

- `scripts/update_full_market_baostock.py` 用于重建历史缓存、扩展历史窗口或修复缓存损坏。
- `scripts/update_market_daily_fast.py` 用于日常补最近 3 天；默认优先 Eastmoney direct，其次 AkShare，最后 baostock 兜底。
- 日常不应该每天运行 `update_full_market_baostock.py --refresh-cache --days 320`，因为它会重新请求全市场历史窗口，速度很慢。
- 极速更新只补最近 3 天，但会与旧缓存合并，旧历史仍保留。
- 因为旧历史仍保留，所以 MA60、RPS120、缠论结构、专业信号、未来收益验证和本地组合回测不会因为只补最近 3 天而丢失历史窗口。
- 如果 Eastmoney direct 或 AkShare 快照可用，日常更新不需要逐只调用 baostock。
- 如果所有快速源失败，baostock 仍保留为历史补齐和兜底路径。
- 收盘后自动尝试流水线使用 baostock 作为稳健源，但只补目标日期缺失股票，并在后台多时段重试，避免人工等待。

## 十一、边界声明

- 当前系统只做研究报告、观察池和历史/本地回测验证。
- 不构成投资建议。
- 不做自动交易。
- 不做实盘下单。
- 不调用真实账户。
- 不修改 Sequoia-X 核心代码。
- 不写入 Sequoia-X SQLite 数据库。
