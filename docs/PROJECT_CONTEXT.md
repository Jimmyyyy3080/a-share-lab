# A股每日复盘与量化选股报告系统 — PROJECT_CONTEXT

本文件是本项目后续所有 Codex 开发、维护、调试、升级的长期项目记忆。以后每次上下文压缩、新开对话或继续开发时，必须先读取本文件，再阅读相关脚本和输出文件。

## 1. 项目名称

A股每日复盘与量化选股报告系统

## 2. 项目根目录

```text
/Users/chenliangyuan/Desktop/ai-butler/a-share-lab
```

## 3. 项目目标

本项目用于构建一套本地优先、可降级运行的 A 股研究报告系统，当前目标包括：

- A股每日复盘；
- Sequoia-X 量化选股；
- 股票名称、行业、板块补全；
- 技术指标分析；
- 缠论近似结构分析；
- 综合评分和观察池生成；
- Markdown / Word 报告生成；
- Telegram 推送；
- 后续可接入新闻、公告、题材、AKQuant、RQAlpha。

硬性边界：当前版本只做研究报告和观察池，不做自动交易，不做实盘下单，不连接券商接口。

## 4. 当前主流程

当前主流程如下：

```mermaid
flowchart TD
    A["Sequoia-X SQLite 数据库<br/>Sequoia-X/data/sequoia_v2.db"]
    B["scripts/run_sequoia_safe.py"]
    C["outputs/sequoia_result_enriched.csv / md"]
    D["scripts/enhanced_technical_factors.py"]
    E["outputs/technical_factor_scores.csv / md"]
    F["scripts/chan_structure_analyzer.py"]
    G["outputs/chan_structure_scores.csv / md"]
    H["scripts/daily_a_share_report.sh"]
    I["Hermes 或降级报告生成器"]
    J["outputs/a_share_daily_report_YYYY-MM-DD.md"]
    K["scripts/md_to_docx.py"]
    L["outputs/a_share_daily_report_YYYY-MM-DD.docx"]
    M["Telegram"]

    A --> B --> C --> D --> E --> F --> G --> H --> I --> J --> K --> L --> M
```

执行含义：

1. `scripts/run_sequoia_safe.py` 读取 Sequoia-X SQLite，优先尝试同步最新快照，失败时使用本地数据跑策略。
2. 输出 `outputs/sequoia_result_enriched.csv` 和 `outputs/sequoia_result_enriched.md`，其中包含股票名称、行业、板块、概念、策略解释。
3. `scripts/enhanced_technical_factors.py` 读取候选池并计算技术因子。
4. `scripts/chan_structure_analyzer.py` 读取候选池和技术因子，计算缠论近似结构与综合观察池。
5. `scripts/professional_signal_engine.py` 基于全市场缓存、缓存候选池、final_watchlist 和指数缓存生成专业量化触发信号。
6. 日常运行优先使用 `scripts/update_market_daily_fast.py --source auto --days 3 --resume`。该脚本会先尝试 AkShare / 东方财富全市场快照一次性更新最新行情；AkShare 失败或日期不满足时再 fallback 到 baostock 逐只增量补齐，并与旧缓存合并；不应每天全量重建 320 天历史缓存。
7. `scripts/daily_a_share_report.sh` 组织新闻、策略、技术因子、缠论结构、缓存观察池、专业触发信号、pandas forward return 验证和 RQAlpha 回测适配状态，调用 Hermes 生成日报。
8. 如果 Hermes skill 缺失或 Hermes 调用失败，脚本会自动降级生成报告，并记录错误。
9. `scripts/md_to_docx.py` 把 Markdown 转为 Word。
10. Telegram 发送 Word 文件；若 `SKIP_TELEGRAM=1` 则跳过发送。

## 5. 当前已完成模块

### Sequoia-X

