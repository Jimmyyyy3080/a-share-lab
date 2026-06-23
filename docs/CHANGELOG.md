# A股每日复盘与量化选股报告系统 — CHANGELOG

本文件记录项目关键开发、修复和数据状态变化。以后每次修改完成后，必须追加更新本文件，避免上下文压缩或新对话后丢失项目演进信息。

## 当前总状态

- 项目根目录：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab`
- 当前主行情来源：`outputs/full_market_recent_price_cache.csv`
- 当前行情模式：`cache_full_market_fresh`
- 当前全市场缓存最新交易日：`2026-06-22`
- 当前全市场缓存最新日覆盖股票数：`5137`
- 当前 Sequoia-X 数据库：仍未完整更新
- Sequoia-X 数据库完整覆盖最近有效交易日：`2026-01-23`
- Sequoia-X 数据库全库最大日期：`2026-06-09`，但该日只覆盖约 `42` 只股票
- 当前价格口径：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- 当前专业量化触发信号：`outputs/professional_signals.csv` / `outputs/professional_signals.md`
- 当前智能体标准股票池：`outputs/agent_stock_pool.csv` / `outputs/agent_stock_pool.json`
- 当前后端总控配置：`config/agent_backend.yml`
- 当前后端 smoke test：`scripts/test_backend_smoke.py`
- 当前智能体 API 标准股票池端点：`GET /api/agent/stock-pool`
- 当前日报生成：Hermes 可选；Hermes 不可用时降级为本地规则模板报告
- 当前版本用途：研究报告、量化观察池、Word 报告、Telegram 推送
- 当前版本边界：不做自动交易，不做实盘下单，不接券商交易接口

## 长期维护规则

1. 每次开发前必须先阅读 `docs/PROJECT_CONTEXT.md` 和本文件。
2. 每次修改完成后必须追加一条 CHANGELOG，记录修改文件、原因、测试、数据状态、旧流程影响、自动交易边界和下一步建议。
3. 不修改 Sequoia-X 核心代码，除非用户明确授权。
4. 不写入真实 Telegram token，不把 token 写死到脚本或文档。
5. 报告必须明确区分：
   - Sequoia-X 原生策略命中；
   - `outputs/full_market_recent_price_cache.csv` 缓存扫描补充观察池；
   - `outputs/final_watchlist.csv` 综合二次筛选观察池。
6. 当前主行情源是 `outputs/full_market_recent_price_cache.csv`，不能伪装成 Sequoia-X 数据库已经完整更新。
7. 所有报告必须保留“不构成投资建议”。
8. 明确边界：当前版本不做自动交易、不做实盘下单。

---

## 2026-06-23 17:05 — QQ 机器人 MVP 完成 T-08/T-09/T-10 盯盘、定时推送和主入口

### 修改了哪些文件

- 修改：`qq_bot/market_watcher.py`
- 修改：`qq_bot/push_scheduler.py`
- 修改：`qq_bot/bot.py`
- 新增：`tests/test_qq_bot_t08_t10.py`
- 更新：`docs/CHANGELOG.md`

### 为什么修改

继续实现 QQ 机器人选股智能体 Phase 1。T-08/T-09/T-10 的目标是把已经完成的数据服务、回复模板和消息路由整合成可运行的本地机器人骨架：支持 300 秒盯盘轮询、每日定时推送和主入口启动/停止。

### 实现说明

- `market_watcher.py`
  - 新增 `DebounceCache`，30 分钟内同一事件不重复推送；
  - 新增交易时段判断，默认仅 9:15-15:00 运行盯盘；
  - 每轮最多推送 5 条火箭候选，避免首次启动刷屏；
  - 只读取本地 `outputs/`，不触发行情更新。
- `push_scheduler.py`
  - 新增 `PushScheduler`，注册 08:45、11:30、15:00、15:30、20:00 五个定时任务；
  - 推送内容复用 T-05 模板，默认 debug 模式；
  - 日报推送优先读取 full 报告，其次读取精简报告，缺失时静默跳过。
- `bot.py`
  - 新增 `BotRuntime`，统一管理 watcher 和 scheduler；
  - 新增 `listen_ws()`，真实 NapCat WebSocket 接入点保留；
  - `main(..., debug=True, run_forever=False)` 支持本地调试，不连接 NapCat。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python3 -m unittest tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py tests/test_qq_bot_t05_t06.py tests/test_qq_bot_t08_t10.py
.venv/bin/python3 -m py_compile qq_bot/*.py tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py tests/test_qq_bot_t05_t06.py tests/test_qq_bot_t08_t10.py
.venv/bin/python3 - <<'PY'
from qq_bot.bot import main
runtime = main(target_groups=[123456], debug=True, run_forever=False)
print('runtime groups:', runtime.target_groups)
print('watcher running:', runtime.watcher.scheduler.running)
print('scheduler jobs:', sorted(job.id for job in runtime.push_scheduler.scheduler.get_jobs()))
runtime.stop_services()
PY
```

### 当前数据状态

- QQ 机器人当前阶段：T-01 到 T-10 本地 MVP 完成，T-07 会员管理仍暂缓。
- 本地机器人可完成：模拟消息回复、300 秒盯盘轮询注册、每日推送任务注册、debug 模式主入口启动停止。
- 主行情源仍为：`outputs/full_market_recent_price_cache.csv`
- 标准股票池仍为：`outputs/agent_stock_pool.json`

### 是否影响旧流程

不影响旧流程。新增/修改均在 `qq_bot/` 和 `tests/`，不调用、不修改后端 `scripts/` 和 `outputs/`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 本地用 `handle_message(..., send=False)` 和 `main(..., debug=True, run_forever=False)` 做验收。
2. 在接真实 NapCat 前，先确认 QQ 号、NapCat HTTP/WS 地址和目标群号。
3. 数据更新层建议补充稳定流水线中的 `scripts/build_agent_stock_pool.py` 步骤，确保机器人读取的标准股票池每日刷新。

---

## 2026-06-23 16:35 — QQ 机器人 MVP 完成 T-05/T-06 回复模板与消息路由

### 修改了哪些文件

- 修改：`qq_bot/response_templates.py`
- 修改：`qq_bot/message_handler.py`
- 新增：`tests/test_qq_bot_t05_t06.py`
- 更新：`docs/CHANGELOG.md`

### 为什么修改

继续实现 QQ 机器人选股智能体 Phase 1。T-05/T-06 的目标是把 T-04 数据服务返回的本地数据格式化成合规 QQ 回复，并实现规则意图识别、Phase 1 权限策略和安全的 NapCat 发送封装。

### 实现说明

- `response_templates.py`
  - 新增个股行情、深度观察、市场状态、板块排名、火箭监测、每日复盘和帮助菜单模板。
  - 所有模板统一调用 `compliance.finalize_output()`，强制中性化和追加合规尾注。
- `message_handler.py`
  - 新增 `parse_intent()` 规则识别：代码/名称查股、大盘、板块、涨跌停、深度分析、观察池、帮助。
  - 中文名称查询会先确认本地标准股票池存在，避免“随便聊聊”被误判成股票。
  - 新增 `handle_message()`，可在不连接 NapCat 的情况下本地模拟回复。
  - Phase 1 `check_permission()` 恒返回开放，不接会员、不做每日限额。
  - `send_message()` 默认 debug 模式，只打印并返回成功；真实 NapCat 发送留给 T-10 集成。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python3 -m unittest tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py tests/test_qq_bot_t05_t06.py
