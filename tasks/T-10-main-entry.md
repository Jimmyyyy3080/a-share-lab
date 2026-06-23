# T-10: 主入口（bot.py）— 整合所有模块

## 目标
创建 `qq_bot/bot.py` 作为整个机器人的启动入口，整合 NapCat WebSocket 消息接收 + 消息路由 + 盯盘引擎 + 定时推送。

## 架构

```
bot.py (主入口)
├── 连接 NapCat WebSocket（接收消息）
│   └── 每收到消息 → message_handler.parse_intent() → 处理 → 回复
├── 启动 MarketWatcher（盯盘轮询）
│   └── 交易时段每300秒扫描一次，发现新异动推送到群
├── 启动 PushScheduler（定时推送）
│   └── 08:45/11:30/15:00/15:30/20:00 按计划推送
└── 信号处理（优雅关闭）
```

## WebSocket 接收消息

NapCat 通过 WebSocket 推送消息，需用 `websockets` 或 `httpx` 建立连接：

```python
import asyncio
import json
import websockets

from qq_bot.config import NAPCAT_WS_URL
from qq_bot.message_handler import handle_message


async def listen_ws(target_groups: list[int]):
    """连接 NapCat WebSocket 并接收消息。"""
    async with websockets.connect(NAPCAT_WS_URL) as ws:
        async for raw in ws:
            data = json.loads(raw)
            # 只处理消息事件
            if data.get("post_type") == "message":
                response = handle_message(data, target_groups)
                # handle_message 内部已经通过 NapCat HTTP API 发送回复
```

## 启动逻辑

```python
def main():
    # 配置
    target_groups = [123456789]  # 要推送的群号，部署时修改

    # 启动所有模块
    from qq_bot.market_watcher import MarketWatcher
    from qq_bot.push_scheduler import PushScheduler

    watcher = MarketWatcher()
    watcher.start(groups=target_groups)

    scheduler = PushScheduler(target_groups=target_groups)
    scheduler.start()

    print(f"[Bot] 启动完成，监听群: {target_groups}")

    # 启动 WebSocket 监听（阻塞）
    asyncio.run(listen_ws(target_groups))
```

## Phase 1 简化说明

在 Phase 1 中：
- NapCat 连接可先打印日志代替真实发送（方便本地测试没装 NapCat 的环境）
- 通过 `DEBUG_MODE = True` 开关控制
- WebSocket 监听：如果没装 NapCat，使用 `asyncio.sleep(3600)` 代替（即只跑定时任务和盯盘，不接收消息）
- 盯盘频率沿用 T-08：300 秒，不再使用 30 秒

## 验证

```python
# 1. 测试模块导入
python3 -c "from qq_bot.bot import main; print('导入成功 ✅')"

# 2. 启动调试模式（不连 NapCat）
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab
source .venv/bin/activate
python3 -c "
from qq_bot.market_watcher import MarketWatcher
from qq_bot.push_scheduler import PushScheduler

# 只启动盯盘（不连接 WebSocket）
w = MarketWatcher()
w.start(groups=[123456789])
print('Watcher 已启动，交易时段每300秒检测一次...')
import time
time.sleep(5)  # 等几秒看输出
w.stop()
print('已停止 ✅')
"
```