- 路径：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/Sequoia-X`
- 是否已安装：已安装，使用 Python 3.11 虚拟环境运行。
- 是否已回填：用户曾完成 5207 只 A 股历史数据回填，成功 5207、跳过 0、失败 0。
- 当前实际数据库统计：
  - 数据库位置：`Sequoia-X/data/sequoia_v2.db`
  - 日线表：`stock_daily`
  - 当前查询到记录数：最近一次检查约 `2544948`
  - 当前查询到股票数：`5175`
  - 当前数据库最早日期：`2024-01-02`
  - 当前数据库最大日期：`2026-06-09`
  - 但 `2026-06-09` 只有约 `42` 只股票有数据；覆盖最完整的最近日期仍是 `2026-01-23`，约 `5170` 只股票有数据。
- 表结构：

```sql
CREATE TABLE stock_daily (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol   TEXT    NOT NULL,
    date     TEXT    NOT NULL,
    open     REAL,
    high     REAL,
    low      REAL,
    close    REAL,
    volume   REAL,
    turnover REAL,
    UNIQUE (symbol, date)
);
CREATE INDEX idx_symbol_date ON stock_daily (symbol, date);
```

- 当前是否修改核心代码：没有修改 Sequoia-X 核心代码。所有增强都在根目录外层 `scripts/`、`config/`、`data/`、`outputs/`、`docs/`。
- 当前用途：作为本地历史 K 线库和原始策略信号来源。
- 当前问题：最新数据没有全市场完整更新，报告可能基于旧行情数据。虽然候选池行情已可通过安全更新脚本补到 `2026-06-09`，但全市场有效覆盖仍停在 `2026-01-23`，报告日期可能是 `2026-06-10`。

### AKQuant

- 路径：`repos/akquant`
- 安装报告：`docs/install_report_akquant.md`
- 当前状态：已安装和最小测试。
- 虚拟环境：`repos/akquant/.venv`
- Python 版本：`Python 3.11.9`
- 安装方式：按 README 推荐使用 PyPI wheel 安装 `akquant`，并安装 quickstart 所需 `akshare`。
- 最小测试：成功运行 README quickstart 回测，生成 `repos/akquant/quickstart_report.html`。
- 当前已新增独立因子研究层：
  - `scripts/akquant_env_check.py`
  - `scripts/akquant_factor_adapter.py`
  - `scripts/run_akquant_factor_research.sh`
  - `scripts/backtest_akquant_factors.py`
- 当前第一版只读取 `outputs/full_market_recent_price_cache.csv`、`outputs/professional_signals.csv` 和可选 `outputs/final_watchlist.csv`，计算 20 日动量、60 日动量、RPS20、RPS60、20 日波动率、20 日回撤、成交额流动性、均线趋势和风险扣分，输出 `outputs/akquant_factor_scores.csv`、`outputs/akquant_factor_report.md`、`outputs/akquant_factor_status.json`。
- 当前 AKQuant 验证层已支持最新截面 forward return、历史滚动 forward return，以及 `--portfolio-backtest` 本地等权组合回测；组合回测输出 `outputs/akquant_portfolio_backtest.csv`、`outputs/akquant_portfolio_backtest.md`、`outputs/akquant_portfolio_backtest_status.json`。
- 组合回测已新增持仓级异常收益审计，输出 `outputs/akquant_portfolio_backtest_audit.csv`、`outputs/akquant_portfolio_backtest_clean.md`、`outputs/akquant_portfolio_backtest_clean_status.json`；默认单票日收益超过 `±30%` 标记为 `abnormal_return` 并从 clean 组合收益中剔除。
- 当前已新增 `--historical-professional-backtest`，每个历史截面只用当日及之前行情重新计算 historical professional A/B/C/剔除标签，再与 AKQ 分层交叉回测；输出 `outputs/historical_professional_akq_backtest.csv`、`outputs/historical_professional_akq_backtest.md`、`outputs/historical_professional_akq_backtest_status.json`。
- 当前已新增 `--market-timing`，在 historical professional + AKQ 回测基础上，用全市场等权指数和全市场 5 日收益中位数构造 `risk_on` / `risk_off`，对比不择时、risk_on 才开仓、risk_off 半仓；输出 `outputs/historical_professional_akq_timing_backtest.csv`、`outputs/historical_professional_akq_timing_backtest.md`、`outputs/historical_professional_akq_timing_status.json`。
- 当前已新增每日策略观察层 `scripts/daily_strategy_observation.py`，读取全市场缓存、`outputs/akquant_factor_scores.csv` 和 `outputs/professional_signals.csv`，生成 AKQ-A 且 professional A/B 的 Top10 模型观察池，并维护 `outputs/paper_trading_signals.csv` 本地模拟跟踪账本。
- 组合回测每 5 个交易日重算 AKQ 历史截面，比较 `AKQ-A Top10`、`AKQ-A Top20`、`AKQ-A 且 professional A/B`、`professional A Top10`、`AKQ-A 但 professional 剔除`，并加入交易成本、成交额、ST、涨停无法买入等近似过滤。
- 注意：professional 标签来自当前 `professional_signals.csv` 静态切片，不能代表历史当日可交易 professional 信号。
- 更严格的历史验证应优先看 `--historical-professional-backtest`，因为它不使用当前静态 professional 标签；但该 historical professional 标签仍是本地回测近似版，未完整复刻行业共振和指数市场环境。
- AKQ 因子通过“策略观察与模拟跟踪”章节进入日报，但仍不替代 `scripts/professional_signal_engine.py`，不做自动交易，不做实盘下单。
- 后续定位：因子研究、高级量化实验、研究型回测。
- 注意：AKQuant 依赖较新，报告中记录 `numpy==2.4.6`、`pandas==3.0.3`，必须继续与 Sequoia-X/RQAlpha 环境隔离。

### RQAlpha

- 路径：`repos/rqalpha`
- 安装报告：`docs/install_report_rqalpha.md`
- 当前状态：已安装和最小测试。
- 虚拟环境：`repos/rqalpha/.venv`
- Python 版本：`Python 3.11.9`
- 安装方式：本地源码 editable 安装：`pip install -e .`
- 最小测试：成功执行 `.venv/bin/rqalpha mod list`，内置 Mod 可正常加载。
- 当前已新增独立适配层：
  - `scripts/rqalpha_env_setup.py`
  - `scripts/rqalpha_signal_backtest_adapter.py`
  - `scripts/run_rqalpha_backtest_pipeline.sh`
- 当前日报主流程只做弱依赖接入：在专业信号和 pandas forward return 后尝试运行 RQAlpha adapter；失败或缺 bundle 不会中断日报，不会额外推送 Telegram。
- 后续定位：专业回测、模拟撮合、策略验证。
- 注意：完整股票回测需要 data bundle 或外部数据配置；当前 `python -m rqalpha update-bundle` 会提示缺少 `rqdatac`，`/Users/chenliangyuan/.rqalpha/bundle` 仍不可用。RQAlpha 依赖 `numpy<2.0.0`，与 AKQuant 不兼容，必须独立虚拟环境。
- 当前 RQAlpha 边界：只做本地历史回测适配；不接入自动交易，不做实盘下单，不调用真实账户。

### Hermes

- 当前用途：把 Sequoia-X 选股、策略解释、技术因子、缠论结构、新闻输入整合成中文研究报告。
- 默认配置文件：`config/hermes.env`
- 当前默认内容：

```bash
HERMES_BIN=""
HERMES_SKILL="a-share-quant-butler"
```

- 当前可能存在问题：本机可能没有安装或启用 `a-share-quant-butler` skill。
- 已有降级逻辑：
  - `scripts/daily_a_share_report.sh` 会先检查 `hermes skills list` 是否包含 `a-share-quant-butler`；
  - 如果没有，则自动降级为不带 `-s` 的 `hermes chat -Q`；
  - 如果 Hermes 调用失败或返回空内容，则生成 fallback 降级报告；
  - 错误写入 `outputs/hermes_error.log` 和 `outputs/hermes_error_YYYY-MM-DD.log`。
- 当前错误日志曾出现：

```text
Hermes skill 未安装或未启用：a-share-quant-butler
已降级为不带 -s 的 hermes chat 调用。
```

### Telegram

- 当前状态：已支持发送 Word 文件到 Telegram。
- token 不得写死在任何脚本或文档中。
- 配置文件：`config/telegram.env`
- 示例文件：`config/telegram.env.example`
- 示例代理：

```bash
HTTP_PROXY="http://127.0.0.1:7897"
HTTPS_PROXY="http://127.0.0.1:7897"
ALL_PROXY="http://127.0.0.1:7897"
```

- 普通日报发送逻辑在 `scripts/daily_a_share_report.sh` 中，使用 Telegram Bot API `sendDocument` 发送 Word 文件。
- 稳定版 baostock 流水线在完整成功后调用 `scripts/send_daily_report_telegram.py`，先发送日报摘要，再发送 Word 附件。摘要包含报告日期、行情最新有效交易日、market regime、professional A/B 数量、综合严选观察池 Top10、重大消息摘要前 3 条和 Word 路径。
- 测试时可设置 `SKIP_TELEGRAM=1` 跳过发送。

## 6. 当前重要文件结构

### config/

- `config/telegram.env`：本机 Telegram 配置文件，不得提交真实 token，不得在代码中硬编码。
- `config/telegram.env.example`：Telegram 配置模板，包含空 token、chat id、默认代理。
- `config/hermes.env`：Hermes 可执行文件和 skill 配置。当前允许 `HERMES_BIN=""`，脚本会从 PATH 查找 `hermes`。
- `config/hermes.env.example`：Hermes 配置模板。
- `config/strategy_explanations.yml`：Sequoia-X 策略中文解释配置。

### data/

- `data/stock_basic_cache.csv`：股票基础信息本地缓存，字段至少包括 `stock_code, stock_name, industry, sector, concept, source, updated_at`。
- `data/daily_news_example.md`：每日重大消息人工输入模板。
- `data/daily_news_YYYY-MM-DD.md`：如果存在，则 `scripts/load_market_news.py` 会读取它作为今日重大消息。当前存在 `data/daily_news_2026-06-10.md`。
- `data/daily_report_2026-06-10.md`：历史生成文件，非主流程必需文件，不要随意删除。

### scripts/

- `scripts/run_sequoia_safe.py`：Sequoia-X 外层安全 runner。尝试同步最新快照；网络失败、超时或离线模式下使用本地 SQLite；运行可用策略；输出普通和增强 Sequoia 结果。
- `scripts/stock_basic_cache.py`：股票基础信息缓存模块。优先读 Sequoia-X 本地股票列表；网络可用时用 baostock 补充名称和行业；网络失败时使用缓存。
- `scripts/fetch_market_news.py`：每日重大消息自动抓取器。优先抓取东方财富 7x24 快讯，新浪财经滚动新闻作为备用源，按 `政策消息 / 行业消息 / 公司公告 / 海外催化 / 风险事件` 五个模块归类，并补充标题、来源与时间、一句话摘要、影响方向、关联题材、可能相关观察池股票和为什么重要。会读取 `outputs/unified_watchlist.csv` 与 `outputs/final_watchlist.csv` 做关键词匹配，输出 `data/daily_news_YYYY-MM-DD.md`、`outputs/market_news_YYYY-MM-DD.md` 和 `outputs/market_news_fetch_status.json`。抓取失败不会中断日报。
- `scripts/load_market_news.py`：每日重大消息加载器。存在 `data/daily_news_YYYY-MM-DD.md` 则优先读取手工文件；手工文件缺失时自动调用 `scripts/fetch_market_news.py` 的抓取逻辑并写入 `data/daily_news_YYYY-MM-DD.md`；自动抓取失败时才生成“请人工补充”提示。
- `scripts/enhanced_technical_factors.py`：增强技术因子模块。读取 Sequoia-X SQLite 和 `outputs/sequoia_result_enriched.csv`，计算 MA、涨跌幅、量能、MACD、RSI、KDJ、ATR、RPS、技术结构分、风险扣分。
- `scripts/chan_structure_analyzer.py`：缠论近似结构模块。读取候选池和技术因子，识别顶/底分型、最近一笔方向、近似中枢、突破/回踩、近似二买/三买、量价背离风险，并输出综合观察池。
- `scripts/check_data_freshness.py`：数据库结构和数据新鲜度检查脚本。自动识别日线表、日期字段、关键行情字段，按覆盖率判断最新有效交易日，并统计全市场缓存每只股票的交易日窗口，输出 `median_trade_days`、`min_trade_days`、`max_trade_days`、`stocks_with_120_days_count`、`stocks_with_200_days_count` 到 `outputs/data_freshness.json` 和 `outputs/data_freshness.md`。
- `scripts/update_market_data_safe.py`：旧版候选池安全行情更新脚本，当前已废弃保护。命令行运行会直接提示改用 `scripts/update_full_market_baostock.py --resume`，不会调用 Sequoia-X 原生同步，不会请求 baostock，不会写入 Sequoia-X 数据库。
- `scripts/update_full_market_baostock.py`：全市场 baostock 分批安全更新器。默认更新最近 320 个自然日，每只股票单独请求，逐只记录进度，支持 `--days 320`、`--resume`、`--limit`、`--dry-run`、`--refresh-cache`；默认只写 `outputs/full_market_recent_price_cache.csv`，当前 `--write-db` 已禁用为兼容参数，不会写入 Sequoia-X SQLite。`--refresh-cache` 会先把旧缓存备份到 `outputs/archive/`，再重建未复权缓存；日志会输出当前缓存交易日窗口统计。
- `scripts/update_market_daily_fast.py`：极速日常行情增量更新器。默认 `--source auto --days 3`，先尝试 AkShare / 东方财富 `stock_zh_a_spot_em` 全市场快照；如果 AkShare 成功且日期可解释、覆盖达到全市场有效阈值，则一次性合并入 `outputs/full_market_recent_price_cache.csv`。如果 AkShare 失败、日期不满足或覆盖不足，则 fallback 到 baostock 逐只增量更新。脚本不会使用系统日期伪造行情日期；AkShare 无日期时会用 baostock 探测最大日期谨慎推断并写入报告。合并时按 `stock_code + date` 去重且新数据覆盖旧数据，保留至少最近 220 个交易日或 320 个自然日。只写独立缓存和报告，不清空旧历史，不写 Sequoia-X SQLite，不做自动交易。
- `scripts/professional_signal_engine.py`：专业量化触发信号模块。只读取 `outputs/full_market_recent_price_cache.csv`、`outputs/cache_based_candidates.csv`、`outputs/final_watchlist.csv`、`outputs/index_recent_price_cache.csv`，计算市场环境过滤、股票池基础过滤、趋势动量、放量突破、强势回踩、板块共振和专业评分；输出 `outputs/professional_signals.csv` 和 `outputs/professional_signals.md`。若缓存交易日达到 120 天，启用完整评分和 RPS120；若交易日为 60-119 天，启用 `degraded_window` 降级评分，不计算 RPS120，等级不高于 B；若交易日少于 60 天才剔除。不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库，不做自动交易，不做实盘下单。
- `scripts/backtest_akquant_factors.py`：AKQuant 因子验证脚本。默认验证最新截面 forward return；`--rolling-history` 在历史上每 5 个交易日重算 AKQ 因子分层；`--portfolio-backtest` 生成 AKQ 等权组合净值曲线和绩效报告。该脚本只读取本地 CSV，不接日报主流程，不修改 Sequoia-X，不写数据库，不做自动交易。
- `scripts/daily_strategy_observation.py`：每日策略观察与 paper trading 模拟跟踪脚本。读取 `outputs/full_market_recent_price_cache.csv`、`outputs/akquant_factor_scores.csv`、`outputs/professional_signals.csv`，按 market timing 判断 risk_on/risk_off，生成 `AKQ-A 且 professional A/B` Top10 模型观察池，维护 `outputs/paper_trading_signals.csv`，并输出 `outputs/daily_strategy_observation.md`、`outputs/daily_strategy_observation.json`、`outputs/paper_trading_report.md`。只做模型观察和模拟跟踪，不写“推荐买入”，不接交易。
- `scripts/rqalpha_env_setup.py`：RQAlpha 环境检测与 bundle 更新尝试脚本。检查当前 Python、RQAlpha import、`python -m rqalpha --help`、`rqalpha --help`、`RQALPHA_BUNDLE_PATH`、默认 bundle 路径和项目全市场缓存；按无代理、`127.0.0.1:7897`、`127.0.0.1:7890` 依次尝试 `python -m rqalpha update-bundle`，所有结果写入 `outputs/rqalpha_env_setup_status.json` 和 `outputs/rqalpha_env_setup_report.md`。不伪造 bundle 成功状态。
- `scripts/rqalpha_signal_backtest_adapter.py`：RQAlpha 信号组合回测适配器。读取 `outputs/professional_signals.csv` 和 `outputs/full_market_recent_price_cache.csv`，优先选择 A 级重点观察股，A 级不足 5 只时用 B 级补足，过滤北交所、ST、停牌和明显异常标的，生成 `outputs/rqalpha_signal_strategy.py` 和 `outputs/rqalpha_backtest_config.yml`。如果 bundle 可用则尝试真实 RQAlpha 回测；如果 bundle 缺失或回测失败，只写状态和报告，不伪造结果。
- `scripts/run_rqalpha_backtest_pipeline.sh`：一键执行 RQAlpha 环境检测与 adapter 的本地脚本，会尝试打开 `outputs/rqalpha_env_setup_report.md` 和 `outputs/rqalpha_backtest_report.md`。
- `scripts/auto_daily_a_share_pipeline.sh`：一键日常流水线。激活 `.venv` 后依次运行极速日常更新、数据新鲜度检查、跳过 Telegram 的完整日报、RQAlpha / 本地组合回测 pipeline，并把日志写入 `logs/auto_daily_a_share_YYYY-MM-DD.log`。RQAlpha / 本地组合回测失败不会中断主流程。
- `scripts/install_daily_cron.sh`：安装 Mac crontab，每天 20:00 运行 `scripts/auto_daily_a_share_pipeline.sh`；保留用户已有 crontab，只替换 `A_SHARE_DAILY_PIPELINE_START` 到 `A_SHARE_DAILY_PIPELINE_END` 标记块。
- `scripts/uninstall_daily_cron.sh`：卸载上述 crontab 标记块，保留用户其他 crontab。
- `scripts/daily_a_share_report.sh`：日报主流程。加载配置，跑 Sequoia 安全选股、技术因子、缠论结构、缓存观察池、专业信号、策略观察与模拟跟踪、pandas forward return、RQAlpha adapter 弱依赖状态、新闻加载、Hermes 生成、章节兜底、Word 转换、Telegram 发送。RQAlpha 失败或 bundle 缺失不得中断日报。
- `scripts/md_to_docx.py`：Markdown 转 Word 脚本，使用 `python-docx`，支持中文字体、标题、列表、表格行转可读文本。
- `scripts/strategy_explanations.py`：策略解释配置读取模块。

### outputs/

- `outputs/sequoia_result.csv`：Sequoia-X 安全 runner 标准选股结果。
- `outputs/sequoia_result.md`：Sequoia-X 安全 runner Markdown 摘要。
- `outputs/sequoia_result_enriched.csv`：增强后的 Sequoia-X 结果，包含股票名称、行业、板块、概念、策略解释字段。当前约 `47` 行数据。
- `outputs/sequoia_result_enriched.md`：增强后的 Sequoia-X Markdown 摘要。
- `outputs/technical_factor_scores.csv`：技术因子评分 CSV。当前约 `43` 只候选股票，`data_date` 为 `2026-01-23`。
- `outputs/technical_factor_scores.md`：技术因子评分 Markdown。
- `outputs/chan_structure_scores.csv`：缠论近似结构和综合观察池 CSV。当前约 `43` 只候选股票，`data_date` 为 `2026-01-23`。
- `outputs/chan_structure_scores.md`：缠论近似结构 Markdown。
- `outputs/a_share_daily_report_YYYY-MM-DD.md`：Hermes 或降级生成的日报 Markdown。
- `outputs/a_share_daily_report_YYYY-MM-DD.docx`：Word 日报。
- `outputs/hermes_error.log`：最新 Hermes 错误或降级说明。
- `outputs/hermes_error_YYYY-MM-DD.log`：按日期保存的 Hermes 错误日志。
- `outputs/hermes_prompt_YYYY-MM-DD.txt`：发送给 Hermes 的提示词快照。
- `outputs/hermes_raw_YYYY-MM-DD.md`：Hermes 原始输出。
- `outputs/market_news_YYYY-MM-DD.md`：从 `data/daily_news_YYYY-MM-DD.md` 或缺失提示生成的消息面输入。
- `outputs/telegram_response_YYYY-MM-DD.json`：Telegram API 响应。
- `outputs/database_inspection.md`：数据库结构检查报告。
- `outputs/data_freshness.json`：数据新鲜度机器可读状态。
- `outputs/data_freshness.md`：数据新鲜度中文说明。
- `outputs/update_market_data_status.json`：安全行情更新状态。
- `outputs/update_market_data_log.md`：安全行情更新中文日志。
- `outputs/recent_price_cache.csv`：候选股和指数近期行情独立缓存。
- `outputs/full_market_update_progress.csv`：全市场分批更新进度，支持断点续传。
- `outputs/full_market_recent_price_cache.csv`：全市场近期行情独立缓存，默认不写入 Sequoia-X 数据库。
- `outputs/index_recent_price_cache.csv`：上证指数、深证成指、创业板指近期行情缓存。
- `outputs/full_market_update_status.json`：全市场分批更新状态。
- `outputs/full_market_update_log.md`：全市场分批更新中文日志。
- `outputs/daily_fast_update_status.json`：极速日常增量更新状态。
- `outputs/daily_fast_update_report.md`：极速日常增量更新中文报告，包含更新前后最大日期、最新有效全市场日期、最近 10 个日期覆盖数量和 baostock 探测结果。
- `outputs/daily_fast_update_failed.csv`：极速日常增量更新失败股票清单。
- `outputs/baostock_latest_probe.json` / `outputs/baostock_latest_probe.md`：baostock 最新可用日期探测结果。
- `outputs/akshare_latest_snapshot_status.json` / `outputs/akshare_latest_snapshot_report.md`：AkShare / 东方财富全市场快照状态报告，记录 import 状态、函数、字段映射、快照日期判断、是否可用于日常缓存更新、异常价格和 fallback 原因。
- `outputs/professional_signals.csv`：专业量化触发信号 CSV，字段包含市场环境、RPS、均线、MACD、RSI、趋势动量、放量突破、强势回踩、板块共振、专业评分、观察等级、风险过滤和次日观察点。
- `outputs/professional_signals.md`：专业量化触发信号 Markdown，供日报“专业量化触发信号”章节使用，明确“不构成投资建议，不做自动交易，不做实盘下单”。
- `outputs/rqalpha_env_setup_status.json`：RQAlpha 环境检测、bundle 路径和 update-bundle 尝试的机器可读状态。
- `outputs/rqalpha_env_setup_report.md`：RQAlpha 环境检测中文报告，明确 bundle 是否可用、update-bundle 是否成功和下一步建议。
- `outputs/rqalpha_signal_strategy.py`：由 adapter 生成的 RQAlpha 等权组合策略文件，股票池写在文件内部，只用于本地历史回测。
- `outputs/rqalpha_backtest_config.yml`：由 adapter 生成的 RQAlpha 回测配置文件。
- `outputs/rqalpha_backtest_status.json`：RQAlpha adapter 机器可读状态。
- `outputs/rqalpha_backtest_report.md`：RQAlpha 信号组合回测适配报告。当前 bundle 未配置时会明确写明“未实际运行回测”。
- `outputs/rqalpha_backtest_result.csv` / `outputs/rqalpha_backtest_summary.json`：只有 RQAlpha 真实回测成功且结果可解析时才生成；当前缺 bundle 时不会生成，避免伪造结果。

## 7. 当前报告已经包含的内容

当前 Word 报告已经可以包含：

- 今日市场核心事件；
- 今日 A股重大消息；
- 消息对应题材；
- 消息与选股结果的关系；
- Sequoia-X 策略解释；
- 策略命中股票明细；
- 每只重点股票为什么被选中；
- 股票名称、代码、行业、板块、概念；
- MA 均线结构；
- MACD / RSI / KDJ；
- ATR / 波动率；
- RPS 强度；
- 缠论近似结构；
- 技术因子评分；
- 综合观察池；
- 专业量化触发信号；
- 剔除池；
- 技术风险提示；
- 明日观察清单；
- 不构成投资建议声明。

`scripts/daily_a_share_report.sh` 在 Hermes 生成后会检查并补齐以下章节，避免 Hermes 改写标题导致 Word 中缺失增强模块：

- `## 技术因子评分`
- `## 缠论结构观察`
- `## 综合观察池`
- `## 专业量化触发信号`
- `## 策略观察与模拟跟踪`
- `## 技术风险提示`

