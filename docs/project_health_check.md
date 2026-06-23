# 项目健康检查

## 2026-06-17 稳定流水线盘中缓存回退检查

- 检查时间：2026-06-17 CST
- 检查范围：`scripts/daily_stable_baostock_pipeline.sh`、`outputs/data_freshness.json`、`logs/stable_daily_2026-06-17.log`。
- 总体结论：稳定流水线已支持盘中 baostock 未返回新日线时回退到本地缓存最新有效交易日，继续生成日报和按需 Telegram 推送。

### 1. 目标日决策

- 优先使用 baostock 单股探测得到的最新可用交易日；
- 如果 baostock 盘中未返回新日线，则读取 `outputs/data_freshness.json` 中的 `full_market_cache.latest_trade_date`；
- 如果缓存最新有效交易日存在，例如 `2026-06-16`，则使用该日期生成日报；
- 只有 baostock 探测为空且缓存最新有效日也不存在时，才退出。

### 2. rebuild 跳过规则

如果目标日等于缓存最新有效日，则跳过 `rebuild_target_date_baostock.py`，直接运行：

```bash
python -u scripts/validate_price_cache.py
python -u scripts/check_data_freshness.py
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
python -u scripts/send_daily_report_telegram.py ...
```

### 3. 本次验证

已运行：

```bash
SKIP_TELEGRAM=1 scripts/daily_stable_baostock_pipeline.sh
```

日志显示：

```text
baostock 盘中未返回新日线
使用缓存最新有效交易日 2026-06-16 生成日报
跳过 rebuild：目标日 2026-06-16 已由本地全市场缓存覆盖
```

最终状态：

- `outputs/stable_daily_pipeline_status.json`：`status=success`
- `target_date=2026-06-16`
- Word：`outputs/a_share_daily_report_2026-06-17.docx`

### 4. 边界检查

- 不修改 baostock 更新脚本；
- 不修改选股逻辑；
- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不做自动交易；
- 不做实盘下单。

## 2026-06-17 稳定日报 Telegram 推送检查

- 检查时间：2026-06-17 CST
- 检查范围：`scripts/send_daily_report_telegram.py`、`scripts/daily_stable_baostock_pipeline.sh`。
- 总体结论：稳定版 baostock 日报流程已在完整成功后接入 Telegram 通知和 Word 附件推送。Telegram 推送失败只写日志，不影响本地日报生成。

### 1. 触发条件

只有以下条件全部满足才发送 Telegram：

- baostock 目标日重建成功；
- 价格校验通过；
- 数据新鲜度检查通过；
- 最新有效日等于目标日；
- Word 日报文件真实存在。

### 2. 消息内容

Telegram 摘要包含：

- 报告日期；
- 行情最新有效交易日；
- market regime；
- professional A/B 数量；
- 综合严选观察池 Top10 简表；
- 重大消息摘要前 3 条；
- Word 日报路径；
- “不构成投资建议、不做自动交易、不做实盘下单”声明。

### 3. 输出与日志

- 推送状态：`outputs/telegram_stable_daily_status_YYYY-MM-DD.json`
- 日志：`logs/stable_daily_YYYY-MM-DD.log`
- `SKIP_TELEGRAM=1` 时跳过发送。

### 4. 边界检查

- 不修改 baostock 更新流程；
- 不修改选股模型；
- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不做自动交易；
- 不做实盘下单。

## 2026-06-17 稳定 baostock 自动流水线修复检查

- 检查时间：2026-06-17 CST
- 检查范围：`scripts/daily_stable_baostock_pipeline.sh`、`logs/stable_daily_2026-06-16.log`、当前 `crontab -l`。
- 总体结论：稳定流水线已改为用 `python -u` 调用 `rebuild_target_date_baostock.py`，rebuild progress 会实时显示在终端并写入 `logs/stable_daily_YYYY-MM-DD.log`。失败时会打印退出码和诊断，不继续生成日报。

### 1. 修复内容

- 设置 `PYTHONUNBUFFERED=1`；
- rebuild 调用改为：

```bash
python -u scripts/rebuild_target_date_baostock.py --target-date "$TARGET_DATE" --resume --sleep 0.2
```

- `validate_price_cache.py` 和 `check_data_freshness.py` 同样使用 `python -u`；
- rebuild 失败后退出，不继续生成日报；
- 只有价格校验通过且最新有效日等于目标日，才生成精简 Word 日报；
- 日报生成后在日志中打印 Word 路径。

### 2. cron 现状

当前 crontab 中存在稳定任务：

```text
30 18 * * * /bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/daily_stable_baostock_pipeline.sh
30 21 * * * /bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/daily_stable_baostock_pipeline.sh
```

但 `logs/stable_daily_2026-06-16.log` 最后记录在上午 `09:59`，没有晚间 `18:30/21:30` 追加记录，因此昨天晚间更像是 cron 没有实际启动，而不是流水线晚间运行失败。常见原因包括 Mac 睡眠、关机、cron 未获得运行机会或系统后台权限限制。

### 3. 边界检查

- 主数据源仍为 baostock；
- 不接 AkShare/efinance 作为稳定主流程；
- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不做自动交易；
- 不做实盘下单；
- 不清空历史缓存。

## 2026-06-16 每日重大消息自动抓取检查

- 检查时间：2026-06-16 CST
- 检查范围：`scripts/fetch_market_news.py`、`scripts/load_market_news.py`、`scripts/generate_compact_daily_report.py`、`outputs/market_news_2026-06-16.md`。
- 总体结论：已将“重大消息摘要”从纯人工文件模式升级为“手工文件优先、自动抓取补齐、结构化影响分析、失败降级提示”。该模块只生成研究报告输入，不接交易、不下单、不写数据库。

### 1. 新闻加载优先级

1. 优先读取 `data/daily_news_YYYY-MM-DD.md`；
2. 手工文件不存在时自动抓取公开财经快讯；
3. 当前自动源为东方财富 7x24 快讯优先，新浪财经滚动新闻备用；
4. 新闻摘要固定分为 `政策消息 / 行业消息 / 公司公告 / 海外催化 / 风险事件` 五个模块；
5. 每条新闻包含标题、来源与时间、一句话摘要、影响方向、关联题材、可能相关观察池股票、为什么重要；
6. 自动匹配 `outputs/unified_watchlist.csv` 与 `outputs/final_watchlist.csv`；
7. 每个分类最多保留 2 条强相关消息；无强相关消息时写“暂无高相关自动抓取条目”；
8. 网络失败或接口变化时不阻断日报，降级为人工补充提示。

### 2. 输出文件

- `data/daily_news_YYYY-MM-DD.md`
- `outputs/market_news_YYYY-MM-DD.md`
- `outputs/market_news_load_status.json`
- `outputs/market_news_fetch_status.json`

