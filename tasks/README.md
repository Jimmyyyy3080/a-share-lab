# QQ 机器人选股智能体 — 开发任务卡

> 基于 `docs/superpowers/specs/2026-06-23-qq-stock-agent-design.md` 拆解的可执行任务
> **重要：以实际文件 `tasks/T-*.md` 为准，本表格仅供参考**

## 工作流程

1. 按 `T-*` 编号顺序逐个实现
2. 每个任务独立可测试
3. 现有 `scripts/` 和 `outputs/` 代码**完全复用，不改动**
4. 所有新代码放在 `qq_bot/` 目录下

## 约定

- Python 虚拟环境：`.venv/bin/python3`
- 项目根：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/`
- 数据输出目录：`outputs/`
- 数据目录：`data/`
- 合规尾注在所有消息中强制追加
- 所有涉及"推荐/建议/买入/卖出"的措辞必须替换为中性表述

## 重要数据源更正

| 文件名 | 实际路径 | 说明 |
|--------|---------|------|
| ~~recent_price_cache.csv~~ | **outputs/full_market_recent_price_cache.csv** | 稳定主行情源，含全市场最新价格、涨跌幅、成交量 |
| ~~agent_stock_pool.json~~ | **outputs/agent_stock_pool.json** | 标准股票池（优先用这个筛选） |

## 任务执行顺序

### Phase 1 — MVP（先跑通核心流程）

| 编号 | 任务 | 关键依赖 |
|------|------|---------|
| **T-01** | 项目骨架 + 依赖安装 | 无 |
| **T-02** | config.py — 全局配置 | T-01 |
| **T-03** | compliance.py — 合规话术过滤 + 强制尾注 | T-02 |
| **T-04** | data_service.py — 查询数据接口（复用现有 outputs/） | T-02 |
| **T-05** | response_templates.py — 回复模板 | T-02, T-03 |
| **T-06** | message_handler.py — 消息路由 + 意图识别（规则引擎） | T-04, T-05 |
| **T-07** | ~~member_manager.py — SQLite会员管理~~ **暂缓** | — |
| **T-08** | market_watcher.py — 盯盘轮询引擎 | T-04, T-05 |
| **T-09** | push_scheduler.py — 定时推送调度 | T-04, T-05 |
| **T-10** | bot.py — 主入口整合 | T-06, T-08, T-09 |

**标注：**
- `~~删除线~~` = 暂缓执行的任务
- T-07（会员管理）在 Phase 1 中跳过；当前不做每日查询限额、不做付费权限，所有本地只读功能先开放，等后续再补权限控制

### Phase 2 — 增强（后续阶段）

| 编号 | 任务 | 说明 |
|------|------|------|
| T-07 | 会员管理（暂缓） | 等产品验证收到钱后再开发 |
| T-11 | 涨停/跌停盯盘 | 基于 full_market_recent_price_cache.csv |
| T-12 | 板块异动盯盘 | 基于 eastmoney_concept_board_summary.csv |
| T-13 | 整系统集成测试 | |