## 8. 当前最大问题：数据时效性

当前最严重问题是：报告可能使用旧行情数据。

已经出现过的情况：

- 报告日期为 `2026-06-10`；
- `outputs/technical_factor_scores.csv` 的 `data_date` 显示为 `2026-01-23`；
- `outputs/chan_structure_scores.csv` 的 `data_date` 显示为 `2026-01-23`；
- SQLite 数据库 `MAX(date)` 曾是 `2026-06-08`，后来候选池安全更新后为 `2026-06-09`，但最新日期只覆盖少量股票；
- 覆盖最完整的最近日期是 `2026-01-23`，约 `5170` 只股票有数据。

这说明：

- 当前可能在使用离线模式；
- Sequoia-X 本地数据库没有完整更新到最新交易日；
- 仅检查数据库 `MAX(date)` 不够，必须检查最新交易日覆盖股票数量；
- 如果继续用旧数据，技术指标、股价、RPS、缠论结构都会失真；
- 在数据未完整更新前，不应把报告当作今日复盘使用。

必须写入并执行的规则：

1. 每次生成正式报告前，必须检查 Sequoia-X 数据库最新交易日；
2. 每次生成正式报告前，还必须检查最新交易日覆盖股票数量，不能只看 `MAX(date)`；
3. 如果最新有效交易日距离当前日期超过 5 个自然日，必须判定为数据过期；
4. 如果 `MAX(date)` 只有少量股票覆盖，而全市场覆盖日期明显落后，也必须判定为数据过期或数据不完整；
5. 数据过期时，Word 报告开头必须醒目提示：
   `数据过期警告：本报告基于旧行情数据，不适合用于今日复盘`