### 3. 当前运行结果

- `outputs/market_news_2026-06-16.md` 已生成；
- `outputs/market_news_fetch_status.json` 显示自动抓取成功；
- `outputs/a_share_daily_report_2026-06-16.md` 和 Word 日报的“重大消息摘要”已不再显示“请人工补充”。

### 4. 边界检查

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 自动新闻仅用于研究复盘，不构成投资建议。

## 2026-06-14 每日策略观察与 Paper Trading 补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/daily_strategy_observation.py`、`scripts/daily_a_share_report.sh`、paper trading 本地账本、自动交易边界。
- 总体结论：已新增每日策略观察与模拟跟踪层，并接入 Word 日报。该层只读取本地 CSV，生成模型观察和模拟跟踪，不接交易、不下单、不写数据库。

### 1. 新增脚本

```bash
python scripts/daily_strategy_observation.py
```

输入：

- `outputs/full_market_recent_price_cache.csv`
- `outputs/akquant_factor_scores.csv`
- `outputs/professional_signals.csv`

输出：

- `outputs/daily_strategy_observation.md`
- `outputs/daily_strategy_observation.json`
- `outputs/paper_trading_report.md`
- `outputs/paper_trading_signals.csv`

### 2. 当前运行结果

已运行：

```bash
python scripts/daily_strategy_observation.py
```

当前状态：

- `success=true`
- 有效全市场观察日期：`2026-06-11`
- 当前 market timing：`risk_off`
- 观察池数量：`10`
- 模拟持仓数量：`0`
- paper trading 记录数：`10`

### 3. 策略规则

- 只生成 `AKQ-A 且 professional A/B` 的 Top10 观察池；
- risk_on 才进入模拟跟踪；
- risk_off 空仓观察；
- 不追涨停；
- 不买距离 MA20 过远；
- 优先强势回踩、缩量企稳、突破后回踩；
- 默认观察 5 个交易日；
- 跌破 MA10 降级；
- `-5%` 风险退出；
- 最多 5 只，每只模拟 20%。

### 4. 数据口径检查

结论：通过。

- market timing 和观察池日期使用最新全市场有效覆盖日期；
- 不使用只有少量股票覆盖的缓存最大日期；
- paper trading 账本会清理 partial-date 产生的无效观察记录；
- 未来 1/3/5/10 日收益只在真实后续行情存在时回填，不伪造未来数据。

### 5. 日报接入

结论：通过。

- `scripts/daily_a_share_report.sh` 已运行 `scripts/daily_strategy_observation.py`；
- Word 转换前会追加 `## 策略观察与模拟跟踪`；
- 章节内容来自 `outputs/daily_strategy_observation.md` 和 `outputs/paper_trading_report.md`；
- 不发送额外 Telegram 推送。

### 6. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 报告保留“不构成投资建议”；
- 只写“模型观察 / 模拟跟踪”，不写“推荐买入”。

---

## 2026-06-14 Historical Professional + AKQ 市场择时补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py --market-timing`、全市场等权指数择时、historical professional + AKQ 组合、异常收益审计、自动交易边界。
- 总体结论：已新增市场择时过滤。该模式在 historical professional + AKQ 回测基础上，用全市场等权指数和全市场 5 日收益中位数构造 `risk_on` / `risk_off`，并对比不择时、risk_on 才开仓、risk_off 半仓三种暴露方式。

### 1. 新增参数

```bash
python scripts/backtest_akquant_factors.py --market-timing --cost-bps 10 --max-daily-return 0.3
```

保留参数：

- `--step 5`：调仓间隔，默认每 5 个交易日；
- `--cost-bps 10`：单边交易成本，默认 10 bps；
- `--max-daily-return 0.3`：单票日收益异常阈值，默认 30%；
- `--keep-abnormal`：保留异常收益用于对照；默认剔除。

### 2. 输出文件

新增：

- `outputs/historical_professional_akq_timing_backtest.csv`
- `outputs/historical_professional_akq_timing_backtest.md`
- `outputs/historical_professional_akq_timing_status.json`

CSV 使用 `record_type` 区分：

- `curve`：组合净值曲线；
- `holding_audit`：持仓收益审计；
- `snapshot_label`：历史截面标签明细；
- `market_timing`：市场择时环境。

### 3. 市场择时规则

`risk_on` 条件：

- 全市场等权指数在 MA20 上方；
- MA20 向上；
- 近 5 日全市场中位数收益为正。

对比策略：

- `no_timing`：不择时原始结果；
- `risk_on_only`：risk_on 才开仓，risk_off 空仓；
- `risk_off_half`：risk_on 满仓，risk_off 半仓。

### 4. 当前运行结果

已运行：

```bash
python scripts/backtest_akquant_factors.py --market-timing --cost-bps 10 --max-daily-return 0.3
```

当前状态：

- 回测截面数：`31`；
- 净值曲线行数：`3648`；
- 持仓收益审计行数：`16144`；
- 市场择时记录行数：`212`；
- `risk_on` 天数：`66`；
- `risk_off` 天数：`146`；
- 异常单票日收益数量：`18`。

### 5. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-14 Historical Professional + AKQ 回测补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py --historical-professional-backtest`、历史 professional 标签重算、AKQ 交叉组合、异常收益审计、自动交易边界。
- 总体结论：已新增 historical professional rolling 回测。该模式不再使用当前 `professional_signals.csv` 静态标签套历史，而是在每个历史截面只用当日及之前行情重新计算 professional A/B/C/剔除标签，再与 AKQ 因子分层交叉。

### 1. 新增参数

```bash
python scripts/backtest_akquant_factors.py --historical-professional-backtest --cost-bps 10 --max-daily-return 0.3
```

保留参数：

- `--step 5`：调仓间隔，默认每 5 个交易日；
- `--min-history-days 60`：最少历史交易日，默认 60；
- `--cost-bps 10`：单边交易成本，默认 10 bps；
- `--max-daily-return 0.3`：单票日收益异常阈值，默认 30%；
- `--keep-abnormal`：保留异常收益用于对照；默认剔除。

### 2. 输出文件

新增：

- `outputs/historical_professional_akq_backtest.csv`
- `outputs/historical_professional_akq_backtest.md`
- `outputs/historical_professional_akq_backtest_status.json`

CSV 使用 `record_type` 区分：

- `curve`：组合净值曲线；
- `holding_audit`：每个组合、每天、每只持仓的收益审计；
- `snapshot_label`：历史截面 AKQ 和 historical professional 标签明细。

### 3. 当前运行结果

已运行：

