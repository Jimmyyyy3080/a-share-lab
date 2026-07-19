# a-share-lab QQ 机器人 B2/C2 增强版 PRD

## 1. 文档信息

- 产品名称：a-share-lab QQ 研究 Agent 增强版
- 文档版本：v0.1
- 适用阶段：Phase 06-09
- 上游基础：已完成 Phase 01-05，包括数据可信、每日推送、规则问答、轻量盘中预警、订阅与合规包装
- 本阶段核心目标：把当前 QQ 机器人从“规则型研究助手雏形”升级为“工具化、证据约束、可审计的研究 Agent”
- 硬性边界：研究观察，不构成投资建议，不接券商，不做自动交易，不做实盘下单，不承诺收益

## 2. 背景与问题

当前 QQ 机器人已经具备可运行的轻量闭环：

- 每日自动研究推送；
- 数据可信状态检查；
- QQ 规则问答；
- 本地 artifacts 查询；
- 盘中预警安全骨架；
- tier 权限与审计记录；
- 合规过滤和免责声明。

但当前 B/C 仍是 MVP：

- B 问答主要依赖规则解析和模板汇总，不是真正的工具规划与证据推理；
- C 预警主要基于本地 `professional_signals.csv`，还不是稳定实时行情驱动的盯盘系统；
- LLM 尚未接入受控推理链路，不能称为完整 AI Agent；
- 实时数据源、证据包、答案置信度、评测体系还需要补齐。

因此，本阶段不做“从 0 实现 B/C”，而是推进：

- B2：AI Agent 化随问随答助手；
- C2：真实盘中盯盘预警增强版；
- 共同底座：Tool & Evidence Layer，本地数据工具层和证据包层。

## 3. 产品定位

B2/C2 增强版是一个运行在 QQ 内的 A 股研究 Agent。它不是交易机器人，而是一个能读取本地可信数据、调用受控工具、组织证据、生成研究回答和触发风险提醒的自动化研究助手。

产品的核心价值不是“给出买卖建议”，而是：

- 快速回答研究问题；
- 把分散 artifacts 组织成证据；
- 在数据不足时明确拒答或降级；
- 在盘中异常时及时提醒；
- 保留来源、时间、状态和合规边界；
- 让用户在 QQ 里完成日常复盘、追问和观察池监控。

## 4. 用户画像

### 4.1 自用量化研究者

需要在 QQ 里快速追问：

- “分析300390”
- “今天锂电怎么看”
- “观察池有什么变化”
- “这只票为什么进池”
- “今天哪些板块有异动”

TA 需要机器人把 Sequoia、AKQuant、专业信号、技术因子、缠论结构、板块数据和数据可信状态汇总成可读回答。

### 4.2 短中线研究者

关注盘中异动、板块扩散、成交额变化和观察池标的状态变化。TA 不需要自动交易，而需要更早看到：

- 观察池股票是否异常活跃；
- 板块是否快速拉升；
- 主题是否从单点上涨变为板块扩散；
- 数据源是否异常，当前提醒是否可信。

### 4.3 小型研究社群主

需要对群用户开放不同层级能力：

- 免费用户看帮助和有限摘要；
- basic 用户看每日研究推送；
- advanced 用户使用问答和高级提醒；
- internal 用户拥有完整自用能力。

同时要求所有输出可审计、可解释、合规，不把订阅包装为收益承诺。

## 5. 产品目标

### 5.1 B2 目标：AI Agent 化随问随答助手

把当前规则问答升级为工具化问答：

1. 用户发起自然语言问题；
2. 系统解析为 structured query；
3. Planner 选择需要调用的本地工具；
4. Tool layer 读取本地 artifacts 或稳定数据源；
5. Evidence layer 组装证据包；
6. LLM 只在 evidence 范围内总结；
7. 如果 evidence 不足、数据 stale/failed 或问题越界，则拒答或降级；
8. 最终输出经过合规过滤、数据可信检查、tier gate 和审计。

### 5.2 C2 目标：真实盘中盯盘预警增强版

把当前轻量预警框架升级为更稳定的实时监控：

1. 接入稳定实时数据源，优先 `a-stock-data`；
2. 建立观察池状态快照；
3. 检测观察池股票异动；
4. 检测板块/概念拉升和扩散；
5. 聚合重复事件，控制频率；
6. 给每条预警附带 evidence；
7. 监控数据源健康，异常时发源状态提醒；
8. 不在数据不可信时发送正常预警。

### 5.3 共同目标：Tool & Evidence Layer

建立 B2 和 C2 共用的数据工具层：

- 统一查询入口；
- 统一工具返回结构；
- 统一证据包结构；
- 统一数据可信门禁；
- 统一 source/date/status 说明；
- 统一降级和拒答逻辑。

## 6. 功能范围

### 6.1 Tool Registry

第一版工具注册表应包含：

- `stock_profile`：个股基础信息、价格缓存、观察池字段；
- `stock_deep_factors`：professional、AKQuant、technical、chan 综合信息；
- `market_status`：市场环境、涨跌家数、成交额、温度；
- `sector_topic`：板块/概念匹配、领涨信息、观察池相关标的；
- `watch_pool`：观察池摘要、变化、候选列表；
- `daily_report`：读取当日/最近日报摘要；
- `data_trust`：数据可信状态；
- `realtime_quote`：实时行情查询，优先 `a-stock-data`，失败降级；
- `realtime_sector`：实时板块/概念数据，优先 `a-stock-data`，失败降级。

所有工具必须返回结构化结果，不直接返回最终自然语言结论。

### 6.2 Evidence Pack

每次回答或预警都必须生成 evidence pack：

