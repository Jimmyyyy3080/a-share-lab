# a-share-lab QQ 机器人生产化增强 PRD

## 1. 文档信息

- 产品名称：a-share-lab QQ A 股研究 Agent 生产化增强版
- 文档版本：v0.1
- 适用阶段：Phase 10-14
- 上游基础：Phase 01-09 已完成数据可信、每日推送、规则问答、订阅合规、工具证据层、B2 问答 Agent、C2 盘中预警 V2 骨架、LLM 合规评测
- 本阶段核心目标：把当前“可用的研究 Agent 雏形”推进到“可部署、可观测、可配置、可扩展”的自用生产版本
- 硬性边界：研究观察，不构成投资建议，不接券商，不做自动交易，不做实盘下单，不承诺收益，不保存真实敏感凭据到仓库

## 2. 背景与现状

当前 QQ 机器人已经具备较完整的本地研究自动化能力：

- 每日早盘、午间、收盘、信号摘要、完整日报定时推送；
- 数据可信系统能判断 `fresh`、`degraded`、`stale`、`failed`；
- QQ 问答能解析常见研究问题，并在 advanced tier 走 structured query、tool planning、evidence pack、summary；
- 盘中预警已有旧版轻量监控和 V2 检测骨架；
- 订阅 tier、审计记录、合规文案已经接入；
- LLM 输出护栏和评测 fixture 已经存在。

但要进入真实长期自用，还缺五类关键能力：

1. `a-stock-data` 还只是预留 adapter，没有真正提供稳定 realtime quote/sector 数据。
2. V2 盘中预警还没有成为正式运行开关，source health、恢复通知、fallback 策略还不完整。
3. LLM 还没有真实 provider 接入，当前默认仍是 deterministic fallback。
4. 部署运维还缺正式 `.env`、NapCat、权限、日志、守护进程和健康检查文档。
5. QQ 产品体验还停留在研究回答，缺少“我的权限 / 数据状态 / 今日报告状态 / 观察池解释 / 报告摘要切换”等自然命令。

## 3. 产品定位

生产化增强版 QQ 机器人是一个运行在 QQ 群或私聊中的 A 股研究自动化 Agent。它面向个人自用和小范围研究社群，提供：

- 每日研究报告自动推送；
- 证据约束的随问随答；
- 基于可信实时源的盘中观察提醒；
- 本地权限和审计；
- 研究内容合规包装；
- 可部署、可监控、可恢复的运行方式。

它不是荐股机器人，也不是交易机器人。它只整理公开或本地研究数据，帮助用户观察、复盘、追问和发现需要人工复核的变化。

## 4. 用户画像

### 4.1 自用量化研究者

希望把每天的数据流水线、观察池、日报和盘中提醒接到 QQ：

- 早上自动看前瞻；
- 中午看复盘；
- 收盘看总结；
- 盘中收到观察池或板块异动提醒；
- 随时问“分析300390”“锂电怎么看”“观察池为什么有它”。

### 4.2 A 股短中线研究者

关注主题扩散、板块拉升、观察池个股异动和数据可信度。需要提醒足够快，但不能刷屏，也不能把数据源故障误报成市场机会。

### 4.3 小型研究社群主

希望用 tier 控制功能：

- `free_trial` 看帮助和有限摘要；
- `basic` 收每日研究推送；
- `advanced` 使用问答和高级预警；
- `internal` 保留自用全功能。

社群主需要审计友好、合规边界清晰，避免订阅服务被误解为投顾服务或收益承诺。

## 5. 产品目标

### 5.1 a-stock-data 真实接入

实现 `AStockDataAdapter.quote()` 和 `AStockDataAdapter.sectors()`：

- 支持超时；
- 支持有限重试；
- 支持空数据判断；
- 支持交易时间判断；
- 每条 quote/sector 数据包含 `source`、`latest_quote_time`、`stale`；
- 异常时返回标准 `failed` / `empty` / `stale` 状态，不向上抛出导致机器人崩溃；
- 不把 vendor 调用散落到 detector 或 message handler。

### 5.2 V2 盘中预警正式运行

当 `QQ_BOT_INTRADAY_V2_ENABLED=true`：

- `MarketWatcher.start()` 注册 V2 检测任务；
- 旧版轻量监控作为 fallback 保留；
- 每轮检测经过数据可信门禁；
- source health 记录失败、空响应、stale 响应、最近成功时间；
- 连续故障触发 source health 告警；
- 恢复后发送恢复通知；
- alert 继续限流、聚合、去重。

### 5.3 真实 LLM 接入且 evidence-bound

接入真实 LLM provider，但必须遵守：

