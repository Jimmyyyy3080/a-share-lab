# Hermes 接入 Sequoia-X 日报工作流说明

## 1. 本次新增文件

```text
config/
├── telegram.env.example
├── telegram.env
├── hermes.env.example
├── hermes.env
└── strategy_explanations.yml

scripts/
├── run_sequoia_safe.py
├── md_to_docx.py
├── load_market_news.py
├── stock_basic_cache.py
├── strategy_explanations.py
├── enhanced_technical_factors.py
├── chan_structure_analyzer.py
├── check_data_freshness.py
├── update_market_data_safe.py
├── update_full_market_baostock.py
└── daily_a_share_report.sh

outputs/

data/
├── stock_basic_cache.csv
└── daily_news_example.md

docs/
└── hermes_integration_report.md
```

## 2. 每个文件的作用

- `config/telegram.env.example`：Telegram Bot 配置模板，包含 token、chat id 和代理配置示例。
- `config/telegram.env`：本机实际配置文件。当前只包含空 token 模板，没有写入真实 token。
- `config/hermes.env.example`：Hermes CLI 配置模板，可设置 `HERMES_BIN` 和 `HERMES_SKILL`。
- `config/hermes.env`：本机 Hermes 配置。若 `hermes` 不在 PATH，可在这里设置绝对路径。
- `config/strategy_explanations.yml`：Sequoia-X 策略中文解释，包括指标逻辑、信号含义、适用环境和误判风险。
- `scripts/run_sequoia_safe.py`：Sequoia-X 外层安全 runner。先尝试同步最新快照，失败时降级使用本地 SQLite 历史数据，运行可用策略，输出 `outputs/sequoia_result.md`、`outputs/sequoia_result.csv`、`outputs/sequoia_result_enriched.md` 和 `outputs/sequoia_result_enriched.csv`。
- `scripts/md_to_docx.py`：轻量 Markdown 转 Word 脚本，使用 `python-docx`，不依赖 pandoc。
- `scripts/load_market_news.py`：读取 `data/daily_news_YYYY-MM-DD.md`，不存在时生成“请人工补充”的消息面提示。
- `scripts/stock_basic_cache.py`：维护 `data/stock_basic_cache.csv`，从 Sequoia-X 本地股票列表出发，优先用缓存，网络可用时用 baostock 补充股票名称和行业。
- `scripts/strategy_explanations.py`：读取策略解释配置，支持 PyYAML，不存在时使用轻量解析器。
- `scripts/enhanced_technical_factors.py`：技术因子增强模块，读取 Sequoia-X SQLite 日线和增强候选池，计算 MA、涨跌幅、量能、MACD、RSI、KDJ、ATR、RPS，并输出技术结构评分。
- `scripts/chan_structure_analyzer.py`：缠论近似结构模块，识别最近顶/底分型、最近一笔方向、近似中枢、突破/回踩、近似二买/三买和量价背离风险，并生成综合观察池分类。
- `scripts/check_data_freshness.py`：数据库结构和数据新鲜度检查脚本，生成 `outputs/database_inspection.md`、`outputs/data_freshness.json`、`outputs/data_freshness.md`。
- `scripts/update_market_data_safe.py`：安全行情更新脚本，先尝试 Sequoia-X 原生同步，失败后用 baostock 更新候选池最近行情和指数缓存，生成更新状态与日志。
- `scripts/update_full_market_baostock.py`：全市场 baostock 分批安全更新器，默认只写独立缓存，支持 `--resume` 断点续传和显式 `--write-db`。
- `scripts/daily_a_share_report.sh`：A股日报主流程。加载 Telegram 配置，运行 Sequoia-X 安全 runner，计算技术因子和缠论近似结构，调用 Hermes 生成日报，转成 Word，并尝试通过 Telegram Bot API 发送。
- `outputs/`：所有日报输出文件目录。
- `data/daily_news_example.md`：每日重大消息人工输入模板。
- `data/stock_basic_cache.csv`：股票基础信息本地缓存，字段包括 `stock_code, stock_name, industry, sector, concept, source, updated_at`。
- `docs/hermes_integration_report.md`：当前集成说明文档。

## 3. 如何配置 telegram.env

复制或编辑：

```bash
config/telegram.env
```

填写：

```bash
TELEGRAM_BOT_TOKEN="你的 Telegram Bot Token"
TELEGRAM_CHAT_ID="你的 Telegram Chat ID"
HTTP_PROXY="http://127.0.0.1:7897"
HTTPS_PROXY="http://127.0.0.1:7897"
ALL_PROXY="http://127.0.0.1:7897"
```

注意：

- 不要把真实 token 提交到 git。
- 如果你本机代理端口不是 `7897`，请改成自己的代理地址。
- 如果暂时只想本地测试，不发送 Telegram，可以运行时加：

```bash
SKIP_TELEGRAM=1 scripts/daily_a_share_report.sh
```

## 4. 如何运行 A股日报脚本

从项目根目录运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
scripts/daily_a_share_report.sh
```

本地最小测试，不发送 Telegram：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
SKIP_TELEGRAM=1 scripts/daily_a_share_report.sh
```

如果只想先测试 Sequoia-X 安全选股，不调用 Hermes：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python scripts/run_sequoia_safe.py --offline
```

只检查数据新鲜度：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/check_data_freshness.py
```

