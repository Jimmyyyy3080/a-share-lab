# T-03: compliance.py — 合规话术过滤 + 强制尾注

## 目标
创建 `qq_bot/compliance.py`，提供两个核心功能：
1. **禁用词汇拦截替换** — 检查输入/输出中是否包含禁止词汇
2. **强制尾注追加** — 在所有消息末尾自动添加合规声明

## 代码内容

```python
# qq_bot/compliance.py

import re
from typing import Optional

from qq_bot.config import DISCLAIMER

# ── 禁止词汇（AI/用户输入中检测，输出中自动替换） ──
BANNED_WORDS = {
    "推荐", "买入", "卖出", "建仓", "清仓",
    "上车", "抄底", "追高", "出货", "加仓", "减仓",
    "重仓", "满仓", "全仓", "梭哈", "割肉",
    "带单", "指导操作", "包赚", "稳赚", "保证收益",
    "内幕", "内部消息",
}

# ── 合规替换映射（用户说了禁用词时，回复中自动转换为中性表述） ──
REPLACEMENTS = {
    "推荐": "观察到",
    "买入": "关注",
    "卖出": "观察",
    "建仓": "关注",
    "清仓": "退出观察",
    "上车": "关注",
    "抄底": "观察到低位",
    "追高": "观察到高位",
    "出货": "观察到抛压",
    "加仓": "追加关注",
    "减仓": "减少关注",
    "重仓": "集中关注",
    "满仓": "全部关注",
    "梭哈": "全部配置",
    "割肉": "止损信号",
    "推荐股票": "观察到的品种",
    "荐股": "观察品种",
}


def contains_banned_words(text: str) -> list[str]:
    """检查文本中是否包含禁用词汇，返回匹配的禁用词列表。"""
    found = []
    for word in BANNED_WORDS:
        if word in text:
            found.append(word)
    return found


def sanitize_output(text: str) -> str:
    """将输出中的禁用词替换为中性表述。"""
    for banned, replacement in REPLACEMENTS.items():
        text = text.replace(banned, replacement)
    return text


def append_disclaimer(text: str) -> str:
    """在文本末尾追加合规尾注（如尚未包含）。"""
    disclaimer_text = f"\n{DISCLAIMER}"
    if DISCLAIMER not in text:
        return text + disclaimer_text
    return text


def finalize_output(text: str) -> str:
    """完整的输出处理管线：替换禁用词 + 追加尾注。"""
    text = sanitize_output(text)
    text = append_disclaimer(text)
    return text
```

## 验证
```python
from qq_bot.compliance import finalize_output, contains_banned_words

# 测试替换
result = finalize_output("推荐买入600519贵州茅台")
print(result)
# 应输出："关注600519贵州茅台\n⚠️ 以上内容..."

# 测试合规检查
print(contains_banned_words("这个票可以买入吗"))  # ['买入']
print(contains_banned_words("这个票怎么看"))        # []
```