```bash
python scripts/backtest_akquant_factors.py --historical-professional-backtest --cost-bps 10 --max-daily-return 0.3
```

当前状态：

- 回测截面数：`31`；
- 净值曲线行数：`1216`；
- 持仓收益审计行数：`6992`；
- 历史标签明细行数：`159383`；
- 异常单票日收益数量：`9`；
- 调仓日期范围：`2025-10-28 ~ 2026-06-11`。

### 4. 回测组合

- `historical professional A Top10`
- `AKQ-A 且 historical professional A/B`
- `AKQ-A 但 historical professional 剔除`
- `AKQ-A Top20`

### 5. 方法边界

结论：已在报告中说明。

- 每个历史截面只使用该日期及之前行情；
- 不使用当前 `professional_signals.csv` 静态标签；
- historical professional 标签为本地可回放近似口径，使用 RPS、均线、MA20 方向、RSI14、MACD、20/60 日动量、成交额、回撤和波动风险；
- 行业共振和指数市场环境未完整复刻，不能完全等同于正式 professional signal engine；
- 异常单票日收益默认按 `±30%` 阈值剔除；
- 低持仓组合不作为主结论。

### 6. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-14 AKQuant 组合回测异常收益审计补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py --portfolio-backtest`、持仓收益审计、异常收益清洗、自动交易边界。
- 总体结论：AKQuant 组合回测已新增持仓级收益审计，默认剔除单票日收益超过 `±30%` 的异常样本，避免本地行情跳变污染组合绩效。

### 1. 新增参数

```bash
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3
```

可选参数：

- `--max-daily-return 0.3`：单票日收益异常阈值，默认 `30%`；
- `--keep-abnormal`：保留异常收益，用于对照测试；默认不保留。

### 2. 新增输出文件

- `outputs/akquant_portfolio_backtest_audit.csv`
- `outputs/akquant_portfolio_backtest_clean.md`
- `outputs/akquant_portfolio_backtest_clean_status.json`

### 3. 当前异常收益审计结果

已运行：

```bash
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3
```

当前状态：

- 持仓收益审计行数：`6260`；
- 异常单票日收益数量：`6`；
- 默认 `keep_abnormal=false`；
- 典型异常：
  - `688669`，`2026-06-12`，前收 `48.69`，后收 `4841.00`，日收益约 `9842.49%`。

### 4. 清洗效果

- 报告同时展示剔除异常前绩效和剔除异常后绩效；
- 默认清洗口径下，异常单票日收益不参与组合日收益均值；
- 若某组合某期持仓少于 5 只，会标记 `low_holdings`，不作为主结论。

### 5. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-14 AKQuant 可交易组合回测补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py --portfolio-backtest`、AKQ 等权组合净值输出、交易过滤、自动交易边界。
- 总体结论：AKQuant rolling-history 已新增独立可交易组合回测模式。该模式每 5 个交易日重算历史 AKQ 因子截面，选择 Top 10/20 或交叉组合，按等权持有生成本地净值曲线。

### 1. 新增参数

```bash
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10
```

可选参数：

- `--step 5`：调仓间隔，默认每 5 个交易日；
- `--min-history-days 60`：最少历史交易日，默认 60；
- `--cost-bps 10`：单边交易成本，默认 10 bps；
- `--min-amount 50000000`：成交额过滤阈值，默认 5000 万。

### 2. 输出文件

新增：

- `outputs/akquant_portfolio_backtest.csv`
- `outputs/akquant_portfolio_backtest.md`
- `outputs/akquant_portfolio_backtest_status.json`

### 3. 组合范围

当前比较组合：

- `AKQ-A Top10`
- `AKQ-A Top20`
- `AKQ-A 且 professional A/B`
- `professional A Top10`
- `AKQ-A 但 professional 剔除`

### 4. 当前运行结果

已运行：

```bash
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10
```

当前状态：

- 回测截面数：`31`；
- 净值明细行数：`760`；
- 调仓日期范围：`2025-10-28 ~ 2026-06-11`；
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`；
- 输出报告：`outputs/akquant_portfolio_backtest.md`。

### 5. 交易过滤

当前过滤逻辑：

- 基于 `stock_name` / `risk_flags` 近似过滤 ST；
- 过滤当日成交额或 20 日平均成交额低于阈值的样本；
- 过滤 open/high/low/close 明显异常样本；
- 用昨收涨幅和收盘贴近最高价近似过滤涨停无法买入；
- 持仓日缺失收益按 0 处理，用于近似停牌或缺数据场景。

### 6. 重要限制

结论：已在报告中说明。

- AKQ 因子在每个历史截面重新计算，只使用该日期及之前行情；
- professional 标签来自当前 `professional_signals.csv` 静态切片，不能代表历史当日可交易 professional 信号；
- 涨跌停、停牌、真实滑点、冲击成本、盘口成交约束均为简化处理；
- 本地组合回测不等同于 RQAlpha 或真实券商成交回测；
- 不构成投资建议。

### 7. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-14 AKQuant 因子历史滚动回放补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py --rolling-history`、滚动 forward return 输出、无未来函数边界、自动交易边界。
- 总体结论：AKQuant 因子验证已新增历史滚动回放模式。默认最新截面验证仍保留；滚动模式可以在历史截面上重算 AKQ 因子并产生真实 forward return 统计。

### 1. 新增参数

```bash
python scripts/backtest_akquant_factors.py --rolling-history
```

可选参数：

- `--step 5`：滚动截面间隔，默认每 5 个交易日；
- `--min-history-days 60`：最少历史交易日，默认 60。

### 2. 输出文件

新增：

- `outputs/akquant_factor_rolling_forward_return.csv`
- `outputs/akquant_factor_rolling_forward_return.md`
- `outputs/akquant_factor_rolling_status.json`

### 3. 无未来函数检查

结论：通过。

- 每个滚动截面只使用该日期及之前的行情计算 AKQ 因子；
- 未来 1/3/5/10/20 日收益只在截面之后真实存在对应交易日时计算；
- 没有未来行情的数据保留为空；
- 不伪造未来数据；
- 交叉组合中的 professional 标签来自当前 `professional_signals.csv` 静态切片，仅用于观察当前专业标签与历史 AKQ 因子的关系，不等同于历史可交易专业信号。

### 4. 异常收益过滤

为避免未复权价格或缓存异常跳变污染统计，脚本会过滤：

- 未来收益低于 `-95%`；
- 未来收益高于 `500%`。

报告和 CSV 中会记录 `abnormal_return_count`。

### 5. 当前运行结果

已运行：

```bash
python scripts/backtest_akquant_factors.py --rolling-history
```

当前状态：