尝试安全更新行情：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_market_data_safe.py
```

小样本测试 20 只股票：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --limit 20
```

断点续传继续：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --resume --limit 100
```

全市场缓存更新：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --resume
```

跳过 Telegram，离线生成报告：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

尝试在线生成报告：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 scripts/daily_a_share_report.sh
```

如果只想刷新股票基础信息缓存：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python scripts/stock_basic_cache.py
```

如果只想测试技术因子增强：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python scripts/enhanced_technical_factors.py --input outputs/sequoia_result_enriched.csv
```

如果只想测试缠论近似结构：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python scripts/chan_structure_analyzer.py --input outputs/sequoia_result_enriched.csv --technical outputs/technical_factor_scores.csv
```

如果要人工补充每日重大消息，请创建：

```bash
data/daily_news_YYYY-MM-DD.md
```

可以参考：

```bash
data/daily_news_example.md
```

如果只想测试 Markdown 转 Word：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python scripts/md_to_docx.py outputs/sequoia_result.md outputs/sequoia_result.docx
```

依赖说明：

```bash
.venv/bin/python -m pip install python-docx
```

本机当前已经在根目录 `.venv` 安装了 `python-docx`。

## 5. 如何查看输出文件

Sequoia-X 安全 runner 输出：

```text
outputs/sequoia_result.md
outputs/sequoia_result.csv
outputs/sequoia_result_enriched.md
outputs/sequoia_result_enriched.csv
```

技术因子增强输出：

```text
outputs/technical_factor_scores.md
outputs/technical_factor_scores.csv
```

缠论近似结构输出：

```text
outputs/chan_structure_scores.md
outputs/chan_structure_scores.csv
```

数据新鲜度和安全更新输出：

```text
outputs/database_inspection.md
outputs/data_freshness.json
outputs/data_freshness.md
outputs/update_market_data_status.json
outputs/update_market_data_log.md
outputs/recent_price_cache.csv
outputs/full_market_update_progress.csv
outputs/full_market_recent_price_cache.csv
outputs/index_recent_price_cache.csv
outputs/full_market_update_status.json
outputs/full_market_update_log.md
```

Hermes 日报输出：

```text
outputs/a_share_daily_report_YYYY-MM-DD.md
outputs/a_share_daily_report_YYYY-MM-DD.docx
```

Telegram API 响应：

```text
outputs/telegram_response_YYYY-MM-DD.json
```

Hermes 提示词快照：

```text
outputs/hermes_prompt_YYYY-MM-DD.txt
```

Hermes 错误日志：

```text
outputs/hermes_error.log
outputs/hermes_error_YYYY-MM-DD.log
```

如果 `a-share-quant-butler` skill 未安装，脚本会自动降级为不带 `-s` 的 `hermes chat` 调用，并把原因写入错误日志。若需要强制指定 Hermes 路径或 skill 名称，请编辑：

```bash
config/hermes.env
```

数据过期时，日报 Markdown、Word 开头和 Telegram caption 必须显示数据过期警告，不能伪装成今日实时复盘。若数据库旧但 `outputs/full_market_recent_price_cache.csv` 覆盖最新交易日的大部分股票，报告必须说明这是“缓存行情增强报告”，不能伪装成数据库完整更新。

## 6. 如何以后接入 AKQuant

AKQuant 当前已经安装在：

```text
repos/akquant/.venv
```

建议以后只作为「研究型回测与因子实验层」接入：

- 读取 `outputs/sequoia_result.csv` 中的候选股票；
- 从 Sequoia-X SQLite 或独立行情源提取历史 K 线；
- 使用 AKQuant 做候选策略回测、参数实验、因子计算；
- 输出独立回测报告，不直接影响第一版日报主流程。

不建议第一版直接接入 AKQuant，因为它使用较新的 `numpy/pandas` 依赖，和其他项目保持虚拟环境隔离更安全。

## 7. 如何以后接入 RQAlpha

RQAlpha 当前已经安装在：

```text
repos/rqalpha/.venv
```

建议以后只作为「专业回测/模拟撮合/策略验证层」接入：

- 先明确 data bundle 或自定义数据源；
- 将 Sequoia-X 候选池转成 RQAlpha 可读取的策略输入；
- 只运行回测和模拟撮合；
- 输出策略绩效、交易成本、回撤和风控分析；
- 不进入第一版日报主链路。

RQAlpha 完整股票回测通常需要 data bundle 或 RQData/rqdatac 配置，后续接入前需要单独设计数据边界。

## 8. 自动交易声明

当前版本明确不做自动交易、不做实盘下单、不连接券商接口。

当前工作流只做：

- 本地历史数据读取；
- 量化策略筛选；
- 技术因子评分；
- 缠论近似结构观察，需要人工复核；
- Hermes 研究解读；
- Word 报告生成；
- Telegram 文件推送。

所有输出仅用于研究复盘和人工核实，不构成交易建议。

## 9. 定时任务说明

本次没有设置 crontab，也没有创建每日定时任务。

如果以后要设置定时任务，应先确保：

- Sequoia-X 安全 runner 多次运行稳定；
- Hermes CLI 能稳定生成报告；
- Telegram token 和代理可用；
- 报告内容经人工确认满足预期。