6. Telegram caption 也必须带数据过期警告；
7. 不允许把旧数据伪装成今日实时报告。

建议后续新增或优先检查：

- `scripts/check_data_freshness.py`
- `scripts/update_market_data_safe.py`
- `outputs/data_freshness.json`
- `outputs/data_freshness.md`
- `outputs/update_market_data_log.md`
- `outputs/update_market_data_status.json`

当前实现状态：

- `scripts/check_data_freshness.py` 已实现；
- `scripts/update_market_data_safe.py` 已实现；
- `scripts/update_full_market_baostock.py` 已实现；
- 最近一次安全更新中，Sequoia-X 原生同步 90 秒超时；
- baostock 候选池降级更新成功，更新候选股票 `43` 只，写入 `stock_daily` 约 `6834` 行，指数缓存更新成功，拉取到的最新日期为 `2026-06-09`；
- 但全市场覆盖率仍不足，`outputs/data_freshness.json` 仍应判定 `is_fresh=false`。
- 如果 `outputs/full_market_recent_price_cache.csv` 覆盖最新交易日的大部分股票，`check_data_freshness.py` 会判定 `price_data_mode=cache_full_market_fresh`，日报必须标注为缓存行情增强报告，不能伪装成数据库完整更新。

## 9. 当前次要问题

