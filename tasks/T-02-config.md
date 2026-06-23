# T-02: config.py — 全局配置模块

## 目标
创建 `qq_bot/config.py`，集中管理所有配置项，包含：
- NapCat 连接地址和端口
- 数据文件路径（复用现有 outputs/）
- 盯盘参数
- 合规尾注

> Phase 1 暂缓会员管理，不配置会员套餐价格和每日查询限额。

## 配置内容

```python
# qq_bot/config.py

from pathlib import Path

# ── 路径 ──
PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"
QQ_BOT_DIR = PROJECT_ROOT / "qq_bot"

# ── NapCat 连接配置 ──
NAPCAT_HTTP_URL = "http://127.0.0.1:10800"   # NapCat HTTP API 地址
NAPCAT_WS_URL = "ws://127.0.0.1:10801"      # NapCat WebSocket 地址
BOT_QQ = 1234567890                           # 你的机器人 QQ 号（部署时修改）

# ── 盯盘参数 ──
WATCH_INTERVAL_SECONDS = 300                  # Phase 1 轮询间隔；当前不是实时行情流
PLATE_WATCH_INTERVAL_SECONDS = 60             # 板块轮询间隔
ROCKET_THRESHOLD_PCT = 5.0                    # 火箭发射涨幅阈值
PLATE_RISE_THRESHOLD_PCT = 3.0                # 板块异动涨幅阈值

# ── 合规 ──
DISCLAIMER = (
    "⚠️ 以上内容由量化模型自动生成，仅供参考，"
    "不构成投资建议，股市有风险，入市需谨慎"
)
```

### 会员配置说明

会员套餐、价格、每日限额、SQLite 会员库全部放到 T-07 后续阶段，不进入 Phase 1。

## 验证
```python
from qq_bot.config import NAPCAT_HTTP_URL, DISCLAIMER, WATCH_INTERVAL_SECONDS
print(f"NapCat: {NAPCAT_HTTP_URL}")
print(f"盯盘间隔: {WATCH_INTERVAL_SECONDS} 秒")
print(f"免责声明: {DISCLAIMER}")
```
