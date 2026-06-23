"""Global configuration for the Phase 1 QQ stock-selection bot."""

from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DATA_DIR = PROJECT_ROOT / "data"
QQ_BOT_DIR = PROJECT_ROOT / "qq_bot"

NAPCAT_HTTP_URL = "http://127.0.0.1:10800"
NAPCAT_WS_URL = "ws://127.0.0.1:10801"
BOT_QQ = 1234567890

WATCH_INTERVAL_SECONDS = 300
PLATE_WATCH_INTERVAL_SECONDS = 60
ROCKET_THRESHOLD_PCT = 5.0
PLATE_RISE_THRESHOLD_PCT = 3.0

DISCLAIMER = (
    "⚠️ 以上内容由量化模型自动生成，仅供参考，"
    "不构成投资建议，股市有风险，入市需谨慎"
)