### 今日重大消息

当前日报已支持自动补齐重大消息。优先采用手动新闻文件模式：

```text
data/daily_news_YYYY-MM-DD.md
```

如果该文件不存在，`scripts/load_market_news.py` 会自动抓取公开财经快讯并写入：

```text
outputs/market_news_YYYY-MM-DD.md
outputs/market_news_load_status.json
outputs/market_news_fetch_status.json
```

自动抓取源当前为东方财富 7x24 快讯优先，新浪财经滚动新闻备用。新闻摘要固定分为 `政策消息 / 行业消息 / 公司公告 / 海外催化 / 风险事件` 五个模块，每条新闻包含影响方向、关联题材、可能相关观察池股票和为什么重要。若没有强相关消息，分类内写“暂无高相关自动抓取条目”。网络失败或接口变化时不得中断日报，必须降级为人工补充提示。自动新闻摘要只用于研究复盘，不构成投资建议。

### 概念字段缺失

很多股票的 `concept` 仍为“待人工补充”。

后续需要补充概念标签来源，例如：

- AKShare；
- 东方财富概念板块；
- 同花顺概念；
- Hermes / a-stock-data；
- 本地人工维护缓存。

短期不要让概念缺失阻断报告生成，但报告必须提示概念字段仍需人工核实。