.venv/bin/python3 -m py_compile qq_bot/*.py tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py tests/test_qq_bot_t05_t06.py
.venv/bin/python3 - <<'PY'
from qq_bot.message_handler import handle_message
for text in ['300390', '天华新能', '大盘', '板块', '分析300390', '观察', '随便聊聊']:
    event={'message_type':'group','group_id':1,'user_id':2,'raw_message':text}
    result=handle_message(event, send=False)
    print(text, '=>', result['intent']['type'], result['reply'].splitlines()[0])
PY
```

### 当前数据状态

- QQ 机器人当前阶段：T-01 到 T-06 完成。
- 本地模拟消息可返回：个股、市场、板块、深度观察、观察池、帮助菜单。
- 主行情源仍为：`outputs/full_market_recent_price_cache.csv`
- 标准股票池仍为：`outputs/agent_stock_pool.json`

### 是否影响旧流程

不影响旧流程。新增/修改均在 `qq_bot/` 和 `tests/`，不调用、不修改后端 `scripts/` 和 `outputs/`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 继续 T-08：实现 300 秒交易时段盯盘轮询，但只基于本地 `outputs/`。
2. 在正式接 NapCat 前，可先用 `handle_message(..., send=False)` 做本地模拟验收。

---

## 2026-06-23 16:10 — QQ 机器人 MVP 完成 T-04 数据服务

### 修改了哪些文件

- 新增：`qq_bot/data_service.py`
- 新增：`tests/test_qq_bot_data_service.py`
- 更新：`docs/CHANGELOG.md`

### 为什么修改

继续实现 QQ 机器人选股智能体 Phase 1。T-04 的目标是让机器人只读现有后端产物，不调用更新脚本，不写数据库，从 `outputs/` 中查询个股、市场、板块、观察池和深度分析材料。

### 实现说明

- `query_stock(code_or_name)`
  - 优先读 `outputs/agent_stock_pool.json`；
  - 按最新有效交易日从 `outputs/full_market_recent_price_cache.csv` 补充 open/high/low/close/volume/amount。
- `query_market_index()`
  - 读取 `outputs/visual_dashboard_data.json` 的 `market` 字段。
- `query_sector_ranking(top_n)`
  - 优先读取 `outputs/eastmoney_concept_board_summary.csv`。
- `query_limit_up_down()`
  - Phase 1 暂未接实时涨跌停明细，返回安全空结果和说明。
- `query_rocket_candidates()`
  - 基于 `outputs/professional_signals.csv` 返回近似“火箭候选”，不伪装为实时 3 分钟拉升。
- `query_deep_analysis(code)`
  - 合并标准股票池、professional、AKQ、缠论、技术因子等可用行。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python3 -m unittest tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py
.venv/bin/python3 -m py_compile qq_bot/*.py tests/test_qq_bot_t01_t03.py tests/test_qq_bot_data_service.py
.venv/bin/python3 - <<'PY'
from qq_bot.data_service import query_stock, query_market_index, query_sector_ranking
print(query_stock('300390'))
print(query_market_index())
print(query_sector_ranking(3))
PY
```

### 当前数据状态

- 主行情缓存：`outputs/full_market_recent_price_cache.csv`
- 最新有效交易日：`2026-06-22`
- 最新有效日覆盖：`5137` 只股票
- 标准股票池：`outputs/agent_stock_pool.json`
- QQ 机器人当前阶段：T-01 到 T-04 完成，尚未接入回复模板和消息路由。

### 是否影响旧流程

不影响旧流程。`qq_bot/data_service.py` 只读 `outputs/`，不调用 `scripts/`，不触发数据更新，不修改 Sequoia-X。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 继续 T-05：把 T-04 的数据结构格式化成 QQ 可读回复。
2. 将稳定 cron 流水线补一个 `scripts/build_agent_stock_pool.py` 步骤，确保 QQ Bot 读取的标准股票池每日自动刷新。

---

## 2026-06-23 15:45 — QQ 机器人 MVP 完成 T-01 到 T-03

### 修改了哪些文件

- 新增：`qq_bot/__init__.py`
- 新增：`qq_bot/config.py`
- 新增：`qq_bot/compliance.py`
- 新增：`qq_bot/bot.py`
- 新增：`qq_bot/message_handler.py`
- 新增：`qq_bot/market_watcher.py`
- 新增：`qq_bot/push_scheduler.py`
- 新增：`qq_bot/response_templates.py`
- 新增：`qq_bot/data/.gitkeep`
- 新增：`tests/test_qq_bot_t01_t03.py`
- 更新：`.venv` 运行依赖，安装 `fastapi`、`uvicorn`、`apscheduler`、`httpx`、`websockets`
- 更新：`docs/CHANGELOG.md`

### 为什么修改

开始实现 QQ 机器人选股智能体 Phase 1。先按 T-01 到 T-03 建立最小项目骨架、全局配置和合规话术模块，为后续 T-04 数据服务、T-05 回复模板、T-06 消息路由做准备。

### 实现说明

- `qq_bot/config.py`
  - 配置项目路径、`outputs/` 路径、NapCat HTTP/WS 地址、300 秒盯盘间隔和合规尾注。
  - Phase 1 不包含会员套餐、每日限额和付费权限。
- `qq_bot/compliance.py`
  - 新增禁用词检测、输出中性替换、强制尾注追加和完整输出管线。
- 其他 `qq_bot/` 文件
  - 先作为可导入骨架存在，具体逻辑在后续 T-04 到 T-10 实现。
- `tests/test_qq_bot_t01_t03.py`
  - 覆盖骨架 import、配置默认值、会员模块暂缓边界、合规替换和尾注只追加一次。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python3 -m unittest tests/test_qq_bot_t01_t03.py
.venv/bin/python3 -m py_compile qq_bot/*.py tests/test_qq_bot_t01_t03.py
.venv/bin/python3 - <<'PY'
import fastapi, uvicorn, apscheduler, httpx, websockets
print('dependencies ok')
PY
test ! -f qq_bot/member_manager.py && echo 'member_manager absent as expected'
```

### 当前数据状态

- 主行情源仍为：`outputs/full_market_recent_price_cache.csv`
- 标准股票池仍为：`outputs/agent_stock_pool.json`
- QQ 机器人当前阶段：T-01 到 T-03 完成，尚未读取行情数据，尚未连接 NapCat。

### 是否影响旧流程

不影响旧流程。新增代码全部放在 `qq_bot/` 和 `tests/`，不调用、不修改现有后端 `scripts/` 和 `outputs/`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 继续 T-04：实现 `qq_bot/data_service.py`，只读 `outputs/agent_stock_pool.json`、`outputs/full_market_recent_price_cache.csv` 和 `outputs/visual_dashboard_data.json`。
2. T-04 完成后再做 T-05 回复模板和 T-06 本地消息路由。

---

## 2026-06-23 14:35 — 按后续执行计划补齐后端优先级 1-5

### 修改了哪些文件

- 新增：`config/agent_backend.yml`
- 新增：`scripts/agent_backend_config.py`
- 修改：`scripts/run_agent_backend.py`
- 修改：`scripts/build_agent_stock_pool.py`
- 修改：`scripts/daily_a_share_report.sh`
- 新增：`scripts/test_backend_smoke.py`
- 修改：`scripts/agent_api_server.py`
- 更新：`docs/CHANGELOG.md`
- 更新：`outputs/agent_backend_status.json`
- 更新：`outputs/agent_stock_pool.csv`
- 更新：`outputs/agent_stock_pool.json`
- 更新：`outputs/agent_stock_pool_status.json`
- 生成/更新：`outputs/a_share_daily_report_full_2026-06-23.md`
- 生成/更新：`outputs/a_share_daily_report_full_2026-06-23.docx`

### 为什么修改

继续执行智能体后端优先级计划。目标是先把后端基础打稳，不提前做可视化、账号授权和商业包装。重点补齐统一配置、报告降级、验证闸门、冒烟测试和 API 标准股票池。

### 实现说明

- `config/agent_backend.yml`
  - 集中配置市场覆盖率、新鲜度、risk_off 默认动作、价格校验阈值、评分权重和股票池输出数量。
- `scripts/agent_backend_config.py`
  - 新增共享配置加载器，优先读取 YAML，缺少 PyYAML 时回退简单解析，并合并默认配置。
- `scripts/run_agent_backend.py`
  - 后端总控状态写入 resolved backend config 和配置路径。
- `scripts/build_agent_stock_pool.py`
  - 使用配置中的评分权重和 risk_off 动作；
  - 新增 `validation_status`、`validation_reason`、`recent_signal_quality`；
  - 读取 `outputs/akquant_factor_forward_return.csv` 和 `outputs/local_signal_portfolio_backtest_status.json`；
  - 验证失败或陈旧时将 `watch_with_limits` 降级为 `review_only`。
- `scripts/daily_a_share_report.sh`
  - Hermes 不再是日报单点失败；
  - 外部环境变量 `HERMES_BIN`、`HERMES_SKILL` 优先于 `config/hermes.env`；
  - Hermes 不可用时写入“本地规则模板”降级报告并继续生成 Word。
- `scripts/test_backend_smoke.py`
  - 检查核心 JSON、股票池字段、数据新鲜度、价格校验和自动交易边界。
- `scripts/agent_api_server.py`
  - 新增 `GET /api/agent/stock-pool`；
  - API 优先读取 `outputs/agent_stock_pool.json`；
  - 智能体问答无显式代码时，从标准股票池选择第一个非阻断标的。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
python3 -m py_compile scripts/agent_backend_config.py scripts/run_agent_backend.py scripts/build_agent_stock_pool.py scripts/agent_api_server.py scripts/test_backend_smoke.py
python3 scripts/build_agent_stock_pool.py
python3 scripts/test_backend_smoke.py
python3 scripts/run_agent_backend.py --skip-update --skip-backtests --no-visual-data --step-timeout 600
HERMES_BIN=/not/found SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh --full-report
```

### 当前数据状态

- 全市场缓存最新交易日：`2026-06-22`
- 最新日覆盖股票数：`5137`
- 后端总控状态：`success`
- 智能体标准股票池行数：`5137`
- 股票池验证闸门：`pass`
- 日报降级验证：`outputs/a_share_daily_report_full_2026-06-23.md` 包含 `Hermes 未可用，本报告使用本地规则模板生成。`

### 是否影响旧流程

兼容旧流程。新增配置中心、验证字段和 API 端点；Hermes 不可用时从失败退出变为降级报告。默认仍不做自动交易、不做实盘下单。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 进入后端优先级 6：把价格校验阈值脚本也完全接入 `config/agent_backend.yml`。
2. 进入后端优先级 7：把 API 问答改为更严格的工具调用/证据链 DSL。
3. 后端稳定后，再开始做可视化、授权和应用包装。

---

## 2026-06-23 13:30 — 修复价格缓存校验、补全 2026-06-22、接入智能体标准股票池

### 修改了哪些文件

- 修改：`scripts/validate_price_cache.py`
- 修改：`scripts/repair_price_cache_abnormal_rows.py`
- 修改：`scripts/rebuild_target_date_baostock.py`
- 修改：`scripts/run_agent_backend.py`
- 新增：`scripts/build_agent_stock_pool.py`
- 更新：`docs/CHANGELOG.md`
- 生成/更新：`outputs/price_cache_validation.json`
- 生成/更新：`outputs/data_freshness.json`
- 生成/更新：`outputs/rebuild_target_date_status.json`
- 生成/更新：`outputs/agent_backend_status.json`
- 新增/更新：`outputs/agent_stock_pool.csv`
- 新增/更新：`outputs/agent_stock_pool.json`
- 新增/更新：`outputs/agent_stock_pool_status.json`

### 为什么修改

统一后端总控首次运行时被 `price_validation` 阻断。排查发现：

- `2026-06-22` 当时只覆盖 `849` 只股票；
- 缓存中存在 `close>500` 和相邻日收益超过 `±30%` 的审计项；
- 但 OHLC 结构异常数为 `0`，`close>500` 多为茅台等真实高价股，相邻日大跳变多属于未复权价格在除权/复牌/上市初期交易中的正常现象，不应直接判定字段错位或大规模删除。

同时用户要求：目标日数据更新完成后，后端命令要继续执行，不要停在数据更新。

### 实现说明

- `validate_price_cache.py`
  - 将 `close>500` 改为人工复核项，不再默认阻断；
  - 将相邻日收益超过 `±30%` 改为除权/复牌跳变审计项；
  - 只有 OHLC 结构异常、重复行、adjust_flag 异常、极端跳变超过 `±1000%` 等才阻断；
  - 新增 `latest_effective_date`、`latest_date_is_partial`、`coverage_threshold`，明确区分最新日和最新有效研究日。
- `repair_price_cache_abnormal_rows.py`
  - 改为保守修复，只处理结构异常或极端价格单位异常；
  - 不再因为普通 `±30%` 跳变误删除权/复牌行。
- `rebuild_target_date_baostock.py`
  - 新增 `--relogin-every` 和 `--login-retries`；
  - 遇到 baostock “用户未登录”时自动重登并重试当前股票；
  - 每处理固定数量股票主动重登，避免会话过期造成大批失败。
- `run_agent_backend.py`
  - 新增 `--auto-repair` 可选保守修复步骤；
  - 数据更新之后继续执行校验、信号、因子、观察池、可视化和标准池，不依赖日报/Hermes。
- `build_agent_stock_pool.py`
  - 新增智能体标准股票池输出；
  - 生成全市场 `outputs/agent_stock_pool.csv/json`，字段包含统一分数、等级、信号、风险、证据摘要和允许动作；
  - 分数统一为 `0-100` 口径；
  - risk_off 时统一 `allowed_action=observe_only`，不输出交易动作。

### 验证结果

已运行：

```bash
python3 -m py_compile scripts/validate_price_cache.py scripts/repair_price_cache_abnormal_rows.py scripts/rebuild_target_date_baostock.py scripts/run_agent_backend.py scripts/build_agent_stock_pool.py
python3 scripts/rebuild_target_date_baostock.py --target-date 2026-06-22 --resume --sleep 0.03 --relogin-every 600 --login-retries 3
python3 scripts/run_agent_backend.py --skip-update --step-timeout 2400 --continue-on-critical-failure
python3 scripts/run_agent_backend.py --skip-update --skip-backtests --step-timeout 2400 --continue-on-critical-failure
python3 scripts/build_agent_stock_pool.py
```

关键结果：

- `outputs/rebuild_target_date_status.json`
  - `target_date=2026-06-22`
  - `success_count=5137`
  - `failed_count=37`
  - `target_date_coverage=5137`
  - `target_date_effective=true`
- `outputs/price_cache_validation.json`
  - `is_valid=true`
  - `latest_date=2026-06-22`
  - `latest_effective_date=2026-06-22`
  - `latest_date_stock_count=5137`
  - `critical_issue_count=0`
- `outputs/data_freshness.json`
  - `full_market_cache.latest_trade_date=2026-06-22`
  - `full_market_cache.latest_trade_date_stock_count=5137`
  - `coverage_ratio=0.992657`
  - `is_fresh=true`
- `outputs/agent_backend_status.json`
  - `status=success`
  - 后端总控成功继续执行到 `agent_stock_pool`
- `outputs/agent_stock_pool_status.json`
  - `success=true`
  - `latest_trade_date=2026-06-22`
  - `row_count=5137`
  - `market_regime=risk_off`
  - `observe_only_count=5117`
  - `blocked_count=20`

### 当前数据状态

`2026-06-22` 已补全为有效研究日；当前市场闸门仍为 `risk_off`，所以标准股票池中观察标的均只允许模型观察/复盘，不进入交易动作。

### 旧流程影响

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite；
- 不删除历史缓存；
- 现有日报、稳定流水线、可视化页面仍可原方式运行；
- 新增标准池输出供后续智能体、API 和应用层统一读取。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不接券商接口。全部输出只用于研究复盘、模型观察和后端状态管理。

### 下一步建议

继续按基础优先级补：

1. 用 `config/agent_backend.yml` 固化阈值和权重；
2. 给 `scripts/run_agent_backend.py` 增加 smoke test；
3. 让 `agent_api_server.py` 优先读取 `outputs/agent_stock_pool.json`。

## 2026-06-23 11:50 — 新增智能体后端统一总控工作流

### 修改了哪些文件

- 新增：`scripts/run_agent_backend.py`
- 更新：`docs/CHANGELOG.md`
- 生成：`outputs/agent_backend_status.json`
- 生成：`logs/agent_backend_2026-06-23_114713.log`

### 为什么修改

项目已有行情更新、数据校验、Sequoia-X 候选池、技术因子、缠论结构、professional 信号、AKQuant 因子、每日策略观察、回测验证和可视化数据构建等多个后端模块，但缺少一个统一入口来编排这些模块，并输出一个总状态文件供后续智能体和应用层判断后端是否健康。

### 实现说明

- 新增统一入口 `scripts/run_agent_backend.py`；
- 默认编排：
  - `update_market_daily_fast.py`
  - `validate_price_cache.py`
  - `check_data_freshness.py`
  - `run_sequoia_safe.py --offline`
  - `enhanced_technical_factors.py`
  - `chan_structure_analyzer.py`
  - `cache_based_candidate_scanner.py`
  - `professional_signal_engine.py`
  - `akquant_factor_adapter.py`
  - `daily_strategy_observation.py`
  - `backtest_akquant_factors.py`
  - `local_signal_portfolio_backtest.py`
  - `build_visual_dashboard_data.py`
- 日报生成默认跳过，只有显式传入 `--with-report` 才运行，避免 Hermes 缺失成为后端单点故障；
- RQAlpha adapter 默认跳过，只有显式传入 `--with-rqalpha` 才运行；
- 支持 `--skip-update`、`--skip-backtests`、`--full-backtests`、`--no-visual-data`、`--step-timeout`、`--continue-on-critical-failure`；
- 每一步写入日志，并把总结果写入 `outputs/agent_backend_status.json`；
- 总状态包含步骤状态、关键文件摘要、行情缓存日期、AKQuant 状态、策略观察状态、可视化数据状态和项目边界。

### 验证结果

已运行：

```bash
python3 -m py_compile scripts/run_agent_backend.py
python3 scripts/run_agent_backend.py --help
python3 scripts/run_agent_backend.py --skip-update --skip-backtests --no-visual-data --step-timeout 300
```

验证结果：

- 语法检查通过；
- 参数帮助输出正常；
- 轻量链路按预期在 `price_validation` 关键闸门失败后停止；
- `outputs/agent_backend_status.json` 已生成；
- 当前总状态：`failed`
- 当前失败原因：`critical step failed: price_validation`

### 当前数据状态

本次总控验证发现当前行情缓存价格校验失败：

- `outputs/price_cache_validation.json`：`is_valid=false`
- 最新日：`2026-06-22`
- 最新日覆盖股票数：`849`
- 缓存最新有效交易日仍为：`2026-06-18`
- 校验提示存在单日收益超过 `±30%` 的异常行，并存在价格单位、复权口径或字段错位嫌疑；
- 因此统一后端总控正确阻断后续关键策略计算，避免在异常缓存上继续生成研究结论。

### 旧流程影响

- 不修改现有单脚本入口；
- 不修改 Sequoia-X 核心代码；
- 不写 Sequoia-X SQLite；
- 现有稳定流水线、日报脚本、可视化页面仍可按原方式运行；
- 新脚本只是新增一个统一调度入口。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不接券商接口。该脚本只做本地研究后端编排、状态汇总和文件生成。

### 下一步建议

优先修复当前 `outputs/full_market_recent_price_cache.csv` 的价格校验失败问题，再运行完整后端：

```bash
python3 scripts/run_agent_backend.py
```

## 2026-06-17 15:25 — 稳定流水线盘中 baostock 探测为空时回退缓存日报

### 修改了哪些文件

- 修改：`scripts/daily_stable_baostock_pipeline.sh`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

盘中运行 `SKIP_TELEGRAM=0 scripts/daily_stable_baostock_pipeline.sh` 时，baostock 可能尚未返回当天日线，旧逻辑会因为探测不到新交易日直接退出。实际上此时本地缓存已有最新有效交易日，例如 `2026-06-16`，应该继续用缓存生成日报并推送 Telegram。

### 实现说明

- baostock 探测为空时，不再直接退出；
- 自动读取 `outputs/data_freshness.json` 中 `full_market_cache.latest_trade_date`；
- 如果缓存最新有效交易日存在，则使用该日期作为 `TARGET_DATE`；
- 日志明确输出：
  - `baostock 盘中未返回新日线`；
  - `使用缓存最新有效交易日 YYYY-MM-DD 生成日报`；
- 当 `TARGET_DATE` 等于缓存最新有效交易日时跳过 rebuild；
- 跳过 rebuild 后继续运行：
  - `validate_price_cache.py`
  - `check_data_freshness.py`
  - `daily_a_share_report.sh`
  - `send_daily_report_telegram.py`（仅 `SKIP_TELEGRAM!=1` 且 Word 已生成时）
- 如果 baostock 探测为空且缓存最新有效日也不存在，才退出。

### 验证结果

已运行：

```bash
SKIP_TELEGRAM=1 scripts/daily_stable_baostock_pipeline.sh
```

日志确认：

```text
baostock 盘中未返回新日线
使用缓存最新有效交易日 2026-06-16 生成日报
跳过 rebuild：目标日 2026-06-16 已由本地全市场缓存覆盖
```

流水线随后完成价格校验、数据新鲜度检查和精简 Word 日报生成：

```text
outputs/a_share_daily_report_2026-06-17.docx
```

### 是否影响旧流程

只修改稳定流水线目标日决策逻辑；不改 baostock 更新脚本，不改选股逻辑，不改 Sequoia-X，不接入新行情源。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写入 Sequoia-X SQLite 数据库。

---

## 2026-06-17 14:35 — 稳定版日报流程接入 Telegram 推送

### 修改了哪些文件

- 新增：`scripts/send_daily_report_telegram.py`
- 修改：`scripts/daily_stable_baostock_pipeline.sh`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/PROJECT_CONTEXT.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

稳定版 baostock 日报流程已经能自动更新数据并生成精简 Word，但成功后不会主动推送到 Telegram。现在在完整流程成功后追加 Telegram 通知和 Word 附件推送。

### 实现说明

- 只在以下条件全部满足后发送 Telegram：
  - baostock 目标日重建成功；
  - `validate_price_cache.py` 价格校验通过；
  - `check_data_freshness.py` 显示最新有效日等于目标日；
  - 精简 Word 日报真实存在。
- 新增 `scripts/send_daily_report_telegram.py`：
  - 从环境变量读取 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`；
  - 发送 Telegram 文本摘要；
  - 再发送 Word 日报附件；
  - 支持 `--dry-run` 生成消息预览但不实际发送；
  - 输出 `outputs/telegram_stable_daily_status_YYYY-MM-DD.json`。
- Telegram 摘要包含：
  - 报告日期；
  - 行情最新有效交易日；
  - market regime；
  - professional A/B 数量；
  - 综合严选观察池 Top10 简表；
  - 重大消息摘要前 3 条；
  - Word 日报路径。
- 稳定流水线支持 `SKIP_TELEGRAM=1` 跳过发送；
- Telegram 失败只写入 `logs/stable_daily_YYYY-MM-DD.log`，不影响本地日报生成成功状态。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/send_daily_report_telegram.py
bash -n scripts/daily_stable_baostock_pipeline.sh
python scripts/send_daily_report_telegram.py \
  --date $(date +%F) \
  --target-date 2026-06-16 \
  --docx outputs/a_share_daily_report_$(date +%F).docx \
  --status-output outputs/telegram_stable_daily_status_dry_run.json \
  --dry-run
```

正式运行：

```bash
scripts/daily_stable_baostock_pipeline.sh
```

跳过 Telegram：

```bash
SKIP_TELEGRAM=1 scripts/daily_stable_baostock_pipeline.sh
```

### 是否影响旧流程

不改 baostock 更新流程，不改选股逻辑，不改 Sequoia-X。Telegram 推送只在稳定流水线末尾追加，且失败不影响本地日报产物。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写入 Sequoia-X SQLite 数据库。

---

## 2026-06-17 14:15 — 重大消息模块升级为结构化影响分析

### 修改了哪些文件

- 修改：`scripts/fetch_market_news.py`
- 修改：`scripts/load_market_news.py`
- 修改：`scripts/generate_compact_daily_report.py`
- 新增/更新：`data/daily_news_2026-06-17.md`
- 更新：`outputs/market_news_2026-06-17.md`
- 更新：`outputs/a_share_daily_report_2026-06-17.md`
- 更新：`outputs/a_share_daily_report_2026-06-17.docx`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/PROJECT_CONTEXT.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

原来的重大消息模块只是简单新闻列表，缺少交易复盘所需的结构化判断。现在升级为“重大消息 + 影响方向 + 关联题材 + 关联观察池股票”的研究摘要，帮助日报直接解释消息与观察池之间的关系。

### 实现说明

- 保留原有新闻抓取来源和流程，不重做行情更新；
- 新闻分类继续保持：
  - 政策消息；
  - 行业消息；
  - 公司公告；
  - 海外催化；
  - 风险事件。
- 每条新闻输出：
  - 标题；
  - 来源与时间；
  - 一句话摘要；
  - 影响方向：利好 / 利空 / 中性；
  - 关联题材；
  - 可能相关观察池股票；
  - 为什么重要。
- 自动读取 `outputs/unified_watchlist.csv` 和 `outputs/final_watchlist.csv` 做关键词匹配；
- 半导体设备新闻会优先匹配北方华创、骄成超声、深南电路等观察池/产业链相关股票；
- 每个分类最多保留 2 条强相关消息；
- 无强相关消息的分类写“暂无高相关自动抓取条目”；
- 自动生成结构化文件 `data/daily_news_YYYY-MM-DD.md`，并同步写入 `outputs/market_news_YYYY-MM-DD.md`；
- 精简 Word 日报读取该结构化新闻，保持 5-8 页目标。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/fetch_market_news.py scripts/load_market_news.py scripts/generate_compact_daily_report.py
rm -f data/daily_news_$(date +%F).md outputs/market_news_$(date +%F).md
python scripts/load_market_news.py --date $(date +%F) --output outputs/market_news_$(date +%F).md
python scripts/generate_compact_daily_report.py --date $(date +%F) --output outputs/a_share_daily_report_$(date +%F).md
python scripts/md_to_docx.py outputs/a_share_daily_report_$(date +%F).md outputs/a_share_daily_report_$(date +%F).docx
open outputs/a_share_daily_report_$(date +%F).docx
```

### 当前验证结果

- `data/daily_news_2026-06-17.md` 已生成；
- `outputs/market_news_fetch_status.json` 显示自动抓取成功；
- 当前强相关新闻共 `6` 条；
- 分类统计：
  - 政策消息：`1`
  - 行业消息：`2`
  - 公司公告：`0`
  - 海外催化：`2`
  - 风险事件：`1`
- 半导体设备消息已匹配到北方华创、骄成超声、深南电路等观察池股票。

### 是否影响旧流程

只增强新闻摘要和日报展示，不改 baostock 更新流程，不改选股模型，不改 Sequoia-X 核心代码，不接入 AkShare/efinance。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写入 Sequoia-X SQLite 数据库。

---

## 2026-06-17 13:35 — 修复稳定 baostock 流水线 rebuild 进度不可见

### 修改了哪些文件

- 修改：`scripts/daily_stable_baostock_pipeline.sh`
- 更新：`docs/CHANGELOG.md`

### 为什么修改

手动运行 `python scripts/rebuild_target_date_baostock.py --target-date 2026-06-16 --resume --sleep 0.2` 可以正常更新，但运行 `scripts/daily_stable_baostock_pipeline.sh` 时容易停在“开始用 rebuild_target_date_baostock.py 重建目标日”附近，用户看不到实时进度，误以为卡住。

### 实现说明

- 流水线现在设置 `PYTHONUNBUFFERED=1`；
- 调用 rebuild 改为：

```bash
python -u scripts/rebuild_target_date_baostock.py --target-date "$TARGET_DATE" --resume --sleep 0.2
```

- rebuild、价格校验、数据新鲜度检查均使用 `python -u`；
- 子进程 stdout/stderr 直接透传到终端，并通过 `tee` 实时写入 `logs/stable_daily_YYYY-MM-DD.log`；
- rebuild 失败时打印退出码、状态 JSON 摘要和报告尾部，然后退出，不继续生成日报；
- 只有价格校验通过且最新有效日等于 `TARGET_DATE`，才继续生成精简 Word 日报；
- 日报生成后明确打印 Word 路径。

### cron 诊断

当前 `crontab -l` 中存在稳定任务：

```text
30 18 * * * /bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/daily_stable_baostock_pipeline.sh
30 21 * * * /bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/daily_stable_baostock_pipeline.sh
```

但 `logs/stable_daily_2026-06-16.log` 最后记录在 `09:59`，没有晚间 `18:30/21:30` 记录，说明晚间 cron 大概率没有实际启动。常见原因是 Mac 当时睡眠、关机、cron 未获得运行机会，或系统权限/节能策略阻止后台任务。脚本本身已保留日志，只要 cron 触发，日志应追加到当天 `logs/stable_daily_YYYY-MM-DD.log`。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
bash -n scripts/daily_stable_baostock_pipeline.sh
scripts/daily_stable_baostock_pipeline.sh
tail -f logs/stable_daily_$(date +%F).log
crontab -l
```

### 是否影响旧流程

只修改稳定 baostock 自动流水线的日志和失败处理，不改变主数据源，不接入 AkShare/efinance，不影响 Sequoia-X 核心代码。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写入 Sequoia-X SQLite 数据库。

---

## 2026-06-16 10:25 — 每日重大消息改为自动抓取补齐

### 修改了哪些文件

- 新增：`scripts/fetch_market_news.py`
- 修改：`scripts/load_market_news.py`
- 修改：`scripts/generate_compact_daily_report.py`
- 更新：`outputs/market_news_2026-06-16.md`
- 更新：`outputs/a_share_daily_report_2026-06-16.md`
- 更新：`outputs/a_share_daily_report_2026-06-16.docx`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/PROJECT_CONTEXT.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

精简 Word 日报中“重大消息摘要”经常显示“今日重大消息文件缺失，请人工补充”。本次新增自动抓取层：手工新闻文件仍然优先，缺失时自动抓取公开财经快讯，避免每日生成报告时消息面空白。

### 实现说明

- `scripts/fetch_market_news.py`：
  - 优先抓取东方财富 7x24 快讯；
  - 新浪财经滚动新闻作为备用源；
  - 按 `政策消息 / 行业消息 / 公司公告 / 海外催化 / 风险事件` 五个模块归类；
  - 禁用系统代理污染；
  - 输出 `outputs/market_news_YYYY-MM-DD.md` 和 `outputs/market_news_fetch_status.json`；
  - 抓取失败时写明失败原因，不中断日报。
- `scripts/load_market_news.py`：
  - 继续优先读取 `data/daily_news_YYYY-MM-DD.md`；
  - 手工文件不存在时调用自动抓取；
  - 输出 `outputs/market_news_load_status.json`；
  - 自动抓取失败时保留人工补充提示。
- `scripts/generate_compact_daily_report.py`：
  - 精简日报只抽取“自动抓取摘要”里的新闻主体；
  - Word 中固定展示 `政策消息 / 行业消息 / 公司公告 / 海外催化 / 风险事件` 五个小节；
  - 不再把抓取时间、来源说明、诊断信息塞进 Word 摘要。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/fetch_market_news.py scripts/load_market_news.py scripts/generate_compact_daily_report.py
python scripts/load_market_news.py --date 2026-06-16 --output outputs/market_news_2026-06-16.md
python scripts/generate_compact_daily_report.py --date 2026-06-16 --output outputs/a_share_daily_report_2026-06-16.md
python scripts/md_to_docx.py outputs/a_share_daily_report_2026-06-16.md outputs/a_share_daily_report_2026-06-16.docx
open outputs/a_share_daily_report_2026-06-16.docx
```

### 当前数据状态

- 当前新闻抓取日期：`2026-06-16`
- 自动抓取状态：成功
- 抓取条数：`8`
- 当前主行情来源仍为 `outputs/full_market_recent_price_cache.csv`

### 是否影响旧流程

影响日报新闻加载逻辑，但保持弱依赖和向后兼容。若存在手工文件 `data/daily_news_YYYY-MM-DD.md`，仍使用手工文件；若网络失败，日报仍可生成，只显示人工补充提示。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写入 Sequoia-X SQLite 数据库。

---

## 2026-06-14 13:28 — 每日日报接入策略观察与 Paper Trading 模拟跟踪

### 修改了哪些文件

- 新增：`scripts/daily_strategy_observation.py`
- 修改：`scripts/daily_a_share_report.sh`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`
- 更新：`docs/PROJECT_CONTEXT.md`

### 为什么修改

在 market timing + AKQ/professional 共振基础上，新增每日模型观察池和 paper trading 模拟跟踪账本。日报新增“策略观察与模拟跟踪”章节，明确展示 risk_on/risk_off、AKQ-A 且 professional A/B Top10、买点观察规则、卖出与降级规则、仓位管理和模拟跟踪说明。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/daily_strategy_observation.py
python scripts/daily_strategy_observation.py
bash -n scripts/daily_a_share_report.sh
```

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 当前有效全市场观察日期：`2026-06-11`
- 当前 market timing：`risk_off`
- 当前观察池数量：`10`
- 当前模拟持仓数量：`0`，risk_off 空仓观察
- 新增输出：
  - `outputs/daily_strategy_observation.md`
  - `outputs/daily_strategy_observation.json`
  - `outputs/paper_trading_report.md`
  - `outputs/paper_trading_signals.csv`

### 是否影响旧流程

日报主流程新增弱依赖研究章节，`daily_strategy_observation.py` 会写出确定性 Markdown，随后 `daily_a_share_report.sh` 在 Word 转换前追加“策略观察与模拟跟踪”。该章节不接 Telegram 额外推送，不修改 RQAlpha / AKQuant 回测流程，不修改 cron。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户。`paper_trading_signals.csv` 只是本地模拟跟踪账本，不代表真实持仓，不写入 Sequoia-X SQLite 数据库。

### 重要修复

1. market timing 和观察池日期使用最新全市场有效覆盖日期，不使用只有少量股票覆盖的缓存最大日期。
2. paper trading 账本会清理 partial-date 产生的无效观察记录。
3. 报告全程使用“模型观察 / 模拟跟踪”，不写“推荐买入”。

---

## 2026-06-14 12:23 — Historical Professional + AKQ 新增市场择时过滤

### 修改了哪些文件

- 修改：`scripts/backtest_akquant_factors.py`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`
- 更新：`docs/PROJECT_CONTEXT.md`

### 为什么修改

在 historical professional + AKQ 交叉回测基础上，新增市场择时过滤，用全市场等权指数和全市场 5 日收益中位数判断 `risk_on` / `risk_off`，对比不择时、risk_on 才开仓、risk_off 半仓三种暴露方式，观察是否能降低回撤、改善夏普。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py --market-timing --cost-bps 10 --max-daily-return 0.3
python scripts/backtest_akquant_factors.py --historical-professional-backtest --cost-bps 10 --max-daily-return 0.3
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3
```

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 新增输出：
  - `outputs/historical_professional_akq_timing_backtest.csv`
  - `outputs/historical_professional_akq_timing_backtest.md`
  - `outputs/historical_professional_akq_timing_status.json`
- 当前回测截面数：`31`
- 净值曲线行数：`3648`
- 持仓收益审计行数：`16144`
- 市场择时记录行数：`212`
- `risk_on` 天数：`66`
- `risk_off` 天数：`146`
- 异常单票日收益数量：`18`

### 是否影响旧流程

不影响旧流程。新增模式只在显式传入 `--market-timing` 时运行。historical professional 非择时回测和原 AKQ 组合回测均已回归测试通过。不接入日报主流程，不修改 cron。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户。该功能只读取本地 CSV 并生成研究回测报告，不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。

### 重要限制

1. 市场择时只使用本地全市场行情缓存构造，不调用外部行情。
2. `risk_on` 条件为：全市场等权指数站上 MA20、MA20 向上、近 5 日全市场中位数收益为正。
3. 该择时信号是技术环境过滤，不代表宏观判断或真实指数择时建议。
4. 输出不构成投资建议。

---

## 2026-06-14 11:40 — 新增 Historical Professional + AKQ 交叉组合回测

### 修改了哪些文件

- 修改：`scripts/backtest_akquant_factors.py`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`
- 更新：`docs/PROJECT_CONTEXT.md`

### 为什么修改

此前 AKQ 组合回测中的 professional 交叉组合使用当前 `outputs/professional_signals.csv` 静态标签套历史，只能作为静态切片观察，不能代表历史当日可交易信号。本次新增 historical professional rolling：每个历史截面只使用该日期及之前行情，重新计算 professional A/B/C/剔除标签，再与 AKQ 因子分层交叉回测。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py --historical-professional-backtest --cost-bps 10 --max-daily-return 0.3
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3
python scripts/backtest_akquant_factors.py --rolling-history
```

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 新增输出：
  - `outputs/historical_professional_akq_backtest.csv`
  - `outputs/historical_professional_akq_backtest.md`
  - `outputs/historical_professional_akq_backtest_status.json`
- 当前回测截面数：`31`
- 调仓日期范围：`2025-10-28 ~ 2026-06-11`
- 历史标签明细行数：`159383`
- 持仓收益审计行数：`6992`
- 异常单票日收益数量：`9`

### 是否影响旧流程

不影响旧流程。默认最新截面 forward return、`--rolling-history` 分组统计和原 `--portfolio-backtest` 已回归测试通过。新增模式只在显式传入 `--historical-professional-backtest` 时运行，不接入日报主流程，不修改 cron。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户。该功能只读取本地 CSV 并生成研究回测报告，不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。

### 重要限制

1. historical professional 标签为本地可回放近似口径，使用 RPS、均线、RSI、MACD、动量、成交额、回撤和波动风险。
2. 行业共振和指数市场环境尚未完整复刻，因此不能完全等同于正式 `scripts/professional_signal_engine.py`。
3. 异常单票收益默认按 `±30%` 阈值剔除。
4. 输出不构成投资建议。

---

## 2026-06-14 11:24 — AKQuant 组合回测新增异常收益审计与清洗

### 修改了哪些文件

- 修改：`scripts/backtest_akquant_factors.py`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

AKQuant 组合回测中出现 `+492%` 乃至更高的异常组合收益，排查发现本地行情缓存存在个别股票价格跳变，例如 `688669` 在 `2026-06-12` 从 `48.69` 跳到 `4841.00`，单票日收益约 `9842.49%`。这类样本不能参与可交易组合收益统计，因此新增持仓级收益审计和默认清洗口径。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10 --max-daily-return 0.3 --keep-abnormal
python scripts/backtest_akquant_factors.py --rolling-history
```

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 新增审计输出：`outputs/akquant_portfolio_backtest_audit.csv`
- 新增清洗报告：`outputs/akquant_portfolio_backtest_clean.md`
- 新增清洗状态：`outputs/akquant_portfolio_backtest_clean_status.json`
- 当前默认阈值：单票日收益超过 `±30%` 标记为 `abnormal_return`
- 当前审计行数：`6260`
- 当前异常单票日收益数量：`6`
- 默认口径：剔除异常单票日收益，不参与组合日收益均值。

### 是否影响旧流程

不影响旧流程。默认最新截面 forward return 和 `--rolling-history` 分组统计均已回归测试通过。组合回测仍只在显式传入 `--portfolio-backtest` 时运行，不接入日报主流程，不修改 cron。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户。该功能只读取本地 CSV 并生成研究审计报告，不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。

### 下一步建议

1. 后续可进一步追溯异常股票在 `full_market_recent_price_cache.csv` 中的原始来源，确认是否为单位、复权或接口字段异常。
2. 涉及 current professional 静态标签的组合仍不能作为历史可交易 professional 策略解释。

---

## 2026-06-14 11:06 — AKQuant rolling-history 新增可交易组合回测

### 修改了哪些文件

- 修改：`scripts/backtest_akquant_factors.py`
- 更新：`docs/CHANGELOG.md`
- 更新：`docs/project_health_check.md`

### 为什么修改

此前 AKQuant rolling-history 主要输出分组 forward return 统计，不能直接观察“每 5 个交易日调仓、Top 10/20 等权持有”的组合净值表现。本次新增 `--portfolio-backtest`，把历史截面 AKQ 因子重算结果升级为独立组合回测层。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py --portfolio-backtest --cost-bps 10
python scripts/backtest_akquant_factors.py --rolling-history
python scripts/backtest_akquant_factors.py
```

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- AKQ 组合回测输出：
  - `outputs/akquant_portfolio_backtest.csv`
  - `outputs/akquant_portfolio_backtest.md`
  - `outputs/akquant_portfolio_backtest_status.json`
- 当前组合回测截面数：`31`
- 调仓日期范围：`2025-10-28 ~ 2026-06-11`
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`

### 是否影响旧流程

不影响旧流程。默认最新截面 forward return 和 `--rolling-history` 分组统计均已回归测试通过；新增组合回测只在显式传入 `--portfolio-backtest` 时运行，不接入日报主流程，不修改 cron。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户。组合回测只读取本地 CSV 并生成研究报告，不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。

### 重要限制

1. AKQ 因子在每个历史截面重算，只使用该日及之前行情。
2. professional 标签来自当前 `professional_signals.csv` 静态切片，不能代表历史当日可交易 professional 信号。
3. ST、停牌、低成交额、涨停无法买入均为基于本地日线 CSV 的近似过滤。
4. 输出不构成投资建议。

---

## 2026-06-14 — AKQuant 因子验证新增历史滚动回放模式

### 修改了哪些文件

- 修改：`scripts/backtest_akquant_factors.py`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`
- 输出：`outputs/akquant_factor_rolling_forward_return.csv`
- 输出：`outputs/akquant_factor_rolling_forward_return.md`
- 输出：`outputs/akquant_factor_rolling_status.json`

### 为什么修改

原 AKQuant 因子 forward return 验证只使用最新截面。由于当前最新截面后尚无足够未来行情，统计结果为空。为验证 AKQ 因子在历史中的表现，本次新增历史滚动回放模式：在历史上每隔 5 个交易日重算一次 AKQ 分层，并统计后续真实收益。

### 本次如何处理

- 保留默认“最新截面 forward return”逻辑；
- 新增参数：

```bash
python scripts/backtest_akquant_factors.py --rolling-history
```

- 滚动模式：
  - 使用 `outputs/full_market_recent_price_cache.csv`；
  - 每隔 5 个交易日抽取一个历史截面；
  - 每个截面只使用该日期及之前行情计算 AKQ 因子；
  - 计算 `AKQ-A / AKQ-B / AKQ-C / AKQ-R`；
  - 统计未来 1/3/5/10/20 日收益、胜率、平均收益、中位数、最大亏损、样本数；
  - 统计交叉组合：
    - `AKQ-A 且 professional A/B`
    - `AKQ-A 但 professional 剔除`
    - `professional A 但 AKQ 非 A`
  - 交叉组合使用当前 `professional_signals.csv` 标签做静态切片，仅用于观察，不等同于历史可交易专业信号；
  - 不使用未来函数，不伪造未来数据。
- 为避免未复权价格或缓存异常跳变污染统计，未来收益低于 `-95%` 或高于 `500%` 的样本标记为异常并从收益统计中剔除，报告展示异常过滤数量。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py --rolling-history
```

滚动模式结果：

- 使用截面数：31；
- 明细样本行数：159383；
- 截面日期范围：`2025-10-28 ~ 2026-06-11`；
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`；
- 当前滚动样本中，按 5 日平均收益优先比较，表现最好交叉组合为：
  - `AKQ-A 但 professional 剔除`
  - 5 日平均收益：`5.55%`
  - 5 日胜率：`61.48%`
  - 样本数：270

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 滚动模式已产生可验证历史 forward return 样本；
- 最新截面模式仍可能因为缺少未来行情而为空，这是正常状态。

### 是否影响旧流程

不影响旧流程。没有接入 `scripts/daily_a_share_report.sh`，没有修改自动更新 cron，没有替代 `professional_signal_engine.py`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写 Sequoia-X SQLite 数据库。

---

## 2026-06-14 — 新增 AKQuant 因子未来收益验证

### 修改了哪些文件

- 新增：`scripts/backtest_akquant_factors.py`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`
- 输出：`outputs/akquant_factor_forward_return.csv`
- 输出：`outputs/akquant_factor_forward_return.md`
- 输出：`outputs/akquant_factor_forward_return_status.json`

### 为什么修改

AKQuant 独立因子层已经生成 `outputs/akquant_factor_scores.csv`，需要增加独立 forward return 验证，统计 AKQ 分层和专业信号交叉组合的后续表现。第一版仍不接日报主流程，不做组合交易或实盘下单。

### 本次如何处理

- 新增 `scripts/backtest_akquant_factors.py`：
  - 读取 `outputs/akquant_factor_scores.csv`；
  - 读取 `outputs/full_market_recent_price_cache.csv`；
  - 读取 `outputs/professional_signals.csv`；
  - 使用每只股票 `latest_date` 作为因子信号日；
  - 只有行情缓存中真实存在信号日之后第 N 个交易日时，才计算未来收益；
  - 按 `AKQ-A / AKQ-B / AKQ-C / AKQ-R` 统计未来 1/3/5/10/20 日收益；
  - 统计交叉组合：
    - `AKQ-A 且 professional A/B`
    - `AKQ-A 但 professional 剔除`
    - `professional A 但 AKQ 非 A`
  - 自动判断已有未来数据下哪个交叉组合表现最好；
  - 如果没有未来数据，报告明确说明，不伪造结果。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/backtest_akquant_factors.py
python scripts/backtest_akquant_factors.py
```

结果：

- 成功生成：
  - `outputs/akquant_factor_forward_return.csv`
  - `outputs/akquant_factor_forward_return.md`
  - `outputs/akquant_factor_forward_return_status.json`
- 当前 `factor_rows=5184`；
- 当前 `detail_rows=5184`；
- 因子信号日期范围：`2026-04-29 ~ 2026-06-12`；
- 行情缓存日期范围：`2025-07-28 ~ 2026-06-12`；
- 当前没有可用于未来收益验证的后续行情样本，报告已明确说明；
- 未判断最佳组合，因为交叉组合暂无未来行情样本。

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- AKQuant 因子分是当前最新截面，缓存中尚无截面之后的后续交易日，因此 forward return 暂为空。

### 是否影响旧流程

不影响旧流程。没有接入 `scripts/daily_a_share_report.sh`，没有修改自动更新 cron，没有替代 `professional_signal_engine.py`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写 Sequoia-X SQLite 数据库。

---

## 2026-06-13 — 新增 AKQuant 独立因子研究层

### 修改了哪些文件

- 新增：`scripts/akquant_env_check.py`
- 新增：`scripts/akquant_factor_adapter.py`
- 新增：`scripts/run_akquant_factor_research.sh`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`
- 输出：`outputs/akquant_env_status.json`
- 输出：`outputs/akquant_env_report.md`
- 输出：`outputs/akquant_factor_scores.csv`
- 输出：`outputs/akquant_factor_report.md`
- 输出：`outputs/akquant_factor_status.json`

### 为什么修改

接入 AKQuant 的第一阶段只做独立因子研究层，不接日报主流程、不替代 `professional_signal_engine.py`，也不触碰自动更新 cron。目标是基于当前主行情缓存形成一套可对照专业信号的多因子研究输出。

### 本次如何处理

- `scripts/akquant_env_check.py`：
  - 检查 `repos/akquant` 是否存在；
  - 检查当前项目 Python 和 `repos/akquant/.venv/bin/python` 是否可 import `akquant`；
  - 输出环境状态和 Markdown 报告。
- `scripts/akquant_factor_adapter.py`：
  - 读取 `outputs/full_market_recent_price_cache.csv`；
  - 计算 20 日动量、60 日动量、RPS20、RPS60、20 日波动率、20 日回撤、近 20 日成交额流动性、均线趋势和风险扣分；
  - 输出 `akquant_factor_score`，满分 100；
  - 分层为 `AKQ-A`、`AKQ-B`、`AKQ-C`、`AKQ-R`；
  - 与 `outputs/professional_signals.csv` 做交叉验证；
  - 若 `outputs/final_watchlist.csv` 存在，则补充观察池层级和候选分。
- `scripts/run_akquant_factor_research.sh`：
  - 一键运行环境检查和因子适配器。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python -m py_compile scripts/akquant_env_check.py scripts/akquant_factor_adapter.py
bash -n scripts/run_akquant_factor_research.sh
scripts/run_akquant_factor_research.sh
```

结果：

- AKQuant 仓库存在；
- 当前项目 `.venv` 未安装 `akquant`；
- `repos/akquant/.venv/bin/python` 可 import `akquant==0.2.41`；
- 因子研究成功计算 5184 只股票；
- 当前因子截面日期：`2026-06-11`；
- 分层统计：
  - `AKQ-A`：62
  - `AKQ-B`：496
  - `AKQ-C`：478
  - `AKQ-R`：4148
- AKQ-A 与专业 A 级重合数量：2；
- AKQ-A/B 与专业 A/B 重合数量：122。

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- AKQuant 因子层只读本地 CSV，不写任何行情库。

### 是否影响旧流程

不影响旧流程。第一版没有接入 `scripts/daily_a_share_report.sh`，没有修改自动更新 cron，没有替代 `scripts/professional_signal_engine.py`。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写 Sequoia-X SQLite 数据库。

---

## 2026-06-13 — 新增收盘后自动尝试流水线与多时段 cron

### 修改了哪些文件

- 新增：`scripts/after_close_auto_pipeline.sh`
- 新增：`scripts/install_after_close_cron.sh`
- 新增：`scripts/uninstall_after_close_cron.sh`
- 修改：`scripts/update_market_daily_fast.py`
- 修改：`docs/DAILY_AUTO_RUN.md`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`

### 为什么修改

baostock 是当前最稳行情源，但逐只股票更新较慢。晚上人工等待全市场补齐会影响复盘节奏，因此新增收盘后多时段自动尝试机制：数据源未更新时自动退出，数据完整后自动生成日报和回测结果，并在已有 Telegram 配置时发送完成通知。

### 本次如何处理

- `scripts/update_market_daily_fast.py` 新增 `--only-missing-target-date`：
  - 必须配合 `--target-date`；
  - 只补目标日期缺失股票；
  - 断点续传时只跳过已经成功更新到目标日期的股票；
  - 返回其他日期数据时不会计入目标日补缺结果。
- 新增 `scripts/after_close_auto_pipeline.sh`：
  - 自动激活 `.venv`；
  - 用 baostock 单股探测目标交易日是否可用；
  - 目标日期不可用时写日志后退出；
  - 目标日期可用时运行 baostock 目标日补缺；
  - 更新后检查 `outputs/data_freshness.json`；
  - 只有目标日期覆盖达到 4500 或当前股票池 85% 以上才生成日报；
  - RQAlpha / 本地组合回测失败不会中断主流程；
  - 生成 `outputs/after_close_auto_status.json` 防止同一目标日重复生成报告；
  - 支持 `--force` 强制重跑。
- 新增 Telegram 完成通知：
  - 仅在 `config/telegram.env` 存在且 token/chat id 已配置时发送；
  - 通知内容只说明观察池/研究报告已生成；
  - 不发送交易建议，不出现“买入”指令。
- 新增多时段 cron 管理脚本：
  - `scripts/install_after_close_cron.sh` 安装 15:40、16:30、17:30、18:30、20:00 五次尝试；
  - `scripts/uninstall_after_close_cron.sh` 删除 `A_SHARE_AFTER_CLOSE_START` 到 `A_SHARE_AFTER_CLOSE_END` 标记块；
  - 保留用户其他 crontab。

### 如何测试

已运行语法检查：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
bash -n scripts/after_close_auto_pipeline.sh
bash -n scripts/install_after_close_cron.sh
bash -n scripts/uninstall_after_close_cron.sh
python -m py_compile scripts/update_market_daily_fast.py
```

已用限制规模做最小闭环测试：

```bash
AFTER_CLOSE_UPDATE_LIMIT=1 scripts/after_close_auto_pipeline.sh --target-date 2026-06-12 --force
```

结果：

- baostock 探测最大日期为 `2026-06-12`；
- 目标日期可返回；
- 仅补 1 只缺失股票；
- `scripts/check_data_freshness.py` 正常运行；
- 目标日期覆盖为 109 只股票，低于阈值 4406；
- 流水线按预期停止，未生成日报。

### 当前数据状态

- 主行情来源：`outputs/full_market_recent_price_cache.csv`
- 最新有效全市场日期仍按覆盖率判断，不会把部分股票日期误判为完整日期。
- 当前测试只补了 1 只缺失股票，未触发正式日报生成。

### 是否影响旧流程

兼容旧流程。普通手动日常流水线仍可用；新增 after-close 脚本是独立入口。`daily_a_share_report.sh` 未改为强依赖 RQAlpha 或 Telegram 完成通知。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不写 Sequoia-X SQLite 数据库。

### 下一步建议

1. 收盘后先用 `scripts/after_close_auto_pipeline.sh --target-date YYYY-MM-DD --force` 手动跑通一次。
2. 手动确认日志和报告后，再运行 `scripts/install_after_close_cron.sh` 安装多时段自动尝试。

---

## 2026-06-13 — 新增 Eastmoney Direct 快照源并调整极速源优先级

### 修改了哪些文件

- 修改：`scripts/update_market_daily_fast.py`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/DAILY_AUTO_RUN.md`
- 修改：`docs/project_health_check.md`
- 输出：`outputs/eastmoney_direct_snapshot_status.json`
- 输出：`outputs/eastmoney_direct_snapshot_report.md`

### 为什么修改

AkShare 快照依赖东方财富接口，但当前本机 AkShare 路径出现 `ConnectionError / RemoteDisconnected`。同时 `curl -I https://82.push2.eastmoney.com` 返回 404 只能说明根路径无资源，并不代表 push2 API 不可用。因此新增不依赖 AkShare 的 Eastmoney direct 快速源，直接用 `requests` 访问 push2 clist API。

### 本次如何处理

- `scripts/update_market_daily_fast.py` 的 `--source` 新增 `eastmoney`：
  - `--source auto`：Eastmoney direct → AkShare → baostock；
  - `--source eastmoney`：只运行 Eastmoney direct；失败后只有在未传 `--no-fallback` 时才 fallback 到 baostock；
  - `--source akshare`：只测试 AkShare，失败不自动 fallback；
  - `--source baostock`：只跑 baostock 增量。
- 新增 `fetch_eastmoney_direct_snapshot()`：
  - 使用 `requests.Session()` 直连东方财富 push2 API；
  - 设置 `trust_env=False`；
  - 传入 `proxies={"http": None, "https": None}`；
  - 清理 `HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy`、`ALL_PROXY`、`all_proxy`；
  - 添加浏览器 `User-Agent`、`Referer`、`Accept-Language`；
  - 支持分页；
  - 依次尝试：
    - `https://82.push2.eastmoney.com/api/qt/clist/get`
    - `https://push2.eastmoney.com/api/qt/clist/get`
    - `http://82.push2.eastmoney.com/api/qt/clist/get`
    - `http://push2.eastmoney.com/api/qt/clist/get`
  - 请求字段包含 `f12/f14/f2/f17/f15/f16/f5/f6/f3/f18`。
- 快照日期处理：
  - 如果传入 `--target-date`，按用户 target-date 标记，并在报告中说明快照源未必提供明确交易日期，适合收盘后人工确认使用；
  - 如果没有 `--target-date`，工作日 15:30 后才用当天作为 `close_snapshot_candidate`；
  - 非交易时段或周末尝试 baostock probe 推断；
  - 无法确认日期时不写入主缓存。
- 新增输出：
  - `outputs/eastmoney_direct_snapshot_status.json`
  - `outputs/eastmoney_direct_snapshot_report.md`
- 报告包含：
  - Eastmoney direct 是否成功；
  - 请求 host；
  - 请求耗时；
  - 返回股票数量；
  - 有效股票数量；
  - 字段映射；
  - 快照日期来源；
  - 是否写入主缓存；
  - 是否 fallback；
  - fallback 到哪个源；
  - 失败原因和 traceback 摘要。

### 当前验证

已运行：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source eastmoney --target-date 2026-06-12 --no-proxy --no-fallback --days 3 --resume
```

当前本机 Eastmoney direct 四个 host 均返回 `RemoteDisconnected`，脚本已生成报告，且因为 `--no-fallback` 未进入 baostock。

已运行 auto fallback 安全测试：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source auto --target-date 2026-06-12 --no-proxy --days 3 --resume --limit 1 --akshare-timeout 5
```

结果：

- Eastmoney direct 失败；
- AkShare 超时；
- 最后 fallback 到 baostock；
- 因测试带 `--limit 1`，只补 1 只股票，避免全市场慢跑。

### 当前边界

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不清空 `outputs/full_market_recent_price_cache.csv`；
- 新数据合并旧缓存；
- 不伪造行情日期；
- 快照不能确认日期时不强行写入主缓存；
- 不构成投资建议。

---

## 2026-06-13 — 修复 AkShare 强制模式误 fallback，并新增 no-proxy / no-fallback

### 修改了哪些文件

- 修改：`scripts/update_market_daily_fast.py`
- 修改：`docs/CHANGELOG.md`

### 为什么修改

用户运行 `python scripts/update_market_daily_fast.py --source akshare --days 3 --resume` 时，即使 AkShare 失败也会 fallback 到 baostock，导致脚本重新进入逐只股票慢速更新。强制 AkShare 测试模式应只测试 AkShare，失败后写报告退出，不能自动进入 baostock。

同时，AkShare / 东方财富请求仍可能继承代理环境，用户即使手动 unset 后仍遇到 `ProxyError`，需要提供脚本级 `--no-proxy` 清理和诊断。

### 本次如何处理

- 新增参数：
  - `--no-proxy`
  - `--no-fallback`
- `--source akshare` 行为改为强制 AkShare 模式：
  - 只测试 AkShare；
  - AkShare 失败后生成报告并退出；
  - 不 fallback 到 baostock；
  - 不进入逐只股票 baostock 更新；
  - 如果 AkShare 未提供交易日期，也不使用 baostock 探测推断日期。
- `--source auto` 行为：
  - 先尝试 AkShare；
  - AkShare 成功则使用 AkShare；
  - AkShare 失败且未传 `--no-fallback` 时才 fallback 到 baostock；
  - 如果传入 `--no-fallback`，则不 fallback。
- `--source baostock` 行为：
  - 只使用 baostock 原逐只股票增量逻辑。
- `--no-proxy` 行为：
  - AkShare 请求子进程清除 `HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy`、`ALL_PROXY`、`all_proxy`；
  - 尽量 patch `requests.Session`，让新建 session 的 `trust_env=False`；
  - AkShare / 东方财富接口优先不走代理。
- `outputs/akshare_latest_snapshot_report.md` 现在写明：
  - 检测到哪些代理环境变量；
  - 是否启用 `--no-proxy`；
  - 是否启用 `--no-fallback`；
  - AkShare 是否成功；
  - AkShare 失败原因；
  - 是否 fallback 到 baostock；
  - `source=akshare` 时明确“强制 AkShare 模式，不 fallback baostock”。
- 终端输出现在会显示：
  - 当前 source 模式；
  - 是否 no-proxy；
  - 是否 no-fallback；
  - AkShare 成功/失败；
  - 是否进入 baostock fallback。

### 已验证

强制 AkShare 模式测试：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source akshare --no-proxy --no-fallback --days 3 --resume --akshare-timeout 5
```

结果：

- AkShare 超时后直接写报告退出；
- 未进入 baostock fallback；
- `cache_written=False`；
- `new_row_count=0`；
- 终端输出“强制 AkShare 模式，不 fallback baostock”；
- 报告中代理环境变量为空，且标记 `fallback_to_baostock=false`。

auto 模式 fallback 测试：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source auto --no-proxy --days 3 --resume --limit 1 --akshare-timeout 5
```

结果：

- AkShare 超时后进入 baostock fallback；
- 测试使用 `--limit 1`，避免全市场慢跑。

### 当前边界

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不清空主缓存；
- AkShare 失败不会伪造行情日期。

---

## 2026-06-13 — 日常极速更新新增 AkShare / 东方财富全市场快照优先模式

### 修改了哪些文件

- 修改：`scripts/update_market_daily_fast.py`
- 修改：`scripts/auto_daily_a_share_pipeline.sh`
- 新增：`scripts/run_daily_fast_update_and_report.sh`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/DAILY_AUTO_RUN.md`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`
- 输出：`outputs/akshare_latest_snapshot_status.json`
- 输出：`outputs/akshare_latest_snapshot_report.md`

### 为什么修改

上一版极速日常更新虽然只补最近 3 天，但仍然需要逐只股票调用 baostock。全市场约 5170 只股票会产生 5170 次请求，日常运行仍偏慢。本次新增 AkShare / 东方财富全市场快照优先路径，力争把日常最新行情更新压缩为一次快照请求。

### 本次如何处理

- `scripts/update_market_daily_fast.py` 新增 `--source` 参数：
  - `--source auto`：默认，先尝试 AkShare，失败或日期不满足时 fallback 到 baostock；
  - `--source akshare`：优先使用 AkShare 快照，失败时仍写清报告并按兜底逻辑处理；
  - `--source baostock`：保留原逐只股票 baostock 增量更新逻辑。
- AkShare 路径优先调用 `stock_zh_a_spot_em`。
- 自动识别 AkShare 字段：
  - 代码、名称、最新价、今开、最高、最低、成交量、成交额、涨跌幅、日期。
- 输出兼容 `outputs/full_market_recent_price_cache.csv` 的字段：
  - `stock_code,date,open,high,low,close,volume,amount,adjust_flag,source,updated_at`
- AkShare 快照不会使用系统日期硬填行情日期。
- 如果 AkShare 返回中没有明确交易日期，脚本会用 baostock 探测最大日期谨慎推断，并在报告里写明。
- 如果 AkShare 是盘中数据，报告标记 `intraday_snapshot`，不得当作正式收盘日线。
- 如果当前时间在 15:30 后且覆盖全市场，报告可标记 `close_snapshot_candidate`，但仍说明来源是东方财富快照。
- 新增 AkShare 子进程超时保护，避免东方财富接口卡住拖死主流程；默认 `--akshare-timeout 45`。
- 如果 AkShare 失败或不可用，会写入：
  - `outputs/akshare_latest_snapshot_status.json`
  - `outputs/akshare_latest_snapshot_report.md`
- `outputs/daily_fast_update_report.md` 增加：
  - 本次使用数据源；
  - AkShare 拉取耗时；
  - baostock 拉取耗时；
  - 总耗时；
  - fallback 状态；
  - AkShare 一次性更新成功时明确“本次未逐只调用 baostock”。
- 新增 `scripts/run_daily_fast_update_and_report.sh`，默认执行：

```bash
python scripts/update_market_daily_fast.py --source auto --days 3 --resume
python scripts/check_data_freshness.py
```

- 修改 `scripts/auto_daily_a_share_pipeline.sh`，日常流水线中的极速更新命令改为：

```bash
python scripts/update_market_daily_fast.py --source auto --days 3 --resume
```

### 当前验证

已运行语法检查：

```bash
.venv/bin/python -m py_compile scripts/update_market_daily_fast.py
bash -n scripts/run_daily_fast_update_and_report.sh scripts/auto_daily_a_share_pipeline.sh
```

已用安全参数验证 AkShare 失败 fallback 路径：

```bash
.venv/bin/python scripts/update_market_daily_fast.py --source akshare --days 3 --resume --limit 1 --akshare-timeout 10
```

当前本机 AkShare / 东方财富请求遇到代理连接失败，报告已记录 `ProxyError`，并 fallback 到 baostock。因为测试使用 `--limit 1`，只补了 1 只股票，未触发全市场逐只慢跑。

### 当前边界

- 不修改 Sequoia-X 核心代码；
- 不写入 Sequoia-X SQLite 数据库；
- 不接自动交易；
- 不做实盘下单；
- 不清空主缓存；
- 新数据必须合并旧缓存；
- 不伪造行情日期；
- AkShare 用于日常最新快照快速更新；
- baostock 用于 AkShare 失败兜底和历史补齐；
- `scripts/update_full_market_baostock.py` 仍用于全量历史重建。

---

## 2026-06-13 — 新增极速日常增量更新器、一键日常流水线和 cron 管理脚本

### 修改了哪些文件

- 新增：`scripts/update_market_daily_fast.py`
- 修改：`scripts/check_data_freshness.py`
- 新增：`scripts/auto_daily_a_share_pipeline.sh`
- 新增：`scripts/install_daily_cron.sh`
- 新增：`scripts/uninstall_daily_cron.sh`
- 新增：`docs/DAILY_AUTO_RUN.md`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/CHANGELOG.md`
- 修改：`docs/project_health_check.md`

### 为什么修改

全市场缓存已扩展到可支持 MA60、RPS120、专业信号、未来收益验证和本地组合回测。日常维护不应每天运行 `update_full_market_baostock.py --refresh-cache --days 320` 重建历史窗口；更合理的方式是只补最近 3 天数据，并与旧缓存合并，保留历史窗口。

### 本次如何处理

- 新增 `scripts/update_market_daily_fast.py`：
  - 默认 `--days 3`；
  - 支持 `--days`、`--target-date`、`--resume`、`--retry-failed`、`--limit`、`--sleep`；
  - 优先从 `outputs/full_market_recent_price_cache.csv` 自动识别股票池；
  - `data/stock_basic_cache.csv` 和 `outputs/stock_basic_cache.csv` 只作为辅助补充，不存在也不失败；
  - 使用 baostock 未复权价格 `adjustflag=3`；
  - 先探测 `sh.600000`、`sz.000001`、`sh.000001` 最近 5 天，判断 baostock 当前最大可用日期；
  - 如果 baostock 最大日期不晚于本地最新有效全市场日期，且未指定 `--target-date`，则跳过全市场请求；
  - 增量数据与旧缓存合并，按 `stock_code + date` 去重，新数据覆盖旧数据；
  - 保留至少最近 220 个交易日或最近 320 个自然日；
  - 写主缓存前先生成备份，写入使用临时文件替换，避免失败时写坏主缓存；
  - 最新有效全市场日期标准为覆盖股票数达到 `4500` 或当前股票池 `85%`；
  - 输出 `outputs/daily_fast_update_status.json`、`outputs/daily_fast_update_report.md`、`outputs/daily_fast_update_failed.csv`、`outputs/baostock_latest_probe.json`、`outputs/baostock_latest_probe.md`。

- 修改 `scripts/check_data_freshness.py`：
  - 保留原有数据库和缓存新鲜度功能；
  - 独立全市场缓存最新有效日期改用 `4500` 或当前股票池 `85%` 的覆盖标准；
  - 明确区分缓存最大日期、缓存最新有效全市场日期、最大日期覆盖股票数、有效日期覆盖股票数、Sequoia-X 数据库最新有效日期；
  - 输出最近 10 个日期覆盖股票数量表到 `outputs/data_freshness.md` 和 `outputs/data_freshness.json`。

- 新增 `scripts/auto_daily_a_share_pipeline.sh`：
  - cd 到项目根目录；
  - 激活 `.venv`；
  - 创建 `logs/`；
  - 写日志到 `logs/auto_daily_a_share_YYYY-MM-DD.log`；
  - 依次运行极速日常更新、数据新鲜度检查、跳过 Telegram 的完整日报、RQAlpha / 本地组合回测 pipeline；
  - RQAlpha / 本地组合回测失败只写日志，不中断主流程；
  - 最后输出日志、极速更新报告、数据新鲜度报告、Word 日报、RQAlpha 报告和本地组合回测报告路径。

- 新增 `scripts/install_daily_cron.sh` 和 `scripts/uninstall_daily_cron.sh`：
  - 默认每天 20:00 执行 `/bin/bash /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/scripts/auto_daily_a_share_pipeline.sh`；
  - 使用 `A_SHARE_DAILY_PIPELINE_START` / `A_SHARE_DAILY_PIPELINE_END` 标记；
  - 安装时保留用户已有 crontab，若已有同名任务则先删除旧标记块；
  - 卸载时只删除标记块，保留其他 crontab；
  - 本次只创建脚本，没有自动安装 crontab。

- 新增 `docs/DAILY_AUTO_RUN.md`：
  - 说明如何手动运行极速日常更新；
  - 说明如何运行完整日常流水线；
  - 说明如何安装、查看、卸载 crontab；
  - 说明 Mac 必须开机联网，深度睡眠时 cron 可能不会执行；
  - 明确全量更新脚本用于重建历史缓存，极速更新脚本用于日常补最近 3 天。

### 当前边界

- 当前主行情源仍是 `outputs/full_market_recent_price_cache.csv`。
- 当前价格口径仍是 baostock 未复权价格，`adjustflag=3`。
- 日常极速更新不会清空旧缓存，不会把主缓存覆盖成只有最近 3 天。
- 如果数据源当天未更新，不伪造最新日期。
- 如果某日期只有少量股票覆盖，不判定为最新有效全市场日期。
- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X SQLite 数据库。
- 不接自动交易，不做实盘下单，不调用真实账户。

### 测试命令

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python scripts/update_market_daily_fast.py --days 3 --resume --limit 5
python scripts/check_data_freshness.py
bash -n scripts/auto_daily_a_share_pipeline.sh scripts/install_daily_cron.sh scripts/uninstall_daily_cron.sh
```

完整流水线手动测试：

```bash
scripts/auto_daily_a_share_pipeline.sh
```

---

## 2026-06-13 — 增强 RQAlpha bundle 诊断，并新增本地 CSV 简化组合回测替代验证

### 修改了哪些文件

- 修改：`scripts/rqalpha_env_setup.py`
- 新增：`scripts/local_signal_portfolio_backtest.py`
- 修改：`scripts/run_rqalpha_backtest_pipeline.sh`
- 修改：`scripts/daily_a_share_report.sh`
- 修改：`docs/RQALPHA_LOCAL_BUNDLE_PLAN.md`
- 修改：`docs/project_health_check.md`
- 修改：`docs/CHANGELOG.md`
- 输出：`outputs/rqalpha_env_setup_status.json`
- 输出：`outputs/rqalpha_env_setup_report.md`
- 输出：`outputs/local_signal_portfolio_backtest.csv`
- 输出：`outputs/local_signal_portfolio_backtest.md`
- 输出：`outputs/local_signal_portfolio_backtest_status.json`

### 为什么修改

当前 RQAlpha 适配层已经能生成策略、配置和状态报告，但本地 bundle 不可用，尚不能实际运行 RQAlpha 回测。本次增强目标是把 bundle 获取失败原因诊断清楚，并在官方 bundle 暂不可用时提供一个明确标注的本地 CSV 简化组合回测替代验证。

### 本次如何处理

- 增强 `scripts/rqalpha_env_setup.py`：
  - 明确检查 `~/.rqalpha/bundle`、`/Users/chenliangyuan/.rqalpha/bundle`、`data/rqalpha_bundle` 和 `RQALPHA_BUNDLE_PATH`；
  - 检查 `127.0.0.1:7897` 与 `127.0.0.1:7890` 代理端口连通性；
  - 尝试并记录：
    - `python -m rqalpha update-bundle`
    - `rqalpha update-bundle`
    - `python -m rqalpha download-bundle`
    - `rqalpha download-bundle`
  - 对 `update-bundle` 分别尝试无代理、`7897` 代理、`7890` 代理；
  - 每次命令设置 timeout，默认 `90` 秒，可通过 `RQALPHA_UPDATE_BUNDLE_TIMEOUT` 临时调整；
  - 将命令、返回码、stdout 前 1000 字、stderr 前 1000 字、失败分类写入 JSON 和 Markdown；
  - 失败分类包括：网络失败、命令不存在、权限不足、数据源不可访问、RQAlpha 版本不支持该命令、未知错误；
  - 修正 timeout 时 stdout/stderr 可能为 bytes 导致 JSON 写入失败的问题。

- 新增 `scripts/local_signal_portfolio_backtest.py`：
  - 读取 `outputs/professional_signals.csv` 和 `outputs/full_market_recent_price_cache.csv`；
  - 优先使用 A 级重点观察股，A 级不足时用 B 级补足，最多 10 只；
  - 使用最近 60 个自然日或缓存可用区间；
  - 每 5 个交易日等权调仓；
  - 缺数据股票跳过；
  - 输出组合累计收益、最大回撤、日收益均值、日收益波动、简易夏普和持仓股票池；
  - 明确写明：这是本地 CSV 简化组合回测，不是 RQAlpha 回测，不构成投资建议，不做自动交易。

- 修改 `scripts/run_rqalpha_backtest_pipeline.sh`：
  - 先运行 RQAlpha 环境检测；
  - 再运行 RQAlpha adapter；
  - 如果 RQAlpha 未实际运行成功，则自动运行本地 CSV 简化组合回测；
  - 最后提示 RQAlpha 是否实际运行、本地简化回测是否生成、报告路径。

- 修改 `scripts/daily_a_share_report.sh`：
  - 保留 RQAlpha 弱依赖逻辑；
  - RQAlpha 失败不影响日报；
  - 如果 RQAlpha 未实际运行且本地简化回测报告存在，则追加 `## 本地信号组合简化回测`；
  - 章节中明确说明这不是 RQAlpha 回测，不构成投资建议，不做自动交易。

### 当前检测结果

- `rqalpha==6.1.5` 可 import。
- `python -m rqalpha --help` 可用。
- `rqalpha --help` 可用。
- `127.0.0.1:7897` 可连接，`127.0.0.1:7890` 不可连接。
- `update-bundle` 路径仍提示缺少 `rqdatac`，归类为“数据源不可访问”。
- `download-bundle` 可触发官方下载流程，但本次测试在限定 timeout 内未完成，归类为“网络失败”。
- 当前 bundle 仍不可用，因此没有实际运行 RQAlpha 回测，也没有伪造 RQAlpha 结果。
- 本地 CSV 简化组合回测已生成：
  - `outputs/local_signal_portfolio_backtest.csv`
  - `outputs/local_signal_portfolio_backtest.md`
  - `outputs/local_signal_portfolio_backtest_status.json`

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
scripts/run_rqalpha_backtest_pipeline.sh
open outputs/rqalpha_env_setup_report.md
open outputs/rqalpha_backtest_report.md
open outputs/local_signal_portfolio_backtest.md
```

单独运行：

```bash
python scripts/rqalpha_env_setup.py
python scripts/rqalpha_signal_backtest_adapter.py
python scripts/local_signal_portfolio_backtest.py
```

### 是否影响旧流程

不会破坏旧日报主流程。RQAlpha 与本地简化组合回测均为弱依赖；失败只写入报告，不中断日报生成。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不连接券商接口，不写入 Sequoia-X 数据库，不修改 Sequoia-X 核心代码，不接 Telegram 额外推送。

---

## 2026-06-12 22:57 — 增强 RQAlpha 环境检测、回测适配器、一键 pipeline，并弱接入日报

### 修改了哪些文件

- 新增：`scripts/rqalpha_env_setup.py`
- 修改：`scripts/rqalpha_signal_backtest_adapter.py`
- 新增：`scripts/run_rqalpha_backtest_pipeline.sh`
- 修改：`scripts/daily_a_share_report.sh`
- 新增：`docs/RQALPHA_LOCAL_BUNDLE_PLAN.md`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/CHANGELOG.md`
- 输出：`outputs/rqalpha_env_setup_status.json`
- 输出：`outputs/rqalpha_env_setup_report.md`
- 输出：`outputs/rqalpha_backtest_status.json`
- 输出：`outputs/rqalpha_backtest_report.md`
- 输出：`outputs/rqalpha_signal_strategy.py`
- 输出：`outputs/rqalpha_backtest_config.yml`
- 输出：`outputs/a_share_daily_report_2026-06-12.md`
- 输出：`outputs/a_share_daily_report_2026-06-12.docx`

### 为什么修改

上一版 RQAlpha adapter 已能生成策略和配置，但本地缺少 `/Users/chenliangyuan/.rqalpha/bundle`，无法实际回测。本次需要一次性增强环境检测、自动尝试 `update-bundle`、强化 adapter 的股票池过滤和结果解析，并把 RQAlpha 状态以弱依赖方式加入日报。

### 本次如何处理

- 新增 `scripts/rqalpha_env_setup.py`：
  - 检查当前 Python 环境；
  - 检查 `rqalpha==6.1.5` 是否可 import；
  - 检查 `python -m rqalpha --help`；
  - 检查 `rqalpha --help`；
  - 检查默认 bundle 路径 `/Users/chenliangyuan/.rqalpha/bundle`；
  - 检查环境变量 `RQALPHA_BUNDLE_PATH`；
  - 检查项目内 `outputs/full_market_recent_price_cache.csv`；
  - 依次尝试：
    - 无代理：`python -m rqalpha update-bundle`
    - `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY=http://127.0.0.1:7897`
    - `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY=http://127.0.0.1:7890`
  - 每次命令都有 timeout；
  - 以 bundle 是否真正可用作为最终成功标准，不把 returncode=0 但缺 `rqdatac` 的情况判定为成功。

- 增强 `scripts/rqalpha_signal_backtest_adapter.py`：
  - 继续读取 `outputs/professional_signals.csv`；
  - 优先使用 A 级重点观察股票；
  - A 级可用股票不足 5 只时用 B 级普通观察补足；
  - 最多选择 10 只股票；
  - 过滤北交所或暂不支持市场、ST、最新日缺行情、成交量/成交额为 0、OHLC 明显异常股票；
  - 支持代码转换：
    - `000/001/002/003/300/301` → `.XSHE`
    - `600/601/603/605/688` → `.XSHG`
  - `start_date` 使用缓存最新交易日往前 60 个自然日，且不早于缓存最早日；
  - `end_date` 使用全市场缓存最新交易日；
  - 缺 bundle 时不运行回测，并清理旧的 `rqalpha_backtest_result.csv`、`rqalpha_backtest_summary.json`、`rqalpha_backtest_result.pkl`，避免误读旧结果；
  - 如果 bundle 后续可用，会尝试真实 RQAlpha 回测；
  - 回测成功后尝试解析结果 pickle，输出 `outputs/rqalpha_backtest_result.csv` 和 `outputs/rqalpha_backtest_summary.json`；
  - 解析失败时只写明结果文件路径和失败原因，不伪造指标。

- 生成的 `outputs/rqalpha_signal_strategy.py`：
  - 顶部明确：
    - 仅本地历史回测；
    - 不构成投资建议；
    - 不做自动交易；
    - 不做实盘下单；
  - 股票池写在策略文件内部；
  - `init(context)` 设置 `context.stock_pool`、`context.rebalance_days=5`、`context.day_count=0`；
  - `handle_bar` 每 5 个交易日调仓；
  - 使用 `order_target_percent` 做等权配置；
  - 跳过 bar 不存在、不可交易、停牌、成交量为 0、涨跌停附近标的；
  - 不使用未来函数，不读取未来行情。

- 新增 `scripts/run_rqalpha_backtest_pipeline.sh`：
  - cd 到项目根目录；
  - 激活 `.venv`；
  - 运行 `scripts/rqalpha_env_setup.py`；
  - 运行 `scripts/rqalpha_signal_backtest_adapter.py`；
  - 尝试打开 `outputs/rqalpha_env_setup_report.md` 和 `outputs/rqalpha_backtest_report.md`；
  - 已执行 `chmod +x`。

- 修改 `scripts/daily_a_share_report.sh`：
  - 在专业信号后运行 `scripts/backtest_professional_signals.py`，并明确这是 pandas forward return，不等同于 RQAlpha 回测；
  - 随后尝试运行 `scripts/rqalpha_signal_backtest_adapter.py`；
  - RQAlpha 失败或 bundle 缺失只写日志和状态报告，不中断日报；
  - 若 `outputs/rqalpha_backtest_report.md` 存在，则追加到日报 `## RQAlpha 信号组合回测` 章节；
  - 不接 Telegram 额外推送。

- 新增 `docs/RQALPHA_LOCAL_BUNDLE_PLAN.md`：
  - 说明如果官方 bundle 不可用，未来如何评估把 `outputs/full_market_recent_price_cache.csv` 转为 RQAlpha 本地 bundle；
  - 明确第一版暂不实现；
  - 明确普通 CSV 不能直接伪装成完整 RQAlpha bundle；
  - 列出日线格式、instrument 元数据、交易日历、复权因子、停牌/涨跌停、benchmark、数据一致性验证等必需工作。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python -m py_compile scripts/rqalpha_env_setup.py scripts/rqalpha_signal_backtest_adapter.py
bash -n scripts/daily_a_share_report.sh scripts/run_rqalpha_backtest_pipeline.sh
chmod +x scripts/run_rqalpha_backtest_pipeline.sh
.venv/bin/python scripts/rqalpha_env_setup.py
.venv/bin/python scripts/rqalpha_signal_backtest_adapter.py
scripts/run_rqalpha_backtest_pipeline.sh
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

验证结果：

- `rqalpha==6.1.5` 可 import。
- `python -m rqalpha --help` 可用。
- `rqalpha --help` 可用。
- `outputs/full_market_recent_price_cache.csv` 当前：
  - 行数：`1086924`
  - 股票数：`5175`
  - 日期范围：`2025-07-28 ~ 2026-06-11`
  - 最新日覆盖股票数：`5160`
- 三次 `update-bundle` 均输出：

```text
rqdatac is required to update bundle. you can visit https://www.ricequant.com/welcome/rqdata to get rqdatac, or use "rqalpha download-bundle" to download monthly updated bundle.
```

- 虽然 RQAlpha 命令返回码为 0，但 bundle 仍不存在，因此判定 `update-bundle` 未真正成功。
- 当前 `/Users/chenliangyuan/.rqalpha/bundle` 仍不可用。
- adapter 生成策略和配置，但未实际运行 RQAlpha 回测。
- 当前没有生成 `outputs/rqalpha_backtest_result.csv`、`outputs/rqalpha_backtest_summary.json`、`outputs/rqalpha_backtest_result.pkl`，避免伪造回测结果。
- 日报主流程已用 `SKIP_TELEGRAM=1` 跑通，生成：
  - `outputs/a_share_daily_report_2026-06-12.md`
  - `outputs/a_share_daily_report_2026-06-12.docx`
- 日报包含 `## RQAlpha 信号组合回测` 章节，并明确 bundle 未配置、未实际运行回测。

### 当前数据状态

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前价格口径仍是：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- 当前全市场缓存最新交易日：`2026-06-11`
- 当前 RQAlpha bundle：未配置，未可用
- 当前 RQAlpha adapter：可生成策略、配置、报告和状态；缺 bundle 时不实际回测
- 本次不写入 Sequoia-X 数据库。

### 是否影响旧流程

有增强但不破坏旧流程：

- 日报现在会弱依赖运行 RQAlpha adapter。
- RQAlpha 失败、bundle 缺失、回测失败都不会中断日报。
- 不修改 Telegram 发送逻辑，不新增 Telegram 推送。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不连接券商交易接口，不接 Telegram。

### 下一步建议

1. 如果需要真实 RQAlpha 回测，先合法配置 `rqdatac` 或下载官方 bundle。
2. bundle 可用后重新运行：

```bash
scripts/run_rqalpha_backtest_pipeline.sh
```

3. 若官方 bundle 持续不可用，再按 `docs/RQALPHA_LOCAL_BUNDLE_PLAN.md` 单独设计本地 bundle 转换，不要把普通 CSV 直接伪装成 RQAlpha bundle。

---

## 2026-06-12 22:40 — 新增独立 RQAlpha 信号组合回测适配层

### 修改了哪些文件

- 新增：`scripts/rqalpha_signal_backtest_adapter.py`
- 输出：`outputs/rqalpha_signal_strategy.py`
- 输出：`outputs/rqalpha_backtest_config.yml`
- 输出：`outputs/rqalpha_backtest_report.md`
- 输出：`outputs/rqalpha_backtest_status.json`
- 修改：`docs/CHANGELOG.md`

### 为什么修改

项目已有专业量化触发信号和未来收益验证。为了后续使用标准回测引擎验证观察信号，需要先增加一个独立 RQAlpha 适配层。第一版只做本地历史回测样例，不接入日报主流程，不接 Telegram，不接自动交易。

### 本次如何处理

- 新增 `scripts/rqalpha_signal_backtest_adapter.py`：
  - 读取 `outputs/professional_signals.csv` 和 `outputs/full_market_recent_price_cache.csv`。
  - 优先筛选 `professional_level == "A 级重点观察"` 的股票；若 A 级为空，则改用 B 级普通观察中 `professional_score` 前 10。
  - 最多选择 10 只股票。
  - 将 A 股代码转换为 RQAlpha order_book_id：
    - `600xxx`、`688xxx` → `.XSHG`
    - `000xxx`、`002xxx`、`300xxx` → `.XSHE`
    - `8/4/9` 开头北交所股票第一版跳过，并写入报告说明。
  - 从全市场行情缓存推导最近 60 个自然日或可用最近区间作为回测周期。
  - 生成等权组合 RQAlpha 策略，每 5 个交易日调仓一次。
  - 策略文件顶部明确写明：
    - 仅用于本地历史回测；
    - 不构成投资建议；
    - 不做自动交易；
    - 不做实盘下单。
  - 检测 RQAlpha 是否可 import、CLI 是否可用、bundle 是否存在。
  - 如果本地缺少 RQAlpha bundle，只生成策略、配置、状态和报告，不伪造回测结果。
  - 如果后续 bundle 配置完成，脚本会尝试执行 `rqalpha run --config outputs/rqalpha_backtest_config.yml`，成功后尽量读取 summary 指标并写出 `outputs/rqalpha_backtest_result.csv`。

- 生成 `outputs/rqalpha_backtest_config.yml`：
  - `start_date=2026-04-12`
  - `end_date=2026-06-11`
  - `frequency=1d`
  - `benchmark=000300.XSHG`
  - `accounts.stock=1000000`
  - `sys_analyser.output_file=outputs/rqalpha_backtest_result.pkl`
  - `sys_progress.enabled=true`

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python -m py_compile scripts/rqalpha_signal_backtest_adapter.py
.venv/bin/python scripts/rqalpha_signal_backtest_adapter.py
```

验证结果：

- 成功生成：
  - `outputs/rqalpha_signal_strategy.py`
  - `outputs/rqalpha_backtest_config.yml`
  - `outputs/rqalpha_backtest_report.md`
  - `outputs/rqalpha_backtest_status.json`
- 本地 `repos/rqalpha/.venv/bin/python` 可 import `rqalpha==6.1.5`。
- `repos/rqalpha/.venv/bin/python -m rqalpha --help` 可用。
- 当前未发现可用 bundle：`/Users/chenliangyuan/.rqalpha/bundle` 不存在。
- 因缺少 bundle，脚本没有实际运行 RQAlpha 回测，也没有生成伪造的 `outputs/rqalpha_backtest_result.csv`。
- 报告明确说明需要先配置 RQAlpha bundle，建议命令为：

```bash
repos/rqalpha/.venv/bin/python -m rqalpha download-bundle
```

### 当前数据状态

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前专业信号源是：`outputs/professional_signals.csv`
- 本次选用 A 级重点观察股票 10 只作为 RQAlpha 等权回测样例股票池。
- 本次未写入 Sequoia-X 数据库。
- 本次未修改 Sequoia-X 核心代码。
- 本次未修改 `scripts/daily_a_share_report.sh`，没有接入日报主流程。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不调用真实账户，不连接券商交易接口，不接 Telegram。

### 下一步建议

1. 如果需要真实 RQAlpha 回测结果，先在 RQAlpha 独立环境中配置合法 bundle 或数据源。
2. bundle 可用后重新运行：

```bash
.venv/bin/python scripts/rqalpha_signal_backtest_adapter.py
```

3. 等独立适配器稳定后，再决定是否把 RQAlpha 回测摘要接入 Word 日报。

---

## 2026-06-11 14:05 — 扩大缓存窗口并将专业信号改为 degraded_window 降级评分

### 修改了哪些文件

- 修改：`scripts/update_full_market_baostock.py`
- 修改：`scripts/check_data_freshness.py`
- 修改：`scripts/professional_signal_engine.py`
- 修改：`scripts/daily_a_share_report.sh`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/CHANGELOG.md`
- 输出：`outputs/data_freshness.json`
- 输出：`outputs/data_freshness.md`
- 输出：`outputs/professional_signals.csv`
- 输出：`outputs/professional_signals.md`

### 为什么修改

`outputs/full_market_recent_price_cache.csv` 当前大多只有约 116 个交易日。上一版 `professional_signal_engine.py` 严格执行“交易日不足 120 天剔除”，导致 648 只候选全部进入剔除层。需要同时解决两个问题：

1. 后续全市场缓存默认拉取更长窗口，支持至少 120 个有效交易日；
2. 在当前已有 60-119 个交易日的情况下，不直接硬剔除，而是启用降级评分。

### 本次如何处理

- `scripts/update_full_market_baostock.py`
  - 默认回看窗口从约 180 个自然日改为 320 个自然日。
  - 新增 `--days` 参数，支持 `--days 320`。
  - 继续支持 `--refresh-cache` 和 `--resume`。
  - 继续强制使用 baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`。
  - `--refresh-cache` 会先备份旧的 `outputs/full_market_recent_price_cache.csv` 和 `outputs/index_recent_price_cache.csv` 到 `outputs/archive/`。
  - 日志和状态 JSON 增加缓存交易日窗口统计。
  - `--write-db` 已禁用为兼容参数，即使传入也不会写入 Sequoia-X SQLite。
  - 修复 dry-run 行为：`--dry-run --refresh-cache` 不再备份、清空或写行情缓存，只生成计划和状态。

- `scripts/check_data_freshness.py`
  - 增加全市场缓存每只股票交易日数量统计：
    - `median_trade_days`
    - `min_trade_days`
    - `max_trade_days`
    - `stocks_with_120_days_count`
    - `stocks_with_200_days_count`
  - 写入 `outputs/data_freshness.json` 的 `full_market_cache` 节点。
  - 写入 `outputs/data_freshness.md` 和 `outputs/database_inspection.md`。

- `scripts/professional_signal_engine.py`
  - 不再把“交易日不足 120 天”直接永久剔除。
  - 交易日 `>=120`：启用 `full_window` / `full_scoring`，计算 RPS20/RPS60/RPS120，正常评分。
  - 交易日 `>=60 且 <120`：启用 `degraded_window` / `degraded_scoring`，不计算 RPS120，只使用 RPS20/RPS60，且 `professional_level` 不能高于 B。
  - 交易日 `<60`：才触发重大风险并剔除。
  - 输出新增字段：
    - `data_window_mode`
    - `scoring_mode`
    - `rps120_enabled`
    - `score_cap_reason`
  - Markdown 报告增加：
    - 当前缓存交易日中位数；
    - 是否启用完整评分；
    - 是否启用 degraded_window 降级评分；
    - 全部剔除时的主要原因说明。

- `scripts/daily_a_share_report.sh`
  - “专业量化触发信号”章节继续使用 `outputs/professional_signals.md` 的确定性输出。
  - Hermes 提示词要求展示缓存交易日中位数、完整评分/降级评分状态，以及全部剔除原因。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python -m py_compile scripts/update_full_market_baostock.py scripts/check_data_freshness.py scripts/professional_signal_engine.py
.venv/bin/python scripts/update_full_market_baostock.py --dry-run --limit 2 --days 320 --refresh-cache
.venv/bin/python scripts/check_data_freshness.py
.venv/bin/python scripts/professional_signal_engine.py
```

验证结果：

- dry-run 前后 `outputs/full_market_recent_price_cache.csv` 行数不变，确认 dry-run 不再清空缓存。
- `outputs/data_freshness.json` 当前缓存窗口统计：
  - `median_trade_days=116.0`
  - `min_trade_days=75`
  - `max_trade_days=116`
  - `stocks_with_120_days_count=0`
  - `stocks_with_200_days_count=0`
- `outputs/professional_signals.csv` 当前结果：
  - 总行数：648
  - B 级普通观察：386
  - C 级备选观察：139
  - 剔除：123
  - `data_window_mode=degraded_window`：648
  - `scoring_mode=degraded_scoring`：648
  - RPS120 不计算，等级封顶 B

### 当前数据状态

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前价格口径仍是：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- 当前缓存实际仍是旧窗口数据，交易日中位数约 116；尚未真正联网重拉 320 天全市场缓存。
- Sequoia-X 数据库仍未完整更新；完整覆盖最近有效交易日仍是 `2026-01-23`
- 本次不写入 Sequoia-X 数据库。

### 是否影响旧流程

有增强但不破坏旧流程：

- 全市场缓存正式更新命令建议改为：

```bash
.venv/bin/python scripts/update_full_market_baostock.py --days 320 --refresh-cache --resume
```

- 当前日报可在旧 116 日窗口下运行专业信号，但会标记为 degraded_window 降级评分。
- 当缓存达到 120 个交易日后，专业信号会自动启用完整评分和 RPS120。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 正式执行 320 天缓存重建后，重新运行 `scripts/check_data_freshness.py` 和 `scripts/professional_signal_engine.py`。
2. 若 320 天缓存完成后 `stocks_with_120_days_count` 接近全市场股票数，专业信号会自动恢复完整评分。
3. 继续保持当前边界：不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库，不接入交易。

---

## 2026-06-11 13:40 — 新增专业量化触发信号模块并接入 Word 日报

### 修改了哪些文件

- 新增：`scripts/professional_signal_engine.py`
- 修改：`scripts/daily_a_share_report.sh`
- 修改：`docs/PROJECT_CONTEXT.md`
- 修改：`docs/CHANGELOG.md`
- 输出：`outputs/professional_signals.csv`
- 输出：`outputs/professional_signals.md`

### 为什么修改

当前项目已有全市场未复权行情缓存、缓存扫描候选池、final_watchlist 和 Word/Telegram 主流程。为了让观察池更接近专业量化工作流，需要新增一个独立的触发条件模块，对市场环境、个股趋势、RPS、突破/回踩、板块共振、量价健康和风险过滤做统一评分，并把结果写入日报。

### 本次如何处理

- 新增 `scripts/professional_signal_engine.py`，只读取：
  - `outputs/full_market_recent_price_cache.csv`
  - `outputs/cache_based_candidates.csv`
  - `outputs/final_watchlist.csv`
  - `outputs/index_recent_price_cache.csv`
- 新增 Market Regime Filter：
  - 计算上证指数、深证成指、创业板指 MA20/MA60、是否站上 MA20、MA20 是否向上、20 日涨跌幅；
  - 输出 `risk_on`、`neutral`、`risk_off`。
- 新增 Universe Filter：
  - ST 或 *ST；
  - 交易日不足 120 天；
  - 近 20 日平均成交额过低；
  - 收盘价低于 3 元；
  - 跌破 MA60 且 MACD 死叉；
  - RSI>85 且 20 日涨幅>45%。
- 新增专业触发信号：
  - Trend Momentum；
  - Breakout Confirmation；
  - Pullback Continuation。
- 新增 Sector Confirmation：
  - 统计行业内 RPS60>80 数量；
  - 行业内 close>MA20 比例；
  - 行业内 MA 多头数量；
  - 行业平均 20 日涨幅；
  - 计算 `sector_strength_score`、`sector_rank`、`sector_confirmation`。
- 新增 Professional Score：
  - 市场环境 10；
  - 个股趋势 20；
  - RPS 强度 20；
  - 突破/回踩信号 15；
  - 板块共振 15；
  - 量价健康 10；
  - 风险惩罚 10。
- 新增专业等级：
  - A 级重点观察：`>=75`
  - B 级普通观察：`60-75`
  - C 级备选观察：`50-60`
  - 剔除：`<50` 或触发重大风险
- `scripts/daily_a_share_report.sh` 现在会在缓存观察池和 final_watchlist 生成后运行专业信号模块，并检查：
  - `outputs/professional_signals.csv`
  - `outputs/professional_signals.md`
- Word 报告新增 `## 专业量化触发信号` 章节，内容来自 `outputs/professional_signals.md`；若 Hermes 漏写，脚本会自动补齐。

### 如何测试

建议运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python -m py_compile scripts/professional_signal_engine.py
.venv/bin/python scripts/professional_signal_engine.py
bash -n scripts/daily_a_share_report.sh
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

检查输出：

```bash
.venv/bin/python - <<'PY'
import pandas as pd
df = pd.read_csv("outputs/professional_signals.csv", dtype=str)
print(df.shape)
print(df["professional_level"].value_counts(dropna=False))
print(df[["stock_code","stock_name","professional_score","professional_level","signal_types","market_regime"]].head(20))
PY
rg -n "专业量化触发信号|不构成投资建议|不做自动交易|不做实盘下单" outputs/professional_signals.md outputs/a_share_daily_report_$(date +%F).md
```

### 当前数据状态

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前价格口径仍是：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- 当前专业信号输出：
  - `outputs/professional_signals.csv`
  - `outputs/professional_signals.md`
- Sequoia-X 数据库仍未完整更新；完整覆盖最近有效交易日仍是 `2026-01-23`
- 本模块不更新行情缓存，不改写数据库。

### 是否影响旧流程

对日报主流程有新增输出，但不破坏旧流程：

- Sequoia-X 原生策略仍作为原始量化信号；
- `outputs/full_market_recent_price_cache.csv` 仍是当前主行情源；
- `outputs/cache_based_candidates.csv` 仍是缓存扫描补充观察池；
- `outputs/final_watchlist.csv` 仍是综合二次筛选观察池；
- `outputs/professional_signals.csv` 是新增的专业触发条件观察信号；
- Word 报告新增“专业量化触发信号”章节。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单，不接券商交易接口。

### 下一步建议

1. 后续可把 `sector_strength_score` 与题材/新闻催化结合，形成更稳定的板块确认分。
2. 如果需要回测验证，只能在独立研究框架中做，不要接入实盘交易接口。
3. 当前输出仍应明确“不构成投资建议”，所有 A/B/C 信号均只作为研究观察池。

---

## 2026-06-11 13:05 — 废弃旧版候选池安全行情更新脚本，避免误用旧行情口径

### 修改了哪些文件

- 修改：`scripts/update_market_data_safe.py`
- 修改：`docs/CHANGELOG.md`

### 为什么修改

`docs/project_health_check.md` 发现 `scripts/update_market_data_safe.py` 仍保留旧的 baostock `adjustflag="1"` 口径，并且该脚本历史上存在写入 Sequoia-X SQLite `stock_daily` 的路径。虽然当前主行情源已经是 `outputs/full_market_recent_price_cache.csv`，该旧脚本不属于当前主流程，但为了避免未来误用导致复权口径混入或误写数据库，需要显式处理遗留风险。

### 本次如何处理

- 将 `scripts/update_market_data_safe.py` 文件开头改为明确废弃说明。
- 脚本命令行运行时会立即提示改用 `scripts/update_full_market_baostock.py`，不会继续执行旧更新流程。
- 脚本运行时不会调用 Sequoia-X 原生同步。
- 脚本运行时不会请求 baostock。
- 脚本运行时不会写入 Sequoia-X 数据库。
- 保留历史内部函数仅作兼容阅读，同时把残留 baostock 参数改为未复权常量 `BAOSTOCK_ADJUSTFLAG_UNADJUSTED = "3"`，避免后续误用内部函数时仍带旧口径。
- 运行废弃脚本只会写出 `outputs/update_market_data_status.json` 和 `outputs/update_market_data_log.md`，记录“已废弃”和推荐命令。

### 如何测试

建议运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
.venv/bin/python -m py_compile scripts/update_market_data_safe.py
.venv/bin/python scripts/update_market_data_safe.py
```

预期结果：

- 第二条命令打印“已废弃，不建议继续使用”。
- 退出码为 `2`。
- 输出提示改用 `.venv/bin/python scripts/update_full_market_baostock.py --resume`。
- `outputs/update_market_data_status.json` 中 `deprecated=true`、`wrote_sequoia_database=false`、`requested_baostock=false`。
- Sequoia-X 数据库文件修改时间不应变化。

### 当前数据状态

- 当前主行情源仍是：`outputs/full_market_recent_price_cache.csv`
- 当前价格口径仍是：baostock 未复权价格，`adjustflag=3`，缓存字段 `adjust_flag=unadjusted`
- Sequoia-X 数据库仍未完整更新；完整覆盖最近有效交易日仍是 `2026-01-23`
- 本次不更新行情缓存，不改写数据库。

### 是否影响旧流程

会影响手动调用 `scripts/update_market_data_safe.py` 的旧流程：该脚本现在直接退出并提示改用 `scripts/update_full_market_baostock.py`。

不影响当前日报主流程：

- 当前主行情源仍为 `outputs/full_market_recent_price_cache.csv`
- 当前全市场缓存更新脚本仍为 `scripts/update_full_market_baostock.py`
- 当前技术因子、缠论结构、缓存扫描和 final_watchlist 仍基于全市场缓存优先计算

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 后续健康检查可把 `scripts/update_market_data_safe.py` 判定为“已废弃保护”，不再作为主行情源风险。
2. 如果未来确实需要候选池局部更新，应新建只写独立缓存、不写数据库、明确未复权口径的新脚本。
3. 正式更新全市场行情继续使用 `scripts/update_full_market_baostock.py --resume`。

---

## 2026-06-11 12:20 — 修复全市场缓存价格口径并增加校验闸门

### 修改了哪些文件

- 修改：`scripts/update_full_market_baostock.py`
- 新增：`scripts/validate_price_cache.py`
- 修改：`scripts/enhanced_technical_factors.py`
- 修改：`scripts/chan_structure_analyzer.py`
- 修改：`scripts/cache_based_candidate_scanner.py`
- 修改：`scripts/daily_a_share_report.sh`
- 输出：`outputs/price_data_debug_report.md`
- 输出：`outputs/price_cache_validation.csv`
- 输出：`outputs/price_cache_validation.md`
- 输出：`outputs/price_cache_validation.json`
- 输出：`outputs/archive/full_market_recent_price_cache_20260611_105531.csv`

### 为什么修改

人工复核发现报告中出现明显异常价格，例如：

- 风华高科 `000636` 收盘价曾显示约 `597.572`
- 中钨高新 `000657` 收盘价曾显示约 `249.210`
- 美的集团 `000333` 收盘价曾显示约 `473.273`

排查后确认 `scripts/update_full_market_baostock.py` 原先使用 baostock `adjustflag="1"`，导致缓存价格为复权口径。日报和人工复盘需要与行情软件常见显示一致，因此改为未复权口径。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/validate_price_cache.py
.venv/bin/python scripts/check_data_freshness.py
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

静态检查：

```bash
.venv/bin/python -m py_compile scripts/update_full_market_baostock.py scripts/validate_price_cache.py scripts/enhanced_technical_factors.py scripts/chan_structure_analyzer.py scripts/cache_based_candidate_scanner.py
bash -n scripts/daily_a_share_report.sh
```

抽样复核：

- 美的集团 `000333`：`2026-06-10 close=83.90`
- 风华高科 `000636`：`2026-06-10 close=59.81`
- 中钨高新 `000657`：`2026-06-10 close=72.90`

### 当前数据状态

- 全市场缓存：`outputs/full_market_recent_price_cache.csv`
- 最新交易日：`2026-06-10`
- 最新日覆盖股票数：`5162`
- 缓存总股票数：`5175`
- 缓存总行数：`598854`
- 价格校验：通过
- 关键错误数：`0`
- `close > 500` 提示项：`13`，属于高价股提示，不作为关键错误
- 字段错位嫌疑：否
- Sequoia-X 数据库仍未完整更新；完整覆盖最近有效交易日仍是 `2026-01-23`

### 是否影响旧流程

有小范围影响，但属于保护性增强：

- 全市场缓存改为未复权价格，后续技术因子、RPS、缠论近似结构、缓存扫描均以未复权缓存为准。
- 日报主流程在计算前强制运行价格校验。
- 如果价格校验失败，日报脚本会生成“行情缓存价格校验失败：本报告不可用于复盘”的错误报告，并跳过 Telegram。
- 不修改 Sequoia-X 核心代码，不写入 Sequoia-X 数据库。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 继续保留 `validate_price_cache.py` 作为正式报告前置闸门。
2. 如果未来切换数据源，也必须在缓存中保留 `adjust_flag` 或等价字段。
3. 后续可以把价格校验摘要加入 Word 报告附录，提升可审计性。

---

## 2026-06-10 23:30 — 优化缓存补充观察池并生成 final_watchlist 二次筛选

### 修改了哪些文件

- 修改：`scripts/cache_based_candidate_scanner.py`
- 修改：`scripts/daily_a_share_report.sh`
- 输出：`outputs/cache_based_candidates.csv`
- 输出：`outputs/cache_based_candidates.md`
- 输出：`outputs/final_watchlist.csv`
- 输出：`outputs/final_watchlist.md`
- 输出：`outputs/a_share_daily_report_2026-06-10.md`
- 输出：`outputs/a_share_daily_report_2026-06-10.docx`

### 为什么修改

缓存扫描候选股数量一度约 `687` 只，报告可读性不足。需要对缓存扫描结果做二次分层，形成更适合日报阅读的观察池。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/cache_based_candidate_scanner.py
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 当前数据状态

- 当时主行情源：`outputs/full_market_recent_price_cache.csv`
- 当时报告模式：缓存行情增强报告
- Sequoia-X 数据库：未完整更新
- final_watchlist 来源：Sequoia-X 原生策略、缓存扫描候选、技术因子、风险规则综合筛选

### 是否影响旧流程

不破坏旧流程。新增 `outputs/final_watchlist.csv` 和 `outputs/final_watchlist.md`，日报读取该文件作为“综合观察池”展示来源。Sequoia-X 原生策略仍保留为原始量化信号，不与缓存扫描混淆。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 继续优化 `candidate_score` 的分项解释。
2. 把 final_watchlist 的重点、普通、备选、剔除四类在报告中保持清晰分区。
3. 后续可加入板块强度和题材强度，但仍只做观察池。

---

## 2026-06-10 22:40 — 新增 full_market_recent_price_cache 全市场缓存并切换到缓存行情增强模式

### 修改了哪些文件

- 新增：`scripts/update_full_market_baostock.py`
- 修改：`scripts/check_data_freshness.py`
- 修改：`scripts/enhanced_technical_factors.py`
- 修改：`scripts/chan_structure_analyzer.py`
- 修改：`scripts/daily_a_share_report.sh`
- 输出：`outputs/full_market_recent_price_cache.csv`
- 输出：`outputs/index_recent_price_cache.csv`
- 输出：`outputs/full_market_update_progress.csv`
- 输出：`outputs/full_market_update_status.json`
- 输出：`outputs/full_market_update_log.md`

### 为什么修改

Sequoia-X 原生全市场同步在最新快照阶段经常超时。数据库虽然出现 `2026-06-09` 数据，但该日只覆盖约 `42` 只股票，无法作为全市场日报依据。需要一个不改 Sequoia-X 核心、不写数据库、可断点续传的全市场行情缓存。

### 如何测试

曾使用以下命令分批测试：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/update_full_market_baostock.py --limit 20
.venv/bin/python scripts/update_full_market_baostock.py --resume --limit 100
.venv/bin/python scripts/update_full_market_baostock.py --resume
.venv/bin/python scripts/check_data_freshness.py
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 当前数据状态

- 当前主行情源：`outputs/full_market_recent_price_cache.csv`
- 缓存最新交易日：`2026-06-10`
- 缓存最新日覆盖股票数：`5162`
- Sequoia-X 数据库完整覆盖最近有效交易日：`2026-01-23`
- `outputs/data_freshness.json` 当前 `price_data_mode=cache_full_market_fresh`

### 是否影响旧流程

有兼容性增强：

- 数据库完整更新时仍可使用数据库。
- 数据库旧但全市场缓存新鲜时，报告进入“缓存行情增强报告”模式。
- 数据库和缓存都旧时，报告必须提示数据过期。
- 默认不写入 Sequoia-X 数据库，避免破坏原项目。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 保持缓存模式与数据库模式在报告中明确区分。
2. 后续如果要写回 Sequoia-X 数据库，必须单独设计安全迁移和备份流程，并由用户明确授权。
3. 当前不要把缓存成功伪装成数据库完整更新。

---

## 2026-06-10 16:43 — 新增数据新鲜度检查与安全行情更新脚本

### 修改了哪些文件

- 新增：`scripts/check_data_freshness.py`
- 新增：`scripts/update_market_data_safe.py`
- 修改：`scripts/daily_a_share_report.sh`
- 修改：`docs/hermes_integration_report.md`
- 更新：`docs/PROJECT_CONTEXT.md`
- 输出：`outputs/database_inspection.md`
- 输出：`outputs/data_freshness.json`
- 输出：`outputs/data_freshness.md`
- 输出：`outputs/update_market_data_status.json`
- 输出：`outputs/update_market_data_log.md`
- 输出：`outputs/recent_price_cache.csv`

### 为什么修改

发现报告日期为 `2026-06-10`，但数据截止日曾显示 `2026-01-23`，说明系统可能用旧行情生成今日报告。需要在正式报告前自动检查数据库最新有效交易日、覆盖股票数和数据滞后情况。

### 如何测试

已加入并运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/check_data_freshness.py
.venv/bin/python scripts/update_market_data_safe.py
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 当前数据状态

- Sequoia-X 数据库日线表：`stock_daily`
- 股票代码字段：`symbol`
- 日期字段：`date`
- 收盘价字段：`close`
- 成交量字段：`volume`
- 数据库完整覆盖最近有效交易日：`2026-01-23`
- 数据库全库最大日期：`2026-06-09`，但覆盖很少

### 是否影响旧流程

不破坏旧流程。新增了数据新鲜度前置检查；当数据过期时，报告开头和 Telegram caption 必须醒目提示，不能伪装成今日实时报告。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 继续把数据新鲜度检查作为报告前置步骤。
2. 对数据库与缓存的状态分别展示，不混淆。
3. 优先修复数据源和覆盖率，再优化策略。

---

## 2026-06-10 11:00 — 新增技术因子与缠论近似结构分析

### 修改了哪些文件

- 新增：`scripts/enhanced_technical_factors.py`
- 新增：`scripts/chan_structure_analyzer.py`
- 修改：`scripts/daily_a_share_report.sh`
- 输出：`outputs/technical_factor_scores.csv`
- 输出：`outputs/technical_factor_scores.md`
- 输出：`outputs/chan_structure_scores.csv`
- 输出：`outputs/chan_structure_scores.md`

### 为什么修改

原始报告主要展示 Sequoia-X 策略名称和形态说明，量化解释不够完整。新增技术因子和缠论近似结构，用于辅助研究和观察池分层。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/enhanced_technical_factors.py --input outputs/sequoia_result_enriched.csv
.venv/bin/python scripts/chan_structure_analyzer.py --input outputs/sequoia_result_enriched.csv
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 当前数据状态

- 技术因子当前优先使用新鲜的 `outputs/full_market_recent_price_cache.csv`。
- 如果缓存不存在或不新鲜，才回退到 Sequoia-X SQLite。
- 在价格口径修复后，技术因子和缠论模块已经加上价格校验闸门。

### 是否影响旧流程

不破坏旧流程。新增输出文件供日报引用，Sequoia-X 原始策略仍保持独立。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. RPS 需要继续确保基于全市场横截面和交易日窗口。
2. 缠论输出必须持续标注“近似结构，需要人工复核”。
3. 不要把技术评分解释为买入建议。

---

## 2026-06-10 10:30 — 增加股票基础信息、策略解释和每日重大消息模块

### 修改了哪些文件

- 新增：`scripts/stock_basic_cache.py`
- 新增：`scripts/load_market_news.py`
- 新增：`scripts/strategy_explanations.py`
- 新增：`config/strategy_explanations.yml`
- 新增：`data/stock_basic_cache.csv`
- 新增：`data/daily_news_example.md`
- 修改：`scripts/run_sequoia_safe.py`
- 修改：`scripts/daily_a_share_report.sh`
- 输出：`outputs/sequoia_result_enriched.csv`
- 输出：`outputs/sequoia_result_enriched.md`
- 输出：`outputs/market_news_YYYY-MM-DD.md`

### 为什么修改

早期报告只有策略名称和股票代码，缺少股票名称、行业、板块、概念、策略解释和消息面输入。新增基础信息补全、策略解释和每日重大消息文件读取。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
.venv/bin/python scripts/stock_basic_cache.py
SEQUOIA_SAFE_ARGS="--offline" SKIP_TELEGRAM=1 scripts/daily_a_share_report.sh
```

### 当前数据状态

- 股票基础信息优先使用 Sequoia-X 本地数据库和本地缓存。
- 网络可用时可用 baostock 补充名称和行业。
- 概念字段仍有较多“待人工补充”。
- 每日重大消息采用 `data/daily_news_YYYY-MM-DD.md` 手工文件优先；缺失时输出待补充提示。

### 是否影响旧流程

不破坏旧流程。只是增强 `sequoia_result_enriched` 和 Hermes 输入内容。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 补充概念标签来源。
2. 建立稳定的人工新闻文件模板。
3. 后续可接入新闻源，但第一版仍以手动新闻文件为准。

---

## 2026-06-09 14:30 — 建立 Sequoia-X 到 Hermes、Word、Telegram 的日报主流程

### 修改了哪些文件

- 新增：`config/telegram.env.example`
- 新增：`config/telegram.env`
- 新增：`config/hermes.env`
- 新增：`config/hermes.env.example`
- 新增：`scripts/run_sequoia_safe.py`
- 新增：`scripts/md_to_docx.py`
- 新增：`scripts/daily_a_share_report.sh`
- 新增：`docs/hermes_integration_report.md`
- 新增目录：`outputs/`
- 输出：`outputs/sequoia_result.csv`
- 输出：`outputs/sequoia_result.md`
- 输出：`outputs/a_share_daily_report_YYYY-MM-DD.md`
- 输出：`outputs/a_share_daily_report_YYYY-MM-DD.docx`
- 输出：`outputs/hermes_error.log`

### 为什么修改

用户目标是构建“A股每日复盘 + Sequoia-X 量化选股 + Hermes 解读 + Word 报告 + Telegram 推送”的研究系统。第一版需要不破坏 Sequoia-X 原项目，只在根目录外层增加安全工作流。

### 如何测试

已运行：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SKIP_TELEGRAM=1 SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

也支持正式发送：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
SEQUOIA_SAFE_ARGS="--offline" scripts/daily_a_share_report.sh
```

### 当前数据状态

- Sequoia-X 已完成历史回填。
- Sequoia-X `python main.py` 最新快照阶段可能超时或网络异常。
- 安全 runner 支持离线模式，网络失败时使用本地数据库和已有输出生成报告。

### 是否影响旧流程

不影响旧流程。所有新增内容位于根目录外层 `scripts/`、`config/`、`outputs/`、`docs/`，未修改 Sequoia-X 核心代码。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 保持 Telegram token 只在 `config/telegram.env` 中配置，不写入代码。
2. Hermes skill 不存在时允许降级为不带 `-s` 调用或 fallback 报告。
3. 报告输出必须持续保留“不构成投资建议”。

---

## 2026-06-09 11:48 — 本地安装 AKQuant 与 RQAlpha，但不接入主流程

### 修改了哪些文件

- 新增目录：`repos/akquant`
- 新增目录：`repos/rqalpha`
- 新增：`docs/install_report_akquant.md`
- 新增：`docs/install_report_rqalpha.md`

### 为什么修改

用户要求调研并本地化安装 AKQuant 和 RQAlpha，用作后续因子研究、量化实验和回测验证，但暂时不要接入第一版主流程。

### 如何测试

AKQuant：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/akquant
source .venv/bin/activate
python -c "import akquant; print('ok')"
```

RQAlpha：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/rqalpha
source .venv/bin/activate
.venv/bin/rqalpha mod list
```

### 当前数据状态

- AKQuant 与 RQAlpha 使用各自独立虚拟环境。
- AKQuant 已完成 README quickstart 最小测试。
- RQAlpha 已完成 `rqalpha mod list` 最小测试。
- 当前二者未接入日报主流程。

### 是否影响旧流程

不影响旧流程。两个项目位于 `repos/` 下，各自独立虚拟环境，避免与 Sequoia-X 依赖冲突。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 主流程稳定、数据时效性解决后，再考虑接入 AKQuant 做因子研究。
2. RQAlpha 后续只用于研究型回测和策略验证，不接实盘。
3. 不要把 AKQuant/RQAlpha 接入第一版日报主流程。

---

## 2026-06-09 10:30 — Sequoia-X 项目结构、数据库和策略流分析

### 修改了哪些文件

- 新增：`docs/sequoia_x_analysis.md`

### 为什么修改

用户已完成 Sequoia-X clone、Python 3.11 环境安装和全市场历史回填，但 `python main.py` 在“拉取最新快照/更新 5207 只股票”阶段经常超时。需要先理解数据流、策略流、数据库位置、输出位置和失败原因，再做安全封装。

### 如何测试

通过阅读和检查：

- Sequoia-X `README`
- Sequoia-X `main.py`
- Sequoia-X 核心 `src` 文件
- SQLite 数据库结构
- 本地输出文件和日志

### 当前数据状态

- 数据库路径：`Sequoia-X/data/sequoia_v2.db`
- 历史 K 线表：`stock_daily`
- 原始策略由 Sequoia-X 自身策略模块提供。
- 初始问题为最新快照拉取易受网络、接口限流或全市场同步耗时影响。

### 是否影响旧流程

不影响旧流程。该步骤只新增分析文档。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 不修改 Sequoia-X 核心代码。
2. 通过外层安全脚本处理网络失败和离线报告。
3. 长期将 Sequoia-X 作为原始策略信号和本地历史数据来源。

---

## 后续追加模板

以后每次修改后，请复制以下模板追加到本文件顶部或当前日期区域：

~~~markdown
## YYYY-MM-DD HH:MM — 修改标题

### 修改了哪些文件

- 修改/新增：`path/to/file`

### 为什么修改

说明问题、目标和边界。

### 如何测试

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
测试命令
```

### 当前数据状态

- 主行情来源：
- Sequoia-X 数据库状态：
- 缓存状态：
- 报告状态：

### 是否影响旧流程

说明是否兼容、是否新增保护闸门、是否改变输出。

### 是否涉及自动交易

不涉及自动交易，不做实盘下单。

### 下一步建议

1. 建议一。
2. 建议二。
~~~
