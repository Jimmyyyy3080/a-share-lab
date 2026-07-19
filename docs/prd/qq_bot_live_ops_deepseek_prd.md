# a-share-lab QQ 机器人实盘可用化与 DeepSeek 接入 PRD

## 1. 文档信息

- 产品名称：a-share-lab QQ A 股研究机器人实盘可用化增强版
- 文档版本：v0.1
- 适用阶段：Phase 15-20
- 上游基础：Phase 01-14 已完成数据可信、每日推送、工具化问答、盘中预警 V2 骨架、订阅合规、部署文档、产品命令和 evidence-bound LLM provider 边界
- 本阶段核心目标：把机器人从“本地可测的研究 Agent”推进到“可真实启动、可监控、可配置 DeepSeek、可观察预警和推送状态”的自用运行版本
- 硬性边界：只做研究观察和数据整理，不构成投资建议，不接券商，不做自动交易，不做实盘下单，不承诺收益，不保存真实 token、secret、API key 或交易凭据

## 2. 背景与问题

当前机器人已经通过测试验证了核心架构，但真实使用还有几个缺口：

1. 盘中预警 V2 已有实现和开关，但默认仍关闭，缺少正式启动配置和运行验收口径。
2. `a-stock-data` adapter 已实现，但默认数据源仍是 `local`，缺少启动配置、健康检查和实盘校验脚本。
3. LLM provider 只有 OpenAI-compatible 边界，尚未支持 DeepSeek 的真实 HTTP 调用路径。
4. 部署文档有 launchd/systemd 示例，但缺少用户本地群配置、每日健康检查模板、audit log 日期轮转和启动诊断。
5. 产品命令已覆盖权限、数据状态、日报状态和观察池解释，但缺少“今日预警摘要”“最近一次推送状态”“观察池变化趋势”“数据源健康状态”。

## 3. 产品定位

本阶段机器人定位为“QQ 里的 A 股研究运行台”：

- 每天自动发送可信报告；
- 盘中用 V2 预警观察异动；
- 用 `a-stock-data` 作为优先实时源；
- 用 DeepSeek 在 evidence pack 范围内做研究总结；
- 用户通过 QQ 命令查看权限、数据、报告、预警、推送、观察池变化和数据源健康；
- 所有最后动作由人手动完成。

它不是荐股系统、投顾服务、交易系统或自动下单系统。

## 4. 用户画像

### 4.1 自用研究者

需要每天和盘中都能在 QQ 里看到机器人状态：

- 今天报告有没有生成；
- 最近一次推送有没有成功；
- 数据源是不是实时；
- 今日有没有预警；
- 观察池相比上一轮发生了什么变化；
- 问答是否接入 DeepSeek。

### 4.2 小型研究群主

需要把真实群 `1017570665` 配成 `internal`，先自用验证稳定性。群主需要所有回答都带研究边界，不希望机器人直接给交易动作。

### 4.3 后续订阅用户

后续可按 tier 使用功能，但本阶段不接真实支付，不开放公开注册，只通过本地 entitlement 文件控制。

## 5. 范围目标

### 5.1 盘中预警 V2 正式化

- `QQ_BOT_INTRADAY_V2_ENABLED=true` 时主运行时注册 V2 检测。
- 旧版预警保留为 fallback。
- V2 预警继续经过数据可信、source health、聚合、去重、限流和合规过滤。
- 增加“今日预警摘要”命令，展示当天预警计数、最近事件、最高等级、数据源状态和说明。

### 5.2 a-stock-data 启动与实盘校验

- 默认配置可切到 `QQ_BOT_REALTIME_SOURCE=a-stock-data`。
- 健康检查能报告 realtime source、adapter 状态、样例 quote/sector 是否可用、是否 stale。
- 新增只读校验脚本，调用样例标的和板块接口，输出 JSON/text，不写真实凭据。
- 校验结论分为 `healthy`、`degraded`、`failed`，并说明是否处于交易时间。

### 5.3 部署稳定性

- launchd/systemd 示例包含真实项目路径占位、env 文件路径、日志路径和健康检查服务/定时器。
- audit log 支持按日期轮转，例如 `qq_bot/data/audit/qq_bot_audit_2026-06-26.jsonl`。
- 每日健康检查可用脚本或服务模板运行。
- 启动脚本能读取 env、使用群号 `1017570665`、启动 `qq_bot.bot`。