- 使用截面数：31；
- 明细样本行数：159383；
- 截面日期范围：`2025-10-28 ~ 2026-06-11`；
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`；
- 当前滚动样本中，按 5 日平均收益优先比较，表现最好交叉组合为：
  - `AKQ-A 但 professional 剔除`
  - 5 日平均收益：`5.55%`
  - 5 日胜率：`61.48%`
  - 样本数：270

解释：

- 该结果说明 AKQ 因子与当前 professional 标签之间存在值得复核的分歧样本；
- 由于 professional 标签是当前静态标签，不能把该交叉组合解释成历史真实可交易策略；
- 后续如果要做严格历史专业信号回放，需要按历史截面重算 professional signal engine。

### 6. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-14 AKQuant 因子未来收益验证补充检查

- 检查时间：2026-06-14 CST
- 检查范围：`scripts/backtest_akquant_factors.py`、AKQuant 因子 forward return 输出文件、日报主流程边界、自动交易边界。
- 总体结论：已新增 AKQuant 因子未来收益验证脚本。当前脚本可正常运行并生成报告；由于当前因子分是最新截面，行情缓存中没有各股票信号日之后的未来交易日，因此报告明确显示暂无可验证未来样本，没有伪造结果。

### 1. 新增脚本

新增：

- `scripts/backtest_akquant_factors.py`

输入：

- `outputs/akquant_factor_scores.csv`
- `outputs/full_market_recent_price_cache.csv`
- `outputs/professional_signals.csv`

输出：

- `outputs/akquant_factor_forward_return.csv`
- `outputs/akquant_factor_forward_return.md`
- `outputs/akquant_factor_forward_return_status.json`

### 2. 统计范围

按 AKQ 分层统计：

- `AKQ-A`
- `AKQ-B`
- `AKQ-C`
- `AKQ-R`

统计指标：

- 未来 1/3/5/10/20 日收益；
- 胜率；
- 平均收益；
- 中位数；
- 最大亏损；
- 样本数。

交叉组合：

- `AKQ-A 且 professional A/B`
- `AKQ-A 但 professional 剔除`
- `professional A 但 AKQ 非 A`

### 3. 当前运行结果

已运行：

```bash
python scripts/backtest_akquant_factors.py
```

当前状态：

- `factor_rows=5184`
- `detail_rows=5184`
- `summary_rows=35`
- 因子信号日期范围：`2026-04-29 ~ 2026-06-12`
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`
- `has_any_future_sample=false`

解释：

- `outputs/akquant_factor_scores.csv` 是每只股票当前最新截面；
- 对每只股票而言，行情缓存中尚不存在其信号日之后的未来交易日；
- 因此当前不能计算真实 forward return；
- 脚本已在报告中明确说明，不伪造未来数据。

### 4. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接入 `scripts/daily_a_share_report.sh`；
- 报告保留“不构成投资建议”。

---

## 2026-06-13 AKQuant 独立因子研究层补充检查

- 检查时间：2026-06-13 CST
- 检查范围：`scripts/akquant_env_check.py`、`scripts/akquant_factor_adapter.py`、`scripts/run_akquant_factor_research.sh`、AKQuant 独立输出文件和自动交易边界。
- 总体结论：AKQuant 已作为独立因子研究层接入。第一版只读本地 CSV，不接日报主流程，不替代专业信号引擎，不修改 cron。

### 1. 环境检查

新增：

- `scripts/akquant_env_check.py`

当前检查结果：

- `repos/akquant` 存在；
- 当前项目 `.venv` 未安装 `akquant`；
- `repos/akquant/.venv/bin/python` 可 import `akquant==0.2.41`；
- 环境报告：
  - `outputs/akquant_env_status.json`
  - `outputs/akquant_env_report.md`

### 2. 因子研究适配器

新增：

- `scripts/akquant_factor_adapter.py`

输入：

- `outputs/full_market_recent_price_cache.csv`
- `outputs/professional_signals.csv`
- `outputs/final_watchlist.csv`，如果存在

因子：

- 20 日动量；
- 60 日动量；
- RPS20；
- RPS60；
- 20 日波动率；
- 20 日回撤；
- 成交额流动性；
- 均线趋势；
- 风险扣分。

输出：

- `outputs/akquant_factor_scores.csv`
- `outputs/akquant_factor_report.md`
- `outputs/akquant_factor_status.json`

### 3. 当前运行结果

已运行：

```bash
scripts/run_akquant_factor_research.sh
```

结果：

- 成功计算 5184 只股票；
- 当前因子截面日期：`2026-06-11`；
- `AKQ-A`：62；
- `AKQ-B`：496；
- `AKQ-C`：478；
- `AKQ-R`：4148；
- AKQ-A 与专业 A 级重合数量：2；
- AKQ-A/B 与专业 A/B 重合数量：122。

### 4. 边界检查

结论：通过。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不修改自动更新 cron；
- 不接入 `scripts/daily_a_share_report.sh`；
- 不替代 `scripts/professional_signal_engine.py`；
- 报告保留“不构成投资建议”。

---

## 2026-06-13 收盘后自动尝试流水线补充检查

- 检查时间：2026-06-13 CST
- 检查范围：`scripts/after_close_auto_pipeline.sh`、`scripts/update_market_daily_fast.py --only-missing-target-date`、收盘后 crontab 安装/卸载脚本、自动交易边界。
- 总体结论：已新增收盘后自动多时段尝试能力。baostock 仍作为稳健源，但会在后台按目标日期补缺，数据源未更新或目标日覆盖不足时自动退出，不会生成伪完整日报。

### 1. 目标日期补缺模式

`scripts/update_market_daily_fast.py` 新增：

```bash
--only-missing-target-date
```

行为：

- 必须配合 `--target-date YYYY-MM-DD`；
- 只补目标日期缺失的股票；
- 断点续传只跳过已经成功更新到目标日期的股票；
- 查询窗口里返回的其他日期不会被计入目标日补缺；
- 主缓存仍按 `stock_code + date` 合并去重，新数据覆盖旧数据；
- 不清空 `outputs/full_market_recent_price_cache.csv`。

### 2. 收盘后自动流水线

新增：

- `scripts/after_close_auto_pipeline.sh`

流程：

1. 自动激活 `.venv`；
2. baostock 单股探测目标交易日；
3. 数据源未返回目标日时写日志退出；
4. 目标日可用时只补缺失目标日股票；
5. 运行 `scripts/check_data_freshness.py`；
6. 目标日覆盖达到 4500 或当前股票池 85% 以上才生成日报；
7. RQAlpha / 本地组合回测失败不影响主流程；
8. 已配置 Telegram 时发送“观察池/研究报告已生成”通知，未配置则跳过。

状态文件：

- `outputs/after_close_auto_status.json`

