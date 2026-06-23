# T-07: 会员管理（member_manager.py）

> Phase 1 暂缓执行。当前 QQ 机器人 MVP 不创建 `member_manager.py`，不创建 SQLite 会员库，不做每日限额和付费权限。本文档保留给后续商业化阶段。

## 目标
创建 `qq_bot/member_manager.py`，基于 SQLite 管理会员信息。

## 数据库结构

数据库文件：`qq_bot/data/members.db`

### 表：members
```sql
CREATE TABLE members (
    user_id     INTEGER PRIMARY KEY,        -- QQ号
    plan        TEXT NOT NULL DEFAULT 'free', -- 'free', 'basic', 'advanced'
    expired_at  TEXT,                        -- ISO datetime, NULL = 永不过期
    watchlist   TEXT DEFAULT '[]',           -- 自选股列表 JSON array ["600519","000858"]
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
```

### 表：usage_log（免费用户额度记录）
```sql
CREATE TABLE usage_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    query_date  TEXT NOT NULL,               -- '2026-06-23'
    query_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE(user_id, query_date)
);
```

## 核心接口

```python
class MemberManager:
    def get_member(self, user_id: int) -> Optional[dict]:
        """获取用户信息，包含 plan, expired_at, watchlist"""

    def add_member(self, user_id: int, plan: str, days: int) -> bool:
        """添加/续费会员。days=0 表示永久。"""

    def is_expired(self, user_id: int) -> bool:
        """检查会员是否已过期。免费用户返回 False（永不过期）。"""

    def get_remaining_queries(self, user_id: int) -> int:
        """获取免费用户当日剩余查询次数。VIP 返回 -1（无限）。"""

    def deduct_query(self, user_id: int) -> bool:
        """扣除一次查询额度。返回 False 表示额度已用完。"""

    def get_watchlist(self, user_id: int) -> list[str]:
        """获取自选股列表。"""

    def add_watchlist(self, user_id: int, code: str) -> bool:
        """添加自选股（检查上限）。"""

    def remove_watchlist(self, user_id: int, code: str) -> bool:
        """移除自选股。"""

    def check_feature(self, user_id: int, feature: str) -> tuple[bool, str]:
        """检查用户是否有权使用某功能。
        返回 (allowed, reason_if_denied)
        feature: 'query_stock', 'deep_analysis', 'self_select', 'ai_qa', 'backtest'
        """
```

## 权限规则

| feature | free | basic | advanced |
|---------|------|-------|----------|
| query_stock | 每日5次 | 无限 | 无限 |
| deep_analysis | ❌ | ✅ | ✅ |
| self_select | ❌ | 10只 | 30只 |
| ai_qa | ❌ | ❌ | ✅ |
| backtest | ❌ | ❌ | ✅ |

## 验证
```python
from qq_bot.member_manager import MemberManager

mgr = MemberManager()
mgr.add_member(123456, "basic", 30)

# 检查
member = mgr.get_member(123456)
print(member["plan"])  # basic
print(mgr.is_expired(123456))  # False

# 额度
print(mgr.get_remaining_queries(123456))  # -1 (无限)

# 功能检查
print(mgr.check_feature(123456, "deep_analysis"))  # (True, "")
print(mgr.check_feature(123456, "ai_qa"))          # (False, "需进阶会员")
```