- 只发送 evidence pack；
- 不发送原始 QQ token、NapCat 配置、无限聊天历史或敏感凭据；
- LLM 输出必须经过 `agent_guardrails.evaluate_agent_output()`；
- evidence 缺失、数据 stale/failed、来源不支持时拒答或降级；
- 默认仍可关闭 LLM，关闭时 deterministic fallback 正常工作。

### 5.4 部署运维强化

提供正式部署文档和健康检查：

- `.env` 示例；
- NapCat 配置说明；
- QQ 群权限配置；
- 日志和 audit 路径；
- launchd/systemd 守护进程示例；
- 每日健康检查：机器人在线、数据新鲜、推送成功、预警源状态、审计日志正常；
- 故障时输出可读诊断，不泄露凭据。

### 5.5 产品体验强化

新增 QQ 命令：

- “我的权限”：查看当前 tier、可用功能、受限功能；
- “数据状态”：查看最新数据可信状态、有效交易日、关键来源；
- “今日报告状态”：查看今天报告是否生成、是否已推送、可用摘要；
- “观察池解释”：解释标的为什么进池，展示因子贡献、来源和风险；
- “报告摘要版/完整版”：支持用户或群默认偏好，控制推送长度。

## 6. 功能范围

## 6.1 Realtime Adapter

标准 realtime quote 返回结构：

```python
{
    "status": "ok" | "empty" | "failed" | "stale" | "disabled",
    "quotes": {
        "300390": {
            "code": "300390",
            "name": "天华新能",
            "price": 12.34,
            "change_pct": 3.21,
            "amount": 123456789.0,
            "volume": 123456,
            "latest_quote_time": "2026-06-25 10:31:00",
            "source": "a-stock-data",
            "stale": False,
        }
    },
    "source": "a-stock-data",
    "reason": "",
}
```

标准 realtime sector 返回结构：

```python
{
    "status": "ok" | "empty" | "failed" | "stale" | "disabled",
    "sectors": [
        {
            "name": "锂电池",
            "change_pct": 3.4,
            "breadth": 18,
            "lead_names": ["示例A", "示例B"],
            "latest_quote_time": "2026-06-25 10:31:00",
            "source": "a-stock-data",
            "stale": False,
        }
    ],
    "source": "a-stock-data",
    "reason": "",
}
```

## 6.2 Source Health

每个 realtime source 维护健康状态：

- `source_name`
- `status`
- `failure_count`
- `empty_count`
- `stale_count`
- `last_success_at`
- `last_failure_at`
- `last_error`
- `recovered_at`

告警规则：

- 连续失败达到阈值后发送 source health 告警；
- 连续 stale 达到阈值后发送 stale source 告警；
- 从 failed/stale 恢复到 ok 后发送恢复通知；
- 同类 health 告警有冷却时间，避免刷屏。

## 6.3 Evidence-Bound LLM

LLM 请求只包含：

- `question`
- `intent`
- `target`
- `data_status`
- `latest_trade_date`
- `sources`
- `observations`
- `metrics`
- `risks`
- `missing_evidence`
- `confidence`

LLM 请求不得包含：

- QQ token；
- NapCat token；
- app secret；
- payment secret；
- broker credential；
- 原始完整聊天记录；
- 不必要的系统环境变量。

## 6.4 Ops Health Check

健康检查输出应包括：

- bot runtime 是否可 import；
- `PushScheduler` 是否能注册任务；
- `MarketWatcher` 是否能注册任务；
- `query_data_trust_status()` 当前状态；
- 当日或最近日报是否存在；
- audit log 是否可写；
- entitlement config 是否可读；
- realtime adapter 当前状态；
- 最近一次推送或检查结果摘要。

## 6.5 QQ UX Commands

新增命令应走现有 `message_handler`、tier gate、合规、审计体系。

命令示例：

- `我的权限`
- `数据状态`
- `今日报告状态`
- `报告摘要版`
- `报告完整版`
- `解释300390`
- `为什么进观察池300390`
- `观察池解释`

## 7. 非目标

本阶段不做：

- 真实支付；
- 公开注册；
- 券商接入；
- 自动交易；
- 实盘下单；
- 长期用户画像；
- 群成员自动拉取和保存；
- 新闻抓取自动推荐；
- 绕过 QQ 平台限制；
- 把真实 token、secret、cookie 写进仓库。

## 8. 数据与依赖策略

### 8.1 本地 artifacts 仍是核心底座

已有本地数据继续用于 B2 问答：