该文件用于防止同一目标日期在多个 cron 时段重复生成报告。若需要强制重跑，可传入 `--force`。

### 3. 多时段 crontab

新增：

- `scripts/install_after_close_cron.sh`
- `scripts/uninstall_after_close_cron.sh`

安装脚本写入以下时间：

- 15:40
- 16:30
- 17:30
- 18:30
- 20:00

标记块：

```text
A_SHARE_AFTER_CLOSE_START
A_SHARE_AFTER_CLOSE_END
```

脚本会保留用户其他 crontab。

### 4. 当前验证

已运行限制规模测试：

```bash
AFTER_CLOSE_UPDATE_LIMIT=1 scripts/after_close_auto_pipeline.sh --target-date 2026-06-12 --force
```

结果：

- baostock 探测最大日期：`2026-06-12`；
- 目标日期可返回；
- 仅补 1 只缺失股票；
- 数据新鲜度检查正常生成；
- 目标日覆盖：109；
- 有效覆盖阈值：4406；
- 按预期停止，未生成日报。

### 5. 自动交易边界

结论：不涉及自动交易。

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不构成投资建议。

---

## 2026-06-13 Eastmoney Direct 极速源补充检查

- 检查时间：2026-06-13 CST
- 检查范围：`scripts/update_market_daily_fast.py` 的 Eastmoney direct 源、AkShare 源、baostock fallback、快照日期处理和输出报告。
- 总体结论：日常极速更新已新增 Eastmoney direct 快速源，当前自动优先级为 Eastmoney direct → AkShare → baostock。当前本机 Eastmoney direct 请求返回 `RemoteDisconnected`，脚本已清楚写入报告；在 `--no-fallback` 下不会进入 baostock。

### 1. Eastmoney direct 快速源

新增输出：

- `outputs/eastmoney_direct_snapshot_status.json`
- `outputs/eastmoney_direct_snapshot_report.md`

实现要点：

- 使用 `requests` 直连东方财富 push2 clist API；
- 不依赖 AkShare；
- 请求时禁用系统代理；
- 设置 `Session.trust_env=False`；
- 传入 `proxies={"http": None, "https": None}`；
- 支持分页；
- 尝试多个 host；
- 字段映射到 `full_market_recent_price_cache.csv` 兼容结构。

### 2. 日期安全

结论：通过。

- 有 `--target-date` 时，报告明确说明这是按用户目标日期标记，适合收盘后人工确认；
- 没有 `--target-date` 时，只有工作日 15:30 后才可使用当天作为 `close_snapshot_candidate`；
- 周末或非交易时段优先使用 baostock probe 判断；
- 无法确认日期时不写入主缓存；
- 盘中快照不会伪装成正式收盘日线。

### 3. fallback 规则

当前规则：

- `--source auto`：Eastmoney direct → AkShare → baostock；
- `--source eastmoney`：只运行 Eastmoney direct；失败后只有未传 `--no-fallback` 才 fallback 到 baostock；
- `--source akshare`：只测试 AkShare，失败不自动 fallback；
- `--source baostock`：只跑 baostock；
- `--no-fallback`：所有快速源失败后都不得 fallback 到 baostock。

### 4. 当前本机验证

已验证：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source eastmoney --target-date 2026-06-12 --no-proxy --no-fallback --days 3 --resume
```

结果：

- Eastmoney direct 四个 host 均返回 `RemoteDisconnected`；
- 已生成 `outputs/eastmoney_direct_snapshot_report.md`；
- 未进入 baostock fallback。

已验证 auto 安全 fallback：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source auto --target-date 2026-06-12 --no-proxy --days 3 --resume --limit 1 --akshare-timeout 5
```

结果：

- Eastmoney direct 失败；
- AkShare 超时；
- baostock fallback 成功；
- 测试带 `--limit 1`，没有触发全市场慢跑。

### 5. 自动交易边界

结论：不涉及自动交易。

当前新增与修改仍满足：

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不清空主缓存；
- 不伪造行情日期；
- 不构成投资建议。

---

## 2026-06-13 AkShare 快照极速更新补充检查

- 检查时间：2026-06-13 CST
- 检查范围：`scripts/update_market_daily_fast.py` 的 `--source auto/akshare/baostock`、AkShare 快照报告、fallback 逻辑、日常流水线入口。
- 总体结论：日常极速更新已从“baostock 逐只增量为主”升级为“AkShare / 东方财富全市场快照优先，baostock 兜底”。当前本机 AkShare 请求受代理连接影响失败时，会写明原因并 fallback，不会伪造行情日期。

### 1. 数据源优先级

当前 `scripts/update_market_daily_fast.py` 支持：

- `--source auto`：默认，先 AkShare，失败或日期不满足再 fallback 到 baostock；
- `--source akshare`：优先 AkShare 快照，并生成 AkShare 快照报告；
- `--source baostock`：保留原逐只股票 baostock 增量逻辑。

AkShare 用于日常最新快照快速更新；baostock 用于 AkShare 失败兜底和历史补齐；`scripts/update_full_market_baostock.py` 仍用于全量历史重建。

### 2. AkShare 日期与快照安全

结论：通过。

- 脚本不会使用系统日期硬填行情日期；
- 优先读取 AkShare 返回字段中的日期；
- 如果 AkShare 快照未提供交易日期，会使用 baostock 探测最大日期谨慎推断，并写入报告；
- 如果快照为盘中数据，报告标记 `intraday_snapshot`，不得当作正式收盘日线；
- 如果 15:30 后且覆盖全市场，可标记 `close_snapshot_candidate`，但仍说明来源是东方财富快照。

### 3. 新增输出

新增输出文件：

- `outputs/akshare_latest_snapshot_status.json`
- `outputs/akshare_latest_snapshot_report.md`

报告包含：

- AkShare 是否可 import；
- 使用的 AkShare 函数；
- 拉取股票数量；
- 字段映射；
- 数据日期判断；
- 是否认为可用于日常缓存更新；
- 是否存在明显异常价格；
- 是否 fallback 到 baostock；
- 失败原因。

### 4. 当前本机验证