- `question` 或 `event_type`；
- `intent`；
- `target`；
- `data_status`；
- `latest_trade_date`；
- `sources`；
- `observations`；
- `metrics`；
- `risks`；
- `missing_evidence`；
- `confidence`；
- `generated_at`。

LLM 只允许基于 evidence pack 总结，不允许编造来源和结论。

### 6.3 B2 问答能力

支持问题：

- 个股分析：`分析300390`、`天华新能怎么看`
- 板块主题：`今天锂电怎么看`、`机器人板块怎么样`
- 市场复盘：`今天市场怎么样`、`大盘风险大吗`
- 观察池：`观察池有什么变化`、`今天有哪些重点观察`
- 对比问题：`300390和另一个标的哪个数据更强`
- 追问问题：`它的风险呢`、`为什么这么说`

第一版 B2 的对比和追问可以先做轻量实现：识别上下文和最近 target，不做复杂长期记忆。

### 6.4 C2 预警能力

支持事件：

- 观察池个股异动；
- 观察池评分或状态变化；
- 板块/概念快速拉升；
- 板块扩散，从单只领涨变成多只共振；
- 数据源异常；
- 实时数据延迟或连续空响应；
- 预警过密时的聚合摘要。

预警消息必须包含：

- 事件类型；
- 标的或板块；
- 触发时间；
- 最新行情时间；
- 数据来源；
- 触发指标；
- evidence 摘要；
- 风险提示；
- 数据状态。

## 7. 数据策略

### 7.1 本地优先

B2 的主要问答仍优先读本地 artifacts：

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

### 7.2 实时数据优先级

C2 的实时数据优先级：

1. `a-stock-data` 稳定实时源；
2. 当前 `qq_bot/realtime_service.py` 中已封装的腾讯/东方财富接口；
3. 本地缓存和上一轮快照；
4. 数据源故障提醒。

实时数据不得绕过数据可信系统。实时数据与本地 artifacts 冲突时，应展示冲突并降级置信度。

### 7.3 a-stock-data 接入原则

`a-stock-data` 不应直接散落在业务代码中调用。它应被包在 adapter 里：

- 隔离依赖；
- 限流；
- 超时；
- 失败重试；
- 返回标准结构；
- 可在测试里 mock；
- 支持关闭开关。

## 8. AI Agent 设计

### 8.1 Agent 组件

B2 Agent 由以下组件构成：

- Intent Parser：把自然语言转成 structured query；
- Planner：决定调用哪些工具；
- Tool Executor：执行本地工具；
- Evidence Builder：组装证据；
- LLM Summarizer：只基于证据生成回答；
- Compliance Guard：过滤高风险话术；
- Data Trust Gate：处理 stale/failed/degraded；
- Audit Logger：记录 feature、tier、sources、data status、send result。

### 8.2 LLM 使用边界

LLM 可以做：

- 总结；
- 比较；
- 解释；
- 把指标翻译成人话；
- 根据 evidence 标注置信度。

LLM 不可以做：

- 编造行情；
- 编造公告和新闻；
- 给买入/卖出指令；
- 承诺收益；
- 生成自动交易计划；
- 在 evidence 缺失时假装有结论。

### 8.3 降级策略

当 LLM 不可用：

- 使用现有模板回答；
- 告知当前为规则摘要；
- 保留数据来源和风险提示。

当 evidence 不足：

- 明确说明缺少哪些证据；
- 提供可回答的部分；
- 不输出强结论。

当数据 stale/failed：

- 返回数据状态提示；
- 不做正常分析；
- 不触发正常预警。

## 9. 合规与权限

延续 Phase 05：

- `free_trial`：帮助和有限摘要；
- `basic`：每日报告；
- `advanced`：B2 问答、深度分析、C2 高级预警；
- `internal`：全部功能。

B2/C2 输出必须遵守：

- 不构成投资建议；
- 不推荐买入或卖出；
- 不指导交易操作；
- 不承诺收益；
- 不接券商；
- 不自动交易；
- 不实盘下单；
- 不保存真实 token、交易凭据或支付凭据。

## 10. 成功标准

B2 成功标准：

- 80% 常见 QQ 研究问题能转成 structured query；
- 每个市场敏感回答都带 evidence、source、latest_trade_date；
- LLM 不可用时仍能降级回答；
- evidence 不足时能拒答或弱回答；
- 不出现高风险交易话术。

C2 成功标准：

- 盘中预警有实时或近实时数据来源；
- 同一事件不会刷屏；
- 板块/概念拉升能被聚合表达；
- 数据源异常不会伪装成行情信号；
- 每条预警都有 evidence 和 source。

系统成功标准：

- Phase 01-05 不退化；
- 所有新增能力可通过 feature flag 或 tier gate 控制；
- 审计记录不包含消息正文和敏感凭据；
- 测试覆盖工具层、证据层、LLM 降级、实时源失败、合规过滤。

## 11. 阶段拆分

本 PRD 拆分为四个实施计划：

1. `06-tool-evidence-layer-plan.md`：建设 B2/C2 共同底座；
2. `07-ai-qa-agent-plan.md`：实现 AI Agent 化随问随答助手；
3. `08-intraday-alert-v2-plan.md`：实现真实盘中盯盘预警增强版；
4. `09-llm-compliance-eval-plan.md`：实现 LLM 合规护栏和评测体系。

推荐执行顺序：

1. 先做 06，因为 B2/C2 都依赖工具和证据；
2. 再做 07，因为 B 比 C 更容易产品化和验证需求；
3. 再做 08，因为 C 依赖实时数据稳定性；
4. 最后做 09，形成可持续防退化的评测体系。
