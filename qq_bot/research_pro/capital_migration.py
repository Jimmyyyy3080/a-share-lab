"""Capital migration story helpers for Research Pro."""

from __future__ import annotations

from typing import Any


def _num(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _name(row: dict[str, Any] | None) -> str:
    return str((row or {}).get("name") or "").strip()


def _category(row: dict[str, Any] | None) -> str:
    return str((row or {}).get("category") or (row or {}).get("theme_family") or "").strip()


def _flow(row: dict[str, Any]) -> float | None:
    return _num(row.get("main_flow_1d_yi"))


def _evidence_line(row: dict[str, Any]) -> str:
    flow = _flow(row)
    flow_text = "资金未核验" if flow is None else f"资金{'净流入' if flow >= 0 else '净流出'}约 {abs(flow):.2f} 亿"
    change = _num(row.get("change_pct"))
    change_text = "涨幅未核验" if change is None else f"涨幅 {change:.2f}%"
    breadth = _num(row.get("breadth"))
    breadth_text = "扩散未核验" if breadth is None else f"扩散 {int(breadth)}"
    return f"{_name(row)}：{change_text}，{flow_text}，{breadth_text}"


def _base_watch_points(destination: str) -> list[str]:
    if destination:
        return [
            f"看{destination}前排能否继续放量",
            "看后排扩散是否继续增加",
            "看资金是否从试探变成连续净流入",
        ]
    return ["看是否出现明确净流入方向", "看前排是否形成持续扩散", "看弱势方向是否继续流出"]


def build_capital_migration_story(
    matrix: dict[str, Any],
    timelines: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic migration story from a cross-section matrix."""

    timeline_aware = bool(timelines)
    scope_prefix = "多日资金时间线显示" if timeline_aware else "仅按单日横截面观察，"
    rows = [row for row in matrix.get("rows") or [] if isinstance(row, dict)]
    positive = [row for row in rows if (_flow(row) is not None and _flow(row) > 0)]
    negative = [row for row in rows if (_flow(row) is not None and _flow(row) < 0)]

    if not rows or not positive and not negative:
        return {
            "migration_type": "weak_no_direction",
            "from": "",
            "to": "",
            "summary": f"{scope_prefix}暂未看到清晰迁移，当前更像等待资金表态。",
            "evidence_lines": [_evidence_line(row) for row in rows[:3]],
            "watch_points": _base_watch_points(""),
            "confidence": "low",
        }

    if negative and not positive:
        weakest = min(negative, key=lambda row: _flow(row) or 0)
        return {
            "migration_type": "risk_off_outflow",
            "from": _name(weakest),
            "to": "",
            "summary": f"{scope_prefix}多个方向资金同步流出，短线先按风险偏好降温处理。",
            "evidence_lines": [_evidence_line(row) for row in negative[:3]],
            "watch_points": _base_watch_points(""),
            "confidence": "medium",
        }

    strongest = max(positive, key=lambda row: (_flow(row) or 0, row.get("total_score") or 0))
    destination = _name(strongest)

    if len(positive) >= 3 and not negative:
        return {
            "migration_type": "broad_rotation",
            "from": "",
            "to": destination,
            "summary": f"{scope_prefix}多方向都有资金试探，{destination}暂时最强，但还不是单一主线集中进攻。",
            "evidence_lines": [_evidence_line(row) for row in positive[:4]],
            "watch_points": _base_watch_points(destination),
            "confidence": "medium",
        }

    if negative:
        source = min(negative, key=lambda row: (_flow(row) or 0, -(row.get("total_score") or 0)))
        source_name = _name(source)
        same_group = _category(source) and _category(source) == _category(strongest)
        if same_group:
            summary = f"{scope_prefix}资金最集中在{destination}，更像在{_category(strongest)}内部轮动，从{source_name}流向{destination}，不是整条线全面撤退。"
            migration_type = "internal_rotation"
        else:
            summary = f"{scope_prefix}资金最集中在{destination}，并出现主线切换迹象，从{source_name}流向{destination}，需要看新方向能否继续扩散。"
            migration_type = "mainline_shift"
        return {
            "migration_type": migration_type,
            "from": source_name,
            "to": destination,
            "summary": summary,
            "evidence_lines": [_evidence_line(strongest), _evidence_line(source)],
            "watch_points": _base_watch_points(destination),
            "confidence": "high" if timeline_aware and strongest.get("role") == "带队" else "medium",
        }

    return {
        "migration_type": "weak_no_direction",
        "from": "",
        "to": destination,
        "summary": f"{scope_prefix}{destination}有资金流入，但缺少明确流出方向配合，暂未看到清晰迁移。",
        "evidence_lines": [_evidence_line(row) for row in positive[:3]],
        "watch_points": _base_watch_points(destination),
        "confidence": "low",
    }