### 量化深度仍需提高

已经加入技术指标和缠论近似结构，但后续还可以继续优化：

- RPS 是否基于全市场横截面；
- 缠论结构是否过于粗糙；
- 是否增加板块强度评分；
- 是否增加大盘环境过滤；
- 是否增加基本面质量过滤；
- 是否增加回测表现和风险指标。

## 10. 工作边界

以下规则是硬性边界：

1. 不修改 Sequoia-X 核心代码；
2. 不接入自动交易；
3. 不接入实盘下单；
4. 不保存真实 Telegram token 到代码文件；
5. 不破坏已经跑通的 Word / Telegram 主流程；
6. 所有增强模块放在项目根目录的 `scripts/`、`config/`、`data/`、`outputs/`、`docs/` 下；
7. 网络失败时仍然要能生成降级报告；
8. 数据过期时必须明确提示；
9. 所有缠论输出必须标注“近似结构，需要人工复核”；
10. 所有报告必须包含“不构成投资建议”；
11. AKQuant 和 RQAlpha 暂不接入第一版主流程；
12. 任何涉及交易、下单、实盘接口的功能都不要添加。

## 11. 每次修改前必须阅读

后续 Codex 每次修改前必须先阅读：

- `docs/PROJECT_CONTEXT.md`
- `docs/hermes_integration_report.md`
- `scripts/daily_a_share_report.sh`
- `scripts/run_sequoia_safe.py`
- `scripts/enhanced_technical_factors.py`
- `scripts/chan_structure_analyzer.py`
- `outputs/sequoia_result_enriched.csv`，如果存在
- `outputs/technical_factor_scores.csv`，如果存在
- `outputs/chan_structure_scores.csv`，如果存在