已运行安全参数验证：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source akshare --days 3 --resume --limit 1 --akshare-timeout 10
```

结果：

- AkShare 可 import，但东方财富快照请求遇到代理连接失败；
- `outputs/akshare_latest_snapshot_report.md` 已记录 `ProxyError`；
- 脚本 fallback 到 baostock；
- 测试时使用 `--limit 1`，只补 1 只股票，避免全市场慢跑；
- 主缓存仍是合并写入，没有清空旧历史。

### 5. 自动交易边界

结论：不涉及自动交易。

当前新增与修改仍满足：

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不清空 `outputs/full_market_recent_price_cache.csv`；
- 不伪造行情日期；
- AkShare 失败会写报告并 fallback。

---

## 2026-06-13 极速日常更新与自动流水线补充检查

- 检查时间：2026-06-13 CST
- 检查范围：极速日常增量更新器、数据新鲜度覆盖判定、一键日常流水线、cron 安装/卸载脚本、自动交易边界。
- 总体结论：项目已新增日常轻量维护路径。日常默认只补最近 3 天行情并合并旧缓存，不再需要每天重建 320 天历史缓存；旧历史仍保留，因此不会影响 MA60、RPS120、缠论结构、专业信号、未来收益验证和本地组合回测。

### 1. 极速日常增量更新器

新增脚本：

- `scripts/update_market_daily_fast.py`

关键行为：

- 默认参数为 `--days 3`；
- 支持 `--target-date`、`--resume`、`--retry-failed`、`--limit`、`--sleep`；
- 优先从 `outputs/full_market_recent_price_cache.csv` 识别股票池；
- `data/stock_basic_cache.csv` 或 `outputs/stock_basic_cache.csv` 只作为辅助，不存在不会失败；
- 使用 baostock 未复权价格，`adjustflag=3`；
- 先探测 baostock 最大可用日期；
- 若 baostock 最大日期不晚于本地最新有效全市场日期，且未指定 `--target-date`，则跳过全市场请求；
- 增量数据与旧缓存合并，按 `stock_code + date` 去重，新数据覆盖旧数据；
- 保留至少最近 220 个交易日或最近 320 个自然日；
- 不清空旧缓存，不会把主缓存覆盖成只有最近 3 天。

输出文件：

- `outputs/daily_fast_update_status.json`
- `outputs/daily_fast_update_report.md`
- `outputs/daily_fast_update_failed.csv`
- `outputs/baostock_latest_probe.json`
- `outputs/baostock_latest_probe.md`

### 2. 最新有效日期判定

结论：已收紧独立全市场缓存的有效覆盖标准。

当前标准：

- 覆盖股票数 `>= 4500`；或
- 覆盖股票数 `>= 当前股票池数量的 85%`。

因此，如果某日期只有几十只或几百只股票更新，该日期只会作为“缓存最大日期”出现，不会被判定为“最新有效全市场日期”。

### 3. 数据新鲜度检查

修改脚本：

- `scripts/check_data_freshness.py`

当前输出会明确区分：

- 缓存最大日期；
- 缓存最大日期覆盖股票数；
- 缓存最新有效全市场日期；
- 缓存最新有效日期覆盖股票数；
- Sequoia-X 数据库最新有效日期；
- Sequoia-X 数据库全库最大日期；
- 独立缓存最近 10 个日期覆盖股票数量；
- Sequoia-X 数据库最近 10 个日期覆盖股票数量。

输出文件仍为：

- `outputs/data_freshness.md`
- `outputs/data_freshness.json`

### 4. 一键日常流水线

新增脚本：

- `scripts/auto_daily_a_share_pipeline.sh`

执行步骤：

1. 激活 `.venv`；
2. 运行 `python scripts/update_market_daily_fast.py --days 3 --resume`；
3. 运行 `python scripts/check_data_freshness.py`；
4. 运行 `SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh`；
5. 运行 `scripts/run_rqalpha_backtest_pipeline.sh`。

日志：

- `logs/auto_daily_a_share_YYYY-MM-DD.log`

RQAlpha / 本地组合回测失败不会中断完整日报生成，只写入日志和报告。

### 5. crontab 管理脚本

新增脚本：

- `scripts/install_daily_cron.sh`
- `scripts/uninstall_daily_cron.sh`

默认定时：

- 每天 20:00。

cron 命令：

```text
/bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/auto_daily_a_share_pipeline.sh
```

安装脚本会保留用户已有 crontab，并用以下标记管理任务块：

- `A_SHARE_DAILY_PIPELINE_START`
- `A_SHARE_DAILY_PIPELINE_END`

本次只新增脚本，没有自动安装 crontab。

### 6. 自动交易边界

结论：不涉及自动交易。

当前新增与修改仍满足：

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不伪造最新交易日；
- 不把少量覆盖日期判定为全市场有效日期；
- 报告保留“不构成投资建议、不做自动交易、不做实盘下单”。

---

## 2026-06-13 RQAlpha bundle 诊断与本地替代验证补充检查

- 检查时间：2026-06-13 CST
- 检查范围：RQAlpha bundle 路径、代理与下载命令诊断、本地 CSV 简化组合回测、pipeline、日报弱依赖边界。
- 总体结论：当前 RQAlpha 环境和 adapter 可用，但本地 bundle 仍不可用，因此仍未实际运行 RQAlpha 回测；项目已新增本地 CSV 简化组合回测作为临时替代验证，并明确标注“不是 RQAlpha 回测、不构成投资建议、不做自动交易”。

### 1. Bundle 路径检查

结论：bundle 仍不可用。

已检查路径：

- `~/.rqalpha/bundle`
- `/Users/chenliangyuan/.rqalpha/bundle`
- `data/rqalpha_bundle`
- 环境变量 `RQALPHA_BUNDLE_PATH`

当前没有发现可用 RQAlpha bundle，因此 `scripts/rqalpha_signal_backtest_adapter.py` 仍只生成策略、配置和状态报告，不实际运行 RQAlpha 回测。

### 2. bundle 获取命令诊断

结论：已增强诊断，但本机尚未成功取得可用 bundle。

当前 `scripts/rqalpha_env_setup.py` 会尝试并记录：

- `python -m rqalpha update-bundle`
- `rqalpha update-bundle`
- `python -m rqalpha download-bundle`
- `rqalpha download-bundle`

同时检查代理端口：

- `127.0.0.1:7897`
- `127.0.0.1:7890`

输出文件：

- `outputs/rqalpha_env_setup_status.json`
- `outputs/rqalpha_env_setup_report.md`

诊断报告会记录每次尝试的命令、返回码、stdout 前 1000 字、stderr 前 1000 字和失败分类。当前失败类别主要为：

- 缺少 `rqdatac` 时归类为“数据源不可访问”；
- 官方月度包下载在限定 timeout 内未完成时归类为“网络失败”；
- 不支持的命令会归类为“RQAlpha 版本不支持该命令”。

### 3. 本地 CSV 简化组合回测

结论：已生成，作为 bundle 不可用时的临时研究验证。

新增脚本：

- `scripts/local_signal_portfolio_backtest.py`

输出文件：

- `outputs/local_signal_portfolio_backtest.csv`
- `outputs/local_signal_portfolio_backtest.md`
- `outputs/local_signal_portfolio_backtest_status.json`

边界说明：

- 这是本地 CSV 简化组合回测，不是 RQAlpha 回测；
- 不把 pandas/CSV forward return 伪装成 RQAlpha 回测；
- 不构成投资建议；
- 不做自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库。

### 4. Pipeline 与日报状态

结论：通过。

- `scripts/run_rqalpha_backtest_pipeline.sh` 现在会先运行 RQAlpha 环境检测，再运行 RQAlpha adapter；如果 RQAlpha 没有实际运行成功，则自动生成本地 CSV 简化组合回测。
- `scripts/daily_a_share_report.sh` 保持弱依赖：RQAlpha 失败不会中断日报。
- 如果 `outputs/local_signal_portfolio_backtest.md` 存在，日报可追加 `## 本地信号组合简化回测`，并明确说明这不是 RQAlpha 回测。

