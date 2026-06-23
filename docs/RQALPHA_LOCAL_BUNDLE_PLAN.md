# RQAlpha 本地 Bundle 转换方案说明

本文档说明：如果 RQAlpha 官方 `update-bundle` 或 `download-bundle` 长期不可用，未来如何评估把 `outputs/full_market_recent_price_cache.csv` 转换为 RQAlpha 可用本地 bundle。

当前结论：第一版暂不实现本地 bundle 转换，不能把普通 CSV 直接伪装成完整 RQAlpha bundle。

## 2026-06-13 补充：bundle 诊断与临时替代验证

当前已新增 `scripts/rqalpha_env_setup.py` 的详细 bundle 诊断逻辑：

- 检查 `~/.rqalpha/bundle`；
- 检查 `/Users/chenliangyuan/.rqalpha/bundle`；
- 检查项目内 `data/rqalpha_bundle`；
- 检查环境变量 `RQALPHA_BUNDLE_PATH`；
- 检查 `127.0.0.1:7897` 与 `127.0.0.1:7890` 代理端口；
- 尝试 `python -m rqalpha update-bundle`、`rqalpha update-bundle`、`python -m rqalpha download-bundle`、`rqalpha download-bundle`；
- 将每次尝试的命令、返回码、stdout 前 1000 字、stderr 前 1000 字和失败分类写入 `outputs/rqalpha_env_setup_status.json` 与 `outputs/rqalpha_env_setup_report.md`。

如果 RQAlpha 官方 bundle 暂不可用，当前新增 `scripts/local_signal_portfolio_backtest.py` 作为临时替代验证。它只读取 `outputs/professional_signals.csv` 和 `outputs/full_market_recent_price_cache.csv`，生成等权组合的本地 CSV 简化回测报告。

重要边界：

- `scripts/local_signal_portfolio_backtest.py` 不是 RQAlpha 回测；
- 它不会生成或伪装 RQAlpha bundle；
- 它不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库；
- 它不接入自动交易，不做实盘下单，不调用真实账户；
- 它只用于在官方 bundle 暂不可用时做研究性、简化的组合验证；
- 报告必须明确“不构成投资建议”。

## 一、为什么不能直接使用普通 CSV

`outputs/full_market_recent_price_cache.csv` 是本项目的全市场未复权日线缓存，适合专业信号、技术指标、RPS 和观察池计算。

RQAlpha 的 bundle 不是单一 CSV 文件，而是一组带结构约束的数据文件和元数据。RQAlpha 回测需要在数据源层同时回答以下问题：

- 某个 order_book_id 是否存在；
- 某个日期是否是交易日；
- 某只股票当日是否停牌；
- 日线字段是否完整；
- 涨跌停价格是多少；
- 复权因子、分红拆股等公司行为如何处理；
- benchmark 指数是否可用；
- instrument 元数据是否能和行情一致。

因此，不能把 `full_market_recent_price_cache.csv` 改名或简单拆分后当成完整 RQAlpha bundle 使用。这样会造成虚假回测、错误撮合或未来函数风险。

## 二、未来本地 bundle 需要处理的数据层

### 1. 日线行情格式

需要把当前 CSV 转为 RQAlpha 期望的日线存储结构，并确认字段语义：

- open
- high
- low
- close
- volume
- total_turnover / amount
- prev_close
- limit_up
- limit_down

当前缓存包含 `open/high/low/close/volume/amount`，但不包含完整的 `prev_close`、`limit_up`、`limit_down`。这些字段不能随意伪造。

### 2. instrument 元数据

RQAlpha 需要证券基础信息，例如：

- order_book_id
- symbol
- listed_date
- de_listed_date
- exchange
- instrument type
- round_lot

当前项目有 `data/stock_basic_cache.csv`，但它不是完整的 RQAlpha instruments 元数据，需要单独补齐和校验。

### 3. 交易日历

需要生成 A 股交易日历，并保证：

- 全市场日线日期与交易日历一致；
- 节假日、临时休市处理正确；
- 回测 start_date/end_date 能被 RQAlpha 正确识别。

不能只用 CSV 中出现过的日期简单当作完整交易日历，因为不同股票可能有停牌、上市、退市差异。

### 4. 复权因子

当前主行情源是 baostock 未复权价格，`adjustflag=3`。

RQAlpha 的严肃回测通常还需要公司行为和复权因子，以处理分红、送转、拆股等情况。若继续使用未复权口径，必须在报告中明确说明，并确认订单数量、收益曲线和 benchmark 口径一致。

### 5. 停牌和涨跌停

RQAlpha 策略撮合会用到是否可交易、成交量、涨跌停等信息。

当前缓存可以用成交量和成交额粗略判断停牌，但不能完整替代官方停牌日历。涨跌停价格也需要按交易规则和特殊股票状态计算或接入可靠数据源。

### 6. benchmark

当前适配器使用 `000300.XSHG` 作为 benchmark。

本地 bundle 需要同时提供沪深 300 或其他 benchmark 指数的日线数据，并保证日期、收盘价、收益率口径和股票行情一致。

### 7. 数据一致性验证

本地 bundle 生成后必须做独立校验：

- 每个 instrument 是否有对应行情；
- 每个交易日是否有合理全市场覆盖；
- OHLC 是否满足 high >= low、价格为正；
- volume/amount 是否非负；
- benchmark 日期是否覆盖回测区间；
- 复权或未复权口径是否在报告中明确；
- RQAlpha 策略是否能在小股票池上稳定运行。

## 三、推荐的未来实现路径

1. 先保持官方 RQAlpha bundle 优先。
2. 若官方 bundle 不可用，再单独新增 `scripts/build_rqalpha_local_bundle.py`，不要混入日报主流程。
3. 先生成最小只读实验 bundle，并只用于小股票池历史回测验证。
4. 对本地 bundle 运行校验脚本，输出独立报告。
5. 只有在字段、交易日历、停牌、涨跌停、benchmark 全部可解释后，才允许 adapter 使用该 bundle。

## 四、边界声明

- 当前版本不实现本地 bundle 转换。
- 当前版本不把 pandas forward return 伪装成 RQAlpha 回测。
- 当前版本不把普通 CSV 伪装成完整 RQAlpha bundle。
- 当前版本不修改 Sequoia-X 核心代码。
- 当前版本不写入 Sequoia-X SQLite 数据库。
- 当前版本不接入自动交易，不做实盘下单，不调用真实账户。