如果任务涉及股票基础信息、新闻、Word、Telegram，还必须阅读：

- `scripts/stock_basic_cache.py`
- `scripts/load_market_news.py`
- `scripts/md_to_docx.py`
- `config/telegram.env.example`
- `config/hermes.env`

## 12. 每次修改后必须说明

每次修改完成后，Codex 必须说明：

1. 修改了哪些文件；
2. 为什么修改；
3. 如何测试；
4. 是否影响旧流程；
5. 是否涉及自动交易；
6. 数据是否为最新交易日；
7. 如果数据不是最新交易日，原因是什么；
8. 如何恢复或更新数据。

其中“是否涉及自动交易”的答案必须明确是：

```text
不涉及自动交易，不做实盘下单。
```

## 13. 推荐测试命令

### 离线测试，不发 Telegram

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 离线正式生成并发送 Telegram

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 单独刷新股票基础信息缓存

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/stock_basic_cache.py
```

### 单独运行技术因子模块

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/enhanced_technical_factors.py --input outputs/sequoia_result_enriched.csv
```

### 单独运行缠论近似结构模块

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/chan_structure_analyzer.py --input outputs/sequoia_result_enriched.csv
```

### 检查数据新鲜度

只检查数据新鲜度：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/check_data_freshness.py
```