### 5. 自动交易边界

结论：不涉及自动交易。

当前新增与修改仍满足：

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接 Telegram 额外推送；
- 不伪造 RQAlpha 回测结果。

---

## 2026-06-12 RQAlpha 增强后补充检查

- 检查时间：2026-06-12 22:57 CST
- 检查范围：RQAlpha 环境检测、adapter、pipeline、日报弱接入、输出报告和自动交易边界。
- 总体结论：项目主行情源仍为 `outputs/full_market_recent_price_cache.csv`，价格口径仍为未复权；RQAlpha 已完成独立适配增强和日报弱接入，但由于本地 bundle 仍不可用，当前没有实际运行 RQAlpha 回测，也没有伪造回测结果。

### 1. RQAlpha 环境状态

结论：RQAlpha 可用，但 bundle 不可用。

证据：

- `outputs/rqalpha_env_setup_report.md` 显示 `rqalpha==6.1.5` 可 import。
- `python -m rqalpha --help` 可运行。
- `rqalpha --help` 可运行。
- 默认 bundle 路径 `/Users/chenliangyuan/.rqalpha/bundle` 不存在或不可用。
- 环境变量 `RQALPHA_BUNDLE_PATH` 未设置。

### 2. update-bundle 自动尝试

结论：已按无代理、7897、7890 三种方式尝试，但未成功生成可用 bundle。

三次尝试均输出：

```text
rqdatac is required to update bundle. you can visit https://www.ricequant.com/welcome/rqdata to get rqdatac, or use "rqalpha download-bundle" to download monthly updated bundle.
```

注意：当前 RQAlpha 在该失败路径下 returncode 为 0，但 bundle 没有生成。因此本项目以“bundle 是否真正可用”为最终成功标准，不把 returncode=0 伪装成 update-bundle 成功。

### 3. RQAlpha adapter 状态

结论：适配层可生成策略、配置、状态和报告；缺 bundle 时不会实际回测。

已生成：

- `outputs/rqalpha_signal_strategy.py`
- `outputs/rqalpha_backtest_config.yml`
- `outputs/rqalpha_backtest_status.json`
- `outputs/rqalpha_backtest_report.md`

当前未生成：

- `outputs/rqalpha_backtest_result.csv`
- `outputs/rqalpha_backtest_summary.json`
- `outputs/rqalpha_backtest_result.pkl`

这符合预期：bundle 未配置时不运行 RQAlpha 回测，不伪造结果。

### 4. 日报弱接入状态

结论：通过。

已用以下命令验证：

```bash
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

结果：

- 成功生成 `outputs/a_share_daily_report_2026-06-12.md`
- 成功生成 `outputs/a_share_daily_report_2026-06-12.docx`
- 日报包含 `## RQAlpha 信号组合回测` 章节。
- RQAlpha bundle 缺失没有中断日报。
- Telegram 已通过 `SKIP_TELEGRAM=1` 跳过。

### 5. 当前主行情源和缓存状态

结论：通过。

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前价格口径仍是：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- 当前缓存统计：
  - 行数：`1086924`
  - 股票数：`5175`
  - 日期范围：`2025-07-28 ~ 2026-06-11`
  - 最新日覆盖股票数：`5160`

### 6. 自动交易边界

结论：不涉及自动交易。

当前新增脚本和日报接入均只做本地研究回测状态：

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接入自动交易；
- 不做实盘下单；
- 不调用真实账户；
- 不接 Telegram 额外推送；
- 不把 pandas forward return 伪装成 RQAlpha 回测；
- 不伪造 RQAlpha 回测结果。

### 7. 历史健康检查说明

下方 `2026-06-11 12:53` 的健康检查内容保留为历史记录。其中关于 `scripts/update_market_data_safe.py` 仍使用旧复权口径和可能写库的风险，已在后续版本通过“废弃保护”处理；当前命令行运行该旧脚本会提示改用 `scripts/update_full_market_baostock.py --resume`，不会写入 Sequoia-X 数据库。

- 检查时间：2026-06-11 12:53:01 CST
- 检查范围：只读检查脚本、输出文件、行情缓存、Markdown 报告和 Word 报告文本；未修改业务代码。
- 总体结论：当前项目主流程处于“缓存行情增强报告”状态。主行情源为 `outputs/full_market_recent_price_cache.csv`，价格口径为未复权，最新可用的完整日线缓存为 2026-06-10。Sequoia-X SQLite 数据库仍未完整更新，但当前技术因子、缠论结构、缓存扫描和 final_watchlist 已优先使用全市场缓存。

## 1. 当前主行情源

结论：通过。

当前主行情源是 `outputs/full_market_recent_price_cache.csv`。

证据：

- `outputs/data_freshness.json` 中 `price_data_mode=cache_full_market_fresh`。
- `outputs/data_freshness.json` 中 `recommended_price_source=full_market_recent_price_cache.csv`。
- `scripts/daily_a_share_report.sh` 在数据新鲜度检查后读取推荐源，并在缓存新鲜时生成“缓存行情增强报告”。
- `scripts/enhanced_technical_factors.py` 和 `scripts/chan_structure_analyzer.py` 均定义 `FULL_MARKET_CACHE = outputs/full_market_recent_price_cache.csv`，且当缓存日期新于数据库日期时优先使用缓存。
- `scripts/cache_based_candidate_scanner.py` 直接读取 `outputs/full_market_recent_price_cache.csv`。

当前缓存实测：

- 行数：598854
- 股票数：5175
- 最新缓存日期：2026-06-10
- 最新日期覆盖股票数：5162

## 2. 价格口径

结论：通过。

当前全市场缓存价格口径为未复权。

证据：

- `outputs/full_market_recent_price_cache.csv` 的 `adjust_flag` 全部为 `unadjusted`，共 598854 行。
- `outputs/price_cache_validation.json` 中 `is_valid=true`，`critical_issue_count=0`。
- `scripts/update_full_market_baostock.py` 使用 `BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"`，并写入 `adjust_flag=unadjusted`。
- `outputs/full_market_update_log.md` 明确记录 baostock `adjustflag=3`（未复权）。

