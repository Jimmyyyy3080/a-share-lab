# T-01: 项目骨架 + 依赖安装

## 目标
在 `a-share-lab/qq_bot/` 下创建机器人项目的目录结构，并安装运行所需的 Python 依赖。

## 文件结构
```
a-share-lab/
├── qq_bot/                    # QQ 机器人模块（新增）
│   ├── __init__.py
│   ├── config.py              # 配置（端口、token、数据路径等）
│   ├── bot.py                 # 主入口（启动管理）
│   ├── message_handler.py     # 消息路由 + 意图识别
│   ├── market_watcher.py      # 盯盘轮询引擎
│   ├── push_scheduler.py      # 定时推送调度
│   ├── response_templates.py  # 回复模板
│   ├── compliance.py          # 合规话术过滤
│   └── data/                  # 运行时数据目录（Phase 1 可为空）
```

> Phase 1 暂缓会员管理，因此不创建 `member_manager.py`，也不创建 SQLite 会员库。后续商业化验证后再按 T-07 补。

## 依赖安装

在 `.venv` 中安装缺失的包：
```
source .venv/bin/activate
pip install fastapi uvicorn apscheduler httpx websockets
```

`httpx` 用于与 NapCat 的 HTTP API 通信。

## 环境说明

- 当前在本地 macOS 开发，部署到腾讯云时再改连接地址
- 虚拟环境：`.venv/bin/python3`
- 所有路径相对于项目根：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/`

## 验证
```bash
source .venv/bin/activate
python3 -c "import fastapi, uvicorn, apscheduler, httpx; print('所有依赖已安装 ✅')"
```