### 尝试安全更新行情

尝试安全更新行情：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_market_data_safe.py
```

### 小样本测试 20 只股票

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --limit 20
```

### 断点续传继续

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --resume --limit 100
```

### 全市场缓存更新

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --resume
```

### 跳过 Telegram，离线生成报告

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 尝试在线生成报告

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 scripts/daily_a_share_report.sh
```

## 14. 下一阶段开发优先级

### 第一优先级：修复数据时效性

目标：

- 查清为什么报告只到旧日期；
- 增加数据新鲜度检查；
- 检查数据库最大日期和全市场覆盖日期；
- 增加安全更新行情脚本；
- 数据过期时强制警告；
- Telegram caption 中同步提示数据过期。

当前进展：

- 数据新鲜度检查和安全更新脚本已新增；
- 日报脚本已接入数据过期警告；
- 仍需进一步解决全市场 5200 只股票完整更新问题。

### 第二优先级：补充重大消息

目标：

- 支持 `data/daily_news_YYYY-MM-DD.md`；
- 把政策、行业、公告、海外催化、风险事件写入报告；
- 关联消息和选股结果；
- 短期人工维护，长期再考虑自动新闻源。

### 第三优先级：补充概念标签

目标：

- 补充股票概念字段；
- 对重点观察池股票增加题材标签；
- 增加板块强度和题材强度；
- 建立本地概念缓存，网络失败时仍可输出。

### 第四优先级：提高量化深度

目标：

- 优化 RPS；
- 优化缠论近似结构；
- 增加大盘环境过滤；
- 增加基本面质量过滤；
- 增加风险指标；
- 增加候选股历史表现和回测摘要。

### 第五优先级：继续完善 AKQuant / RQAlpha 独立研究层

当前 AKQuant 和 RQAlpha 已有独立研究适配层，但仍不作为日报主流程强依赖，不接实盘。

- AKQuant = 因子研究、高级量化实验、本地 CSV 组合回测；
- RQAlpha = 研究型回测适配和策略模拟，bundle 不可用时不伪造结果。

后续若继续扩展，仍然必须保持独立虚拟环境，不做自动交易，不做实盘下单。

## 15. 最后一段总结

本项目已经完成从 Sequoia-X 选股信号到 Word 报告和 Telegram 推送的研究型工作流，并加入了股票信息补全、策略解释、技术指标、缠论近似结构和综合评分。当前最大问题是数据时效性：必须优先修复行情数据更新，避免用旧数据生成今日报告。在数据时效性解决前，本系统只能作为技术演示和旧数据研究报告，不能作为今日实时复盘依据。