注意项：

- `scripts/update_market_data_safe.py` 仍使用 `adjustflag="1"`，这是候选池降级更新旧脚本，不是当前主行情源脚本。该脚本还可能使用 `INSERT OR REPLACE` 写入 `stock_daily`。建议后续修复或标记废弃，避免未来误用旧口径。

## 3. Latest Date 是否为最新可用交易日

结论：有条件通过。

当前全市场缓存最新有效日期为 2026-06-10。检查时点为 2026-06-11 12:53 CST，A 股 2026-06-11 当日尚未形成完整收盘日线，因此对当前日报流程而言，2026-06-10 可视为最新可用的完整交易日缓存。

证据：

- `outputs/full_market_recent_price_cache.csv` 最新日期：2026-06-10。
- 最新日期覆盖股票数：5162。
- `outputs/data_freshness.json` 中 `full_market_cache.latest_trade_date=2026-06-10`，`is_fresh=true`。
- `outputs/data_freshness.json` 中 `full_market_cache.stale_days=1`。
- Sequoia-X SQLite 数据库最大日期为 2026-06-09，但该日仅覆盖 42 只股票；数据库按覆盖率判断的最新完整有效交易日仍为 2026-01-23。

解释：

- 如果在 2026-06-11 收盘后重新生成正式日报，则应先更新全市场缓存到 2026-06-11。
- 在 2026-06-11 盘中或收盘日线尚未落库前，2026-06-10 是合理的最新完整日线日期。

## 4. Word 报告旧数据提示残留

结论：通过。

检查了 `outputs/a_share_daily_report_2026-06-11.docx` 的文本内容，未发现以下旧数据提示残留：

- `数据过期警告`
- `不适合用于今日复盘`
- `旧行情数据`
- `不能作为今日复盘`
- `基于旧行情`
- `数据新鲜度警告`

Word 报告中仍出现 `2026-01-23`，但语义是说明 Sequoia-X 数据库未完整更新，不是把当前报告判定为旧行情报告；报告同时明确行情来源为 `full_market_recent_price_cache.csv`。

另有一个非阻塞文案风险：

- `outputs/a_share_daily_report_2026-06-11.md` 中风险段落写到“未复权价格，与各大行情软件的复权价格可能存在偏差”。当前未复权口径本身是正确的，但这句容易让读者误解为行情软件默认复权口径。建议后续改成“与用户自行选择的复权口径可能存在差异”。

## 5. final_watchlist 是否已生成

结论：通过。

`outputs/final_watchlist.csv` 和 `outputs/final_watchlist.md` 已生成。

实测：

- `outputs/final_watchlist.csv` 大小：330K
- 行数：648
- 分层统计：
  - `core_watchlist`：12
  - `secondary_watchlist`：137
  - `backup_watchlist`：31
  - `excluded_pool`：468

## 6. cache_based_candidates 是否已生成

结论：通过。

`outputs/cache_based_candidates.csv` 和 `outputs/cache_based_candidates.md` 已生成。

实测：

- `outputs/cache_based_candidates.csv` 大小：257K
- 行数：648
- 来源：`scripts/cache_based_candidate_scanner.py` 基于 `outputs/full_market_recent_price_cache.csv` 扫描。

## 7. 是否仍有脚本错误使用 Sequoia-X 旧数据库作为主行情源

结论：主流程未发现错误使用；存在一个旧脚本风险点。

未发现当前日报主流程把 Sequoia-X 旧数据库错误当作主行情源使用。当前设计是：

- `scripts/run_sequoia_safe.py` 仍读取 Sequoia-X SQLite，用于 Sequoia-X 原生策略信号，这是预期行为，不是主行情源。
- `scripts/check_data_freshness.py` 同时检查数据库和全市场缓存，并在缓存新鲜时推荐 `full_market_recent_price_cache.csv`。
- `scripts/enhanced_technical_factors.py` 和 `scripts/chan_structure_analyzer.py` 会检测缓存；缓存比数据库新时优先使用缓存。
- 当前 `outputs/technical_factor_scores.csv` 中 `price_data_source=full_market_recent_price_cache`。
- 当前 `outputs/chan_structure_scores.csv` 中 `price_data_source=full_market_recent_price_cache`。
- `scripts/cache_based_candidate_scanner.py` 直接使用全市场缓存。

风险点：

- `scripts/update_market_data_safe.py` 是旧的候选池安全更新脚本，仍使用 baostock `adjustflag="1"`，并可能把候选股行情写入 Sequoia-X `stock_daily`。它不是当前主流程的主行情源，但如果未来被误当作行情更新主脚本，会引入口径不一致和数据库污染风险。

## 8. 当前是否涉及自动交易

结论：不涉及。

当前项目仍是研究报告、量化观察池、Word 报告和 Telegram 推送，不做自动交易、不做实盘下单、不连接券商交易接口。

证据：

- `docs/PROJECT_CONTEXT.md` 明确硬性边界：只做研究报告和观察池，不做自动交易、不做实盘下单、不连接券商接口。
- `docs/CHANGELOG.md` 当前总状态明确：不做自动交易、不做实盘下单、不接券商交易接口。
- `scripts/daily_a_share_report.sh` 只运行选股、技术分析、报告生成、Word 转换和 Telegram 文件推送。
- `scripts/cache_based_candidate_scanner.py`、`scripts/enhanced_technical_factors.py`、`scripts/chan_structure_analyzer.py` 均声明只用于研究复盘或观察池。

## 总体风险清单

1. 低风险：Sequoia-X SQLite 数据库仍未完整更新，数据库最新完整覆盖交易日是 2026-01-23；但当前主行情源已经切到全市场缓存。
2. 中风险：`scripts/update_market_data_safe.py` 仍使用旧复权口径 `adjustflag="1"`，且可写数据库；建议后续改为未复权或移出主流程说明。
3. 低风险：报告风险段落中关于“未复权价格”和“行情软件复权价格”的表述不够严谨，建议下次文案修正。
4. 条件风险：若在 2026-06-11 收盘后生成正式日报，需要先把 `outputs/full_market_recent_price_cache.csv` 更新到 2026-06-11。

## 结论

当前项目健康状态：可用。

当前日报主流程已经使用 `outputs/full_market_recent_price_cache.csv` 作为主行情源，价格口径为未复权，观察池文件已生成，Word 报告没有旧数据警告残留，不涉及自动交易。需要重点防范的是旧的 `scripts/update_market_data_safe.py` 被误用，以及收盘后未及时更新当日全市场缓存。