### 5.4 产品体验 V2

新增 QQ 命令：

- `今日预警摘要`
- `最近一次推送状态`
- `观察池变化趋势`
- `数据源健康状态`

命令要求：

- 对 `internal` 开放全部；
- 对 `advanced` 开放预警摘要、观察池趋势和数据源健康；
- 对 `basic` 至少开放最近一次推送状态；
- 对 `free_trial` 保留帮助和有限状态；
- 所有输出不含买入、卖出、荐股、带单、保证收益等高风险措辞。

### 5.5 DeepSeek LLM Provider

- 新增 `deepseek` provider。
- 通过环境变量读取 `DEEPSEEK_API_KEY`，不写入仓库。
- 支持 `DEEPSEEK_BASE_URL`，默认 `https://api.deepseek.com`。
- 默认模型可配置，建议 `deepseek-chat`。
- 只发送 evidence pack 白名单字段。
- LLM 输出必须经过 `agent_guardrails`。
- 没有 API key、网络失败、空响应或 guardrail block 时降级到 deterministic evidence summary。

### 5.6 本地群配置与启动验收

- 创建本地 entitlement 文件，把群 `1017570665` 配为 `internal`。
- 提供 credential-free env 示例。
- 给出启动命令：
  - debug dry run；
  - 正式 NapCat 运行；
  - launchd/systemd 挂起方式。
- 真实启动前必须检查 NapCat 是否在线。若 NapCat 未运行，不能声称生产发送已成功。

## 6. 非目标

本阶段不做：

- 真实支付；
- 公开注册；
- 券商接入；
- 自动交易；
- 实盘下单；
- 交易菜单；
- 保存真实 token、secret、API key；
- 绕过合规过滤；
- 在没有 evidence 时让 LLM 自由发挥。

## 7. 数据与状态模型

### 7.1 预警事件记录

新增轻量本地状态记录，字段包括：

- `timestamp`
- `event_type`
- `target`
- `severity`
- `source`
- `data_status`
- `reason`
- `evidence`

该记录仅用于摘要和运维观察，不保存 QQ 原始消息或敏感凭据。

### 7.2 推送状态记录

每次推送记录最近结果：

- `timestamp`
- `target_type`
- `target_id`
- `feature_name`
- `tier`
- `data_status`
- `send_result`

优先复用 audit log，不重复保存正文。

### 7.3 数据源健康状态

健康检查输出：

- realtime source 是否启用；
- adapter 是否可创建；
- sample quote 状态；
- sample sector 状态；
- latest quote time；
- stale 判断；
- trading time 判断；
- 最近 source health fault/recovery。

## 8. DeepSeek 配置

推荐 env：

```bash
QQ_BOT_LLM_ENABLED=true
QQ_BOT_LLM_PROVIDER=deepseek
QQ_BOT_LLM_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_API_KEY=your_api_key_here
```

API key 输入位置：

- 推荐：`config/qq_bot.env`，本地私有文件，不提交；
- 也可：shell 环境变量；
- 不允许：写入 `config/qq_bot.env.example`、PRD、plan、测试 fixture、audit log 或代码常量。

## 9. 验收标准

1. PRD 和 Phase 15-20 plan 文件存在，能覆盖目标 7-13。
2. `QQ_BOT_INTRADAY_V2_ENABLED=true` 时 `MarketWatcher` 注册 V2 job。
3. `QQ_BOT_REALTIME_SOURCE=a-stock-data` 时健康检查能识别并测试 adapter。
4. DeepSeek provider 在无 key 时 fail closed，有 fake client 测试真实请求构造和 evidence-only payload。
5. audit log 默认按日期轮转，旧路径兼容。
6. QQ 命令能返回今日预警摘要、最近一次推送状态、观察池变化趋势、数据源健康状态。
7. 群 `1017570665` 在本地 entitlement 中为 `internal`。
8. 完整测试通过。
9. 如 NapCat 或真实 `a-stock-data` 不可用，最终说明必须明确“代码可启动，但生产发送/实盘实时性尚未被本机运行环境证明”。
