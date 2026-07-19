"""Cross-section matrix scoring for Research Pro."""

from __future__ import annotations

from typing import Any


ROLE_KEYS = {
    "带队": "leaders",
    "补涨": "followers",
    "掉队": "laggards",
    "假强": "false_strength",
    "观察": "watch_only",
}


def _maybe_num(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _bounded(value: float, maximum: float) -> float:
    return round(max(0.0, min(maximum, value)), 2)


def _momentum_score(change: float | None) -> float | None:
    if change is None:
        return None
    return _bounded((change + 1.0) * 3.0, 25.0)


def _capital_score(flow: float | None) -> float | None:
    if flow is None:
        return None
    if flow <= 0:
        return 0.0
    return _bounded(flow * 1.8, 25.0)


def _breadth_score(breadth: float | None) -> float | None:
    if breadth is None:
        return None
    return _bounded(breadth * 0.25, 20.0)


def _leadership_score(leaders: float | None) -> float | None:
    if leaders is None:
        return None
    return _bounded(leaders * 2.2, 15.0)


def _catalyst_score(value: float | None) -> float | None:
    if value is None:
        return None
    return _bounded(value / 100 * 15.0, 15.0)


def _role(change: float | None, flow: float | None, breadth: float | None, leaders: float | None) -> str:
    if change is None:
        return "观察"
    if change >= 3 and flow is not None and flow <= 0 and breadth is not None and breadth < 25:
        return "假强"
    if change < 0 or (flow is not None and flow < 0 and breadth is not None and breadth < 25):
        return "掉队"
    if change >= 3 and flow is not None and flow > 5 and breadth is not None and breadth >= 40 and leaders is not None and leaders >= 2:
        return "带队"
    if change > 0 and flow is not None and flow > 0:
        return "补涨"
    return "观察"


def _fmt_pct(value: float | None) -> str:
    return "涨幅未核验" if value is None else f"涨幅 {value:.2f}%"


def _fmt_flow(value: float | None) -> str:
    if value is None:
        return "资金未核验"
    direction = "净流入" if value >= 0 else "净流出"
    return f"资金{direction}约 {abs(value):.2f} 亿"


def _fmt_breadth(value: float | None) -> str:
    return "扩散未核验" if value is None else f"扩散 {int(value)}"


def _reason(name: str, role: str, change: float | None, flow: float | None, breadth: float | None, leaders: float | None) -> str:
    pieces = [_fmt_pct(change), _fmt_flow(flow), _fmt_breadth(breadth)]
    if leaders is not None:
        pieces.append(f"前排 {int(leaders)} 个")
    if role == "带队":
        tail = "价格、资金、扩散同步，队形最完整。"
    elif role == "补涨":
        tail = "有资金跟随，但强度弱于第一梯队。"
    elif role == "假强":
        tail = "价格先冲，资金或扩散确认不足。"
    elif role == "掉队":
        tail = "资金和扩散偏弱，暂时掉出主线节奏。"
    else:
        tail = "证据还不够完整，先放观察位。"
    return f"{name}：{'，'.join(pieces)}，{tail}"


def _summary(rows: list[dict[str, Any]], label: str, fallback: str) -> str:
    if not rows:
        return fallback
    names = "、".join(str(row.get("name") or "") for row in rows[:3] if row.get("name"))
    return f"{label}：{names}。{rows[0].get('reason') or ''}".strip()


def build_cross_section_matrix(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a role-ranked matrix from sector/theme rows."""

    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        change = _maybe_num(row.get("change_pct"))
        flow = _maybe_num(row.get("main_flow_1d_yi"))
        breadth = _maybe_num(row.get("breadth"))
        leaders = _maybe_num(row.get("leader_count"))
        catalyst_raw = _maybe_num(row.get("catalyst_score"))
        role = _role(change, flow, breadth, leaders)
        item = dict(row)
        quality_flags: list[str] = []
        if change is None:
            quality_flags.append("momentum_missing")
        if flow is None:
            quality_flags.append("capital_missing")
        if breadth is None:
            quality_flags.append("breadth_missing")
        if leaders is None:
            quality_flags.append("leadership_missing")
        if catalyst_raw is None:
            quality_flags.append("catalyst_missing")
        components = {
            "momentum_score": (_momentum_score(change), 25),
            "capital_score": (_capital_score(flow), 25),
            "breadth_score": (_breadth_score(breadth), 20),
            "leadership_score": (_leadership_score(leaders), 15),
            "catalyst_score": (_catalyst_score(catalyst_raw), 15),
        }
        available_weight = sum(weight for score, weight in components.values() if score is not None)
        raw_score = sum(score for score, _weight in components.values() if score is not None)
        total_score = round(raw_score / available_weight * 100.0, 2) if available_weight else None
        coverage = round(available_weight / 100.0, 4)
        item.update(
            {
                **{key: value[0] for key, value in components.items()},
                "role": role,
                "quality_flags": quality_flags,
                "available_weight": available_weight,
                "coverage": coverage,
                "total_score": total_score,
                "ranking_score": round((total_score or 0.0) * coverage, 2),
            }
        )
        item["reason"] = _reason(name, role, change, flow, breadth, leaders)
        normalized.append(item)

    normalized.sort(key=lambda item: item["ranking_score"], reverse=True)
    grouped = {value: [] for value in ROLE_KEYS.values()}
    for item in normalized:
        grouped[ROLE_KEYS[item["role"]]].append(item)

    return {
        "status": "ok" if len(normalized) >= 2 else "insufficient_evidence",
        "sample_size": len(normalized),
        "rows": normalized,
        **grouped,
        "summary": {
            "leaders": _summary(grouped["leaders"], "带队", "带队：暂未形成明确主攻方向。"),
            "followers": _summary(grouped["followers"], "补涨", "补涨：暂未形成明确补涨方向。"),
            "laggards": _summary(grouped["laggards"], "掉队", "掉队：暂未发现明显掉队方向。"),
            "false_strength": _summary(grouped["false_strength"], "假强", "假强：暂未发现明显假强方向。"),
            "watch_only": _summary(grouped["watch_only"], "观察", "观察：暂无证据完整的观察方向。"),
        },
    }
