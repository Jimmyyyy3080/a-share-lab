# T-06: 消息路由 + 意图识别（message_handler.py）

## 目标
创建 `qq_bot/message_handler.py`，接收来自 NapCat 的消息，识别意图，调用对应处理函数，返回合规后的回复。

## 消息来源
NapCat 通过 WebSocket 推送消息，格式为 JSON：
```json
{
    "post_type": "message",
    "message_type": "group" | "private",
    "group_id": 123456789,
    "user_id": 987654321,
    "message": "600519",
    "raw_message": "600519",
    "self_id": 1234567890
}
```

## 意图识别（规则引擎优先）

采用**正则+关键词匹配**的两层架构：

### 第一层：规则引擎匹配

按顺序匹配以下模式：

| 模式 | 正则 | 处理函数 |
|------|------|---------|
| 查大盘 | `^(大盘\|指数\|市场\|上证\|今天大盘)` | `handle_index_query()` |
| 查板块 | `^(板块\|概念\|行业\|热点)` | `handle_sector_query()` |
| 查涨停/跌停 | `^(涨停\|跌停\|封板\|连板)` | `handle_limit_query()` |
| 查个股（代码） | `^(6\|0\|3\|4\|8)\d{5}` | `handle_stock_query(code)` |
| 查个股（名称） | `^[\u4e00-\u9fa5]{2,4}$` | `handle_stock_query(name)` |
| 深度分析 | `^(分析\|深度\|详细\|报告)\\s*.+` | `handle_deep_analysis()` — Phase 1 暂不做会员限制 |
| 今日观察 | `^(选股\|关注\|观察\|信号)` | `handle_daily_picks()` — 输出中性“观察池”，不输出买卖建议 |
| 帮助 | `^(帮助\|菜单\|功能\|help\|?)$` | `handle_help()` |

### 第二层：AI 兜底（Phase 3 实现，Phase 1 先回复帮助信息）

如果以上均不匹配：
```python
# Phase 1: 统一回复帮助信息
response = format_help_reply()
```

## 处理流程

```
用户消息 → parse_intent() → 匹配规则 → 
  ├─ 如果匹配 → 执行本地只读查询 → 合规过滤 → 回复
  └─ 不匹配 → 回复帮助信息
```

## Phase 1 权限策略

T-07 会员管理已暂缓，所以 Phase 1 不接 SQLite 会员、不开启每日限额、不区分 VIP。

实现要求：

- `check_permission(user_id, feature)` 可以保留为轻量函数，但必须始终返回 `(True, "")`；
- 不 import `qq_bot.member_manager`；
- 回复模板里不要出现“升级 VIP”“今日次数已用完”等收费话术；
- 后续恢复会员时，再接回 `member_manager.py` 和 SQLite。

```python
def check_permission(user_id: int, feature: str) -> tuple[bool, str]:
    """Phase 1: 会员系统暂缓，所有本地只读功能先开放。"""
    return True, ""
```

## 回复路径

回复通过 NapCat HTTP API 发送：
```
POST http://127.0.0.1:10800/send_group_msg
{"group_id": group_id, "message": response}

POST http://127.0.0.1:10800/send_private_msg
{"user_id": user_id, "message": response}
```

封装成：
```python
def send_message(target_type: str, target_id: int, message: str) -> bool:
    """通过 NapCat HTTP API 发送消息。"""
```

## 验证

```python
from qq_bot.message_handler import parse_intent

# 测试各种意图
tests = ["600519", "茅台", "大盘", "板块", "涨停", "分析600519", "观察", "help"]
for t in tests:
    intent = parse_intent(t)
    print(f"{t:12s} → {intent}")
```
