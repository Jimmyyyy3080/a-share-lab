"""读取策略中文解释配置。

配置文件为 config/strategy_explanations.yml。为了让日报离线可用：
1. 优先使用 PyYAML；
2. 如果当前环境没有 PyYAML，则使用轻量解析器读取本项目固定格式。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPLANATION_PATH = PROJECT_ROOT / "config" / "strategy_explanations.yml"


def _parse_simple_yaml(text: str) -> dict[str, dict[str, Any]]:
    """解析本项目固定结构的简化 YAML。"""
    result: dict[str, dict[str, Any]] = {}
    current_strategy = ""
    current_list_key = ""

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue

        if not line.startswith(" ") and line.endswith(":"):
            current_strategy = line[:-1].strip()
            result[current_strategy] = {}
            current_list_key = ""
            continue

        if not current_strategy:
            continue

        stripped = line.strip()
        if stripped.startswith("- ") and current_list_key:
            result[current_strategy].setdefault(current_list_key, []).append(stripped[2:].strip())
            continue

        if ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip()
            value = value.strip()
            if value:
                result[current_strategy][key] = value
                current_list_key = ""
            else:
                result[current_strategy][key] = []
                current_list_key = key

    return result


def load_strategy_explanations() -> dict[str, dict[str, Any]]:
    """读取策略解释配置。"""
    if not EXPLANATION_PATH.exists():
        return {}

    text = EXPLANATION_PATH.read_text(encoding="utf-8")
    try:
        import yaml

        data = yaml.safe_load(text) or {}
        if isinstance(data, dict):
            return data
    except Exception:
        pass

    return _parse_simple_yaml(text)


def explanation_for(strategy_name: str, explanations: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """返回单个策略解释，缺失时给出安全默认值。"""
    item = explanations.get(strategy_name, {})
    return {
        "strategy_name": item.get("strategy_name", strategy_name),
        "chinese_name": item.get("chinese_name", strategy_name),
        "meaning": item.get("meaning", "暂无策略解释，请人工补充。"),
        "measured_indicators": item.get("measured_indicators", []),
        "signal_interpretation": item.get("signal_interpretation", "暂无信号解释。"),
        "suitable_market_environment": item.get("suitable_market_environment", "暂无适用环境说明。"),
        "false_signal_risk": item.get("false_signal_risk", "暂无误判风险说明。"),
        "risk_note": item.get("risk_note", "仅作为研究信号，不构成交易建议。"),
    }