- `outputs/agent_stock_pool.json`
- `outputs/full_market_recent_price_cache.csv`
- `outputs/professional_signals.csv`
- `outputs/akquant_factor_scores.csv`
- `outputs/technical_factor_scores.csv`
- `outputs/chan_structure_scores.csv`
- `outputs/eastmoney_concept_board_summary.csv`
- `outputs/data_freshness.json`
- `outputs/daily_strategy_observation.json`
- `outputs/a_share_daily_report_*.md`

### 8.2 a-stock-data 只进入 adapter

`a-stock-data` 只允许在 `qq_bot/realtime_adapters.py` 或其拆分出的 provider 文件中调用，不允许散落到：

- `message_handler.py`
- `market_watcher.py`
- `alert_detectors.py`
- `llm_summarizer.py`

这样可以保证测试可 mock、故障可隔离、未来数据源可替换。

### 8.3 LLM provider 只进入 summarizer/provider 层

真实 LLM SDK 或 HTTP 调用只允许放在 provider 层，不允许直接出现在：

- `message_handler.py`
- `agent_planner.py`
- `tools.py`
- `alert_detectors.py`

## 9. 权限与合规

延续 Phase 05：

- `help/compliance` 对所有人开放；
- `free_trial` 只能看有限摘要；
- `basic` 可用每日推送；
- `advanced` 可用 Q&A、深度分析、盘中预警；
- `internal` 保留全功能。

新增命令权限建议：

| 命令 | free_trial | basic | advanced | internal |
| --- | --- | --- | --- | --- |
| 我的权限 | yes | yes | yes | yes |
| 数据状态 | yes | yes | yes | yes |
| 今日报告状态 | limited | yes | yes | yes |
| 报告摘要版/完整版 | no | yes | yes | yes |
| 观察池解释 | no | no | yes | yes |
| V2 盘中预警 | no | no | yes | yes |

所有输出继续经过合规过滤，不出现买入、卖出、荐股、带单、保证收益、内部消息、指导操作等高风险措辞。

## 10. 成功标准

### 10.1 a-stock-data 成功标准

- `QQ_BOT_REALTIME_SOURCE=a-stock-data` 时 adapter 返回标准结构；
- quote 和 sector 都有 `source`、`latest_quote_time`、`stale`；
- 超时、异常、空数据都转成标准状态；
- 单元测试不调用真实网络；
- 真实网络调用有手动验证脚本或 debug 命令。

### 10.2 V2 预警成功标准

- `QQ_BOT_INTRADAY_V2_ENABLED=true` 时 start 注册 V2 job；
- 默认关闭时旧版仍可运行；
- source health 能记录故障和恢复；
- 同类预警不会刷屏；
- 数据源故障不会变成市场异动提醒。

### 10.3 LLM 成功标准

- LLM disabled 时现有 deterministic fallback 正常；
- LLM enabled 时只收到 evidence pack；
- unsafe LLM 输出会被 block/rewrite；
- no evidence 时拒答或降级；
- 审计不记录 raw prompt、raw output、key、token。

### 10.4 运维成功标准

- 新机器按部署文档能跑起 debug 模式；
- 配好 NapCat 和群 ID 后能跑真实模式；
- launchd/systemd 示例可用于守护；
- 健康检查能定位常见故障。

### 10.5 产品体验成功标准

- 用户可以在 QQ 里查权限、数据状态、报告状态；
- 用户可以解释观察池标的；
- 群可以选择摘要版或完整版报告；
- 新命令都可审计、可限权、可合规。

## 11. 阶段拆分

本 PRD 拆分为五个实施计划：

1. `10-a-stock-data-realtime-adapter-plan.md`：真实接入 `a-stock-data` realtime quote/sector adapter。
2. `11-intraday-v2-runtime-health-plan.md`：把 V2 盘中预警接成正式开关，补 source health 和恢复通知。
3. `12-evidence-bound-llm-provider-plan.md`：接入真实 LLM provider，并保持 evidence-bound 和 guardrails。
4. `13-deployment-operations-plan.md`：补齐部署文档、环境配置、守护进程和健康检查。
5. `14-qq-product-experience-plan.md`：增强 QQ 命令体验，包括权限、数据状态、报告状态、观察池解释、报告版本偏好。

推荐执行顺序：

1. 先做 10，因为 C2 真正可用依赖稳定 realtime source。
2. 再做 11，把 realtime source 纳入正式盘中运行闭环。
3. 再做 12，让 B2 从 deterministic agent 升级到真实 LLM agent，但仍受 evidence 和 guardrails 控制。
4. 再做 13，确保能长期部署、监控、恢复。
5. 最后做 14，提升 QQ 内产品体验和可用性。
