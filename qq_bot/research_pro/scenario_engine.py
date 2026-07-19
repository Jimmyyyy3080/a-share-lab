"""Evidence-bound scenario paths for Research Pro."""

from __future__ import annotations

from typing import Any


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _pct(score: float, confidence: str) -> tuple[int, int, int]:
    if confidence == "low":
        return 20, 35, 45
    if score >= 75:
        return 45, 35, 20
    if score >= 60:
        return 35, 40, 25
    return 25, 40, 35


def _flow_yi(pack: dict[str, Any]) -> float | None:
    periods = (pack.get("capital_flow") or {}).get("periods") if isinstance(pack.get("capital_flow"), dict) else {}
    if not isinstance(periods, dict):
        return None
    values = [float(value) for value in periods.values() if value is not None and value != ""]
    return sum(values) / 100000000 if values else None


def _bounded(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 4)


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _names(rows: Any) -> list[str]:
    if not isinstance(rows, list):
        return []
    values: list[str] = []
    for item in rows:
        if isinstance(item, dict):
            name = _clean(item.get("name") or item.get("label") or item.get("theme"))
        else:
            name = _clean(item)
        if name and name not in values:
            values.append(name)
    return values


def _comparison_role_names(comparison: dict[str, Any], key: str, role_label: str) -> list[str]:
    names = _names(comparison.get(key))
    matrix = comparison.get("matrix") if isinstance(comparison.get("matrix"), dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("role") != role_label:
            continue
        name = _clean(row.get("name") or row.get("label"))
        if name and name not in names:
            names.append(name)
    return names[:4]


def _comparison_roles(comparison: dict[str, Any] | None) -> dict[str, list[str]]:
    comparison = comparison if isinstance(comparison, dict) else {}
    return {
        "leaders": _comparison_role_names(comparison, "leaders", "带队"),
        "followers": _comparison_role_names(comparison, "followers", "补涨"),
        "laggards": _comparison_role_names(comparison, "laggards", "掉队"),
        "false_strength": _comparison_role_names(comparison, "false_strength", "假强"),
    }


def _join_names(values: list[str], fallback: str) -> str:
    return "、".join(values[:4]) if values else fallback


def _role_read(roles: dict[str, list[str]]) -> str:
    return "；".join(
        [
            f"带队：{_join_names(roles['leaders'], '暂未形成明确带队方向')}",
            f"补涨：{_join_names(roles['followers'], '暂未形成明确补涨方向')}",
            f"掉队：{_join_names(roles['laggards'], '暂未发现明显掉队方向')}",
            f"假强：{_join_names(roles['false_strength'], '暂未发现明显假强方向')}",
        ]
    )


def _first(values: list[str], fallback: str) -> str:
    return values[0] if values else fallback


def _capital_read(
    pack: dict[str, Any],
    comparison: dict[str, Any] | None,
    flow_yi: float | None,
) -> str:
    comparison = comparison if isinstance(comparison, dict) else {}
    story = comparison.get("capital_migration_story") if isinstance(comparison.get("capital_migration_story"), dict) else {}
    summary = _clean(story.get("summary"))
    if summary:
        return summary.rstrip("。")
    migration = _clean(comparison.get("capital_migration"))
    if migration:
        return migration.rstrip("。")
    continuity = (pack.get("capital_timeline") or {}).get("continuity") if isinstance(pack.get("capital_timeline"), dict) else {}
    continuity_text = _clean((continuity or {}).get("explanation")) if isinstance(continuity, dict) else ""
    if continuity_text:
        return continuity_text.rstrip("。")
    if flow_yi is not None and flow_yi > 0:
        return f"资金合计净流入约 {abs(flow_yi):.2f} 亿，先看这笔钱能否继续留在主线里"
    if flow_yi is not None and flow_yi < 0:
        return f"资金合计净流出约 {abs(flow_yi):.2f} 亿，说明承接还需要继续验证"
    return "资金连续性还不清晰，先看下一轮放量和扩散能否同步出现"


def _catalyst_read(pack: dict[str, Any]) -> str:
    conviction = pack.get("catalyst_conviction") if isinstance(pack.get("catalyst_conviction"), dict) else {}
    summary = _clean(conviction.get("summary")) if conviction else ""
    if summary:
        return summary.rstrip("。")
    catalyst_pack = pack.get("catalyst_pack") if isinstance(pack.get("catalyst_pack"), dict) else {}
    items = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    verified = [
        _clean(item.get("summary") or item.get("title") or item.get("label"))
        for item in items
        if isinstance(item, dict) and item.get("evidence_status") == "verified"
    ]
    verified = [value for value in verified if value]
    if verified:
        return "；".join(verified[:2]).rstrip("。")
    return "暂未看到足够硬的事件催化，更多看资金和价格自己能否走出持续性"


def _scenario_desk_read(
    path: str,
    sector: str,
    roles: dict[str, list[str]],
    capital_text: str,
    catalyst_text: str,
    inputs: dict[str, Any],
) -> str:
    leader = _first(roles["leaders"], sector)
    follower = _first(roles["followers"], "后排补涨方向")
    laggard = _first(roles["laggards"], "弱势方向")
    fake = _first(roles["false_strength"], "冲高但资金确认不足的方向")
    leader_strength = _num(inputs.get("leader_strength"))
    capital_strength = _num(inputs.get("capital_strength"))
    catalyst_strength = _num(inputs.get("catalyst_strength"))
    evidence_coverage = _num(inputs.get("evidence_coverage"))
    if evidence_coverage < 0.65 or (
        leader_strength < 0.35 and capital_strength < 0.6 and catalyst_strength < 0.35
    ):
        return (
            f"{sector}目前队形不够清楚，{capital_text}。"
            "这种证据厚度下不做强推演，先等带队方向和资金连续性出来。"
        )
    if path == "A":
        return (
            f"{leader}继续带队时，先看前排能否稳住成交；"
            f"如果{follower}开始补涨，说明资金不是只顶一两个点。"
            f"{catalyst_text}。"
        )
    if path == "B":
        return (
            f"资金可能在{leader}和{follower}之间做内部轮动，"
            f"{fake}如果只冲价格不放量，容易变成假强；{laggard}继续弱则说明分歧还没结束。"
        )
    return (
        f"如果{leader}前排承接断掉，{follower}也补不上，"
        f"资金容易从{sector}切走；这时{laggard}扩大走弱就是退潮信号。"
    )


def _next_days(path: str, sector: str, roles: dict[str, list[str]]) -> list[str]:
    leader = _first(roles["leaders"], sector)
    follower = _first(roles["followers"], "补涨方向")
    laggard = _first(roles["laggards"], "掉队方向")
    fake = _first(roles["false_strength"], "假强方向")
    if path == "A":
        return [
            f"明日：看{leader}前排是否继续放量，不能只靠单点急拉。",
            f"1-3日：看{follower}能否补涨扩散，决定这条线是不是有队形。",
            f"3-5日：看资金是否继续留在{sector}，以及{laggard}是否停止拖后腿。",
        ]
    if path == "B":
        return [
            f"明日：看{leader}高位分歧后有没有修复。",
            f"1-3日：看资金是否从{leader}切到{follower}，还是快速轮动没有主心骨。",
            f"3-5日：看{fake}是否兑现回落，避免把假强当主线。",
        ]
    return [
        f"明日：看{leader}是否放量失败或冲高回落。",
        f"1-3日：看{follower}是否补涨失败，若失败说明扩散断层。",
        f"3-5日：看资金是否迁出{sector}，以及{laggard}是否继续扩大走弱。",
    ]


def extract_scenario_inputs(
    pack: dict[str, Any],
    scorecard: dict[str, Any] | None = None,
    comparison: dict[str, Any] | None = None,
) -> dict[str, float]:
    scorecard = scorecard if isinstance(scorecard, dict) else {}
    comparison = comparison if isinstance(comparison, dict) else {}
    total = _num(scorecard.get("total"))
    score_strength = _bounded(total / 100)

    capital_strength = 0.5
    dimensions = scorecard.get("dimensions") if isinstance(scorecard.get("dimensions"), dict) else {}
    if dimensions:
        valid_count = sum(
            1
            for item in dimensions.values()
            if isinstance(item, dict)
            and bool(item.get("valid") if "valid" in item else item.get("score") is not None)
        )
        evidence_coverage = _bounded(valid_count / len(dimensions))
    else:
        confidence = _clean(scorecard.get("confidence"))
        evidence_coverage = 1.0 if confidence == "high" else 0.7 if confidence == "medium" else 0.4
    capital_dim = dimensions.get("capital_continuity") if isinstance(dimensions.get("capital_continuity"), dict) else {}
    if capital_dim and capital_dim.get("score") is not None:
        capital_strength = _bounded(_num(capital_dim.get("score")) / max(_num(capital_dim.get("weight")), 1))
    continuity = (pack.get("capital_timeline") or {}).get("continuity") if isinstance(pack.get("capital_timeline"), dict) else {}
    continuity = continuity if isinstance(continuity, dict) else {}
    label = str(continuity.get("label") or "")
    if label == "continuous_inflow":
        capital_strength = max(capital_strength, 0.85)
    elif label == "rebound":
        capital_strength = max(capital_strength, 0.65)
    elif label in {"cliff_outflow", "continuous_outflow"}:
        capital_strength = min(capital_strength, 0.2)
    elif not capital_dim:
        flow = _flow_yi(pack)
        capital_strength = 0.7 if flow is not None and flow > 0 else 0.3 if flow is not None and flow < 0 else 0.5

    conviction = pack.get("catalyst_conviction") if isinstance(pack.get("catalyst_conviction"), dict) else {}
    if conviction:
        catalyst_strength = _bounded(_num(conviction.get("score")) / 100)
    else:
        catalyst_pack = pack.get("catalyst_pack") if isinstance(pack.get("catalyst_pack"), dict) else {}
        catalysts = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
        verified = [item for item in catalysts if isinstance(item, dict) and item.get("evidence_status") == "verified"]
        high = [item for item in verified if item.get("confidence") == "high"]
        catalyst_strength = 1.0 if high else _bounded(0.45 + len(verified) * 0.2) if verified else 0.0

    roles = _comparison_roles(comparison)
    leader_strength = _bounded(
        0.25
        + min(len(roles["leaders"]), 3) * 0.22
        + min(len(roles["followers"]), 3) * 0.08
        - min(len(roles["false_strength"]), 3) * 0.12
    )

    risk_dim = dimensions.get("risk") if isinstance(dimensions.get("risk"), dict) else {}
    if risk_dim and risk_dim.get("score") is not None:
        risk_score = _num(risk_dim.get("score"))
        risk_weight = max(_num(risk_dim.get("weight")), 1)
        negatives = risk_dim.get("negative") if isinstance(risk_dim.get("negative"), list) else []
        risk_pressure = _bounded((1 - risk_score / risk_weight) + min(len(negatives), 3) * 0.08)
    else:
        quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
        risk_pressure = 0.5 if abs(_num(quote.get("change_pct"))) >= 8 else 0.2

    quote = pack.get("quote") if isinstance(pack.get("quote"), dict) else {}
    quote_change = _num(quote.get("change_pct"))
    price_momentum = max(-1.0, min(1.0, quote_change / 8.0))

    return {
        "score_strength": score_strength,
        "capital_strength": _bounded(capital_strength),
        "catalyst_strength": _bounded(catalyst_strength),
        "leader_strength": _bounded(leader_strength),
        "risk_pressure": _bounded(risk_pressure),
        "evidence_coverage": evidence_coverage,
        "price_momentum": round(price_momentum, 4),
    }


def calculate_path_probabilities(inputs: dict[str, Any]) -> dict[str, int]:
    """Return internal heuristic weights; these are not calibrated probabilities."""
    score = _bounded(_num(inputs.get("score_strength")))
    capital = _bounded(_num(inputs.get("capital_strength")))
    catalyst = _bounded(_num(inputs.get("catalyst_strength")))
    leader = _bounded(_num(inputs.get("leader_strength")))
    risk = _bounded(_num(inputs.get("risk_pressure")))
    coverage_raw = inputs.get("evidence_coverage")
    coverage = 1.0 if coverage_raw is None else _bounded(_num(coverage_raw))
    momentum = max(-1.0, min(1.0, _num(inputs.get("price_momentum"))))

    coverage_gap = 1 - coverage
    a = (
        18
        + score * 26
        + capital * 22
        + catalyst * 12
        + leader * 10
        - risk * 18
        + max(momentum, 0) * 10
        - coverage_gap * 20
    )
    c = (
        10
        + risk * 25
        + (1 - score) * 10
        + (1 - capital) * 6
        - catalyst * 8
        - leader * 3
        + max(-momentum, 0) * 12
        + coverage_gap * 8
    )
    b = 100 - a - c
    b += coverage_gap * 12
    values = {"A": max(8.0, a), "B": max(12.0, b), "C": max(8.0, c)}
    if 0.4 <= score <= 0.65 and capital < 0.6 and catalyst < 0.4 and leader < 0.4 and risk < 0.6:
        values["A"] = max(8.0, values["A"] - 6)
        values["B"] += 12
        values["C"] = max(8.0, values["C"] - 6)
    total = sum(values.values())
    rounded = {key: int(round(value / total * 100)) for key, value in values.items()}
    drift = 100 - sum(rounded.values())
    if drift:
        largest = max(rounded, key=rounded.get)
        rounded[largest] += drift
    return rounded


def _relative_likelihoods(weights: dict[str, int], *, evidence_coverage: float) -> dict[str, str]:
    if evidence_coverage < 0.65:
        return {"A": "不确定", "B": "不确定", "C": "不确定"}
    ordered = sorted(weights, key=lambda key: weights[key], reverse=True)
    labels = ["相对更高", "中等", "相对较低"]
    return {key: labels[index] for index, key in enumerate(ordered)}


def _basis(pack: dict[str, Any], score: dict[str, Any], comparison: dict[str, Any] | None) -> str:
    primary = (pack.get("sector_context") or {}).get("primary") if isinstance(pack.get("sector_context"), dict) else {}
    primary = primary if isinstance(primary, dict) else {}
    sector = primary.get("name") or "所属方向"
    change_raw = primary.get("change_pct")
    up_count_raw = primary.get("up_count")
    flow = _flow_yi(pack)
    pieces = []
    if change_raw is not None and change_raw != "":
        pieces.append(f"{sector}涨幅 {float(change_raw):.2f}%")
    else:
        pieces.append(f"{sector}涨幅未核验")
    if up_count_raw is not None and up_count_raw != "":
        pieces.append(f"扩散约 {int(float(up_count_raw))} 只个股")
    else:
        pieces.append("扩散数据未核验")
    if flow is not None:
        direction = "净流入" if flow > 0 else "净流出"
        pieces.append(f"资金合计{direction}约 {abs(flow):.2f} 亿" if flow else "资金净额为 0.00 亿")
    contributors = score.get("positive_contributors") if isinstance(score.get("positive_contributors"), list) else []
    if contributors:
        pieces.append(str(contributors[0]))
    if comparison and comparison.get("capital_migration"):
        pieces.append(str(comparison.get("capital_migration")))
    return "；".join(piece for piece in pieces if piece).rstrip("。； ")


def build_scenarios(
    pack: dict[str, Any],
    score: dict[str, Any],
    comparison: dict[str, Any] | None = None,
    scorecard: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    primary = (pack.get("sector_context") or {}).get("primary") if isinstance(pack.get("sector_context"), dict) else {}
    primary = primary if isinstance(primary, dict) else {}
    sector = primary.get("name") or "所属方向"
    up_count_value = primary.get("up_count")
    up_count = int(float(up_count_value)) if up_count_value is not None and up_count_value != "" else None
    flow = _flow_yi(pack)
    scorecard_for_inputs = scorecard if isinstance(scorecard, dict) else score
    inputs = extract_scenario_inputs(pack, scorecard_for_inputs, comparison)
    probabilities = calculate_path_probabilities(inputs)
    likelihoods = _relative_likelihoods(
        probabilities,
        evidence_coverage=_bounded(_num(inputs.get("evidence_coverage"))),
    )
    basis = _basis(pack, score, comparison)
    roles = _comparison_roles(comparison)
    role_text = _role_read(roles)
    capital_text = _capital_read(pack, comparison, flow)
    catalyst_text = _catalyst_read(pack)
    continuity = (pack.get("capital_timeline") or {}).get("continuity") if isinstance(pack.get("capital_timeline"), dict) else {}
    continuity_text = str((continuity or {}).get("explanation") or "").strip() if isinstance(continuity, dict) else ""
    if continuity_text and continuity_text not in basis:
        basis = f"{basis}；{continuity_text}" if basis else continuity_text
    catalyst_pack = pack.get("catalyst_pack") if isinstance(pack.get("catalyst_pack"), dict) else {}
    catalysts = catalyst_pack.get("items") if isinstance(catalyst_pack.get("items"), list) else []
    catalyst_trigger = "已验证催化继续被资金确认" if catalysts else "新增催化或资金证据出现"
    capital_turn = "资金由净流入转为净流出" if flow is not None and flow > 0 else "资金流出继续扩大" if flow is not None and flow < 0 else "资金方向仍未核验"
    calibration_note = (
        "路径只做相对排序，尚未经过历史校准，不代表确定结果；"
        "缺少某项数据时仅降低对应路径可信度。"
    )
    leader = _first(roles["leaders"], sector)
    follower = _first(roles["followers"], "补涨方向")
    laggard = _first(roles["laggards"], "掉队方向")
    fake = _first(roles["false_strength"], "假强方向")
    return [
        {
            "path": "A",
            "name": "强势延续",
            "likelihood": likelihoods["A"],
            "calibration_status": "uncalibrated",
            "horizon": "明日到 1-3 个交易日",
            "role_read": role_text,
            "capital_read": capital_text,
            "catalyst_read": catalyst_text,
            "desk_read": _scenario_desk_read("A", sector, roles, capital_text, catalyst_text, inputs),
            "next_days": _next_days("A", sector, roles),
            "evidence_basis": f"{basis}。这一路径要求资金和扩散继续同步，不靠单只票硬撑。",
            "trigger_conditions": [
                catalyst_trigger,
                f"{leader}前排继续放量",
                "主力资金继续净流入" if flow is not None and flow > 0 else "主力资金由流出转为流入" if flow is not None and flow < 0 else "主力资金方向完成核验",
                f"{follower}开始补涨扩散",
                f"后排扩散家数维持在 {up_count} 只附近或继续增加" if up_count is not None else "后排扩散家数完成核验并继续增加",
            ],
            "failure_signals": [f"{leader}冲高回落", capital_turn, f"{fake}扩大但资金跟不上"],
            "watch_points": ["看成交额能否维持", "看板块扩散是否继续", f"看{follower}是否补涨"],
            "calibration_note": calibration_note,
        },
        {
            "path": "B",
            "name": "分歧震荡",
            "likelihood": likelihoods["B"],
            "calibration_status": "uncalibrated",
            "horizon": "1-3 个交易日",
            "role_read": role_text,
            "capital_read": capital_text,
            "catalyst_read": catalyst_text,
            "desk_read": _scenario_desk_read("B", sector, roles, capital_text, catalyst_text, inputs),
            "next_days": _next_days("B", sector, roles),
            "evidence_basis": f"{sector}已有活跃证据，但如果资金只守前排、后排不再扩散，就容易进入分歧。",
            "trigger_conditions": [f"{leader}分化但没有集体走弱", "成交额维持但扩散放慢", f"资金切到{follower}"],
            "failure_signals": ["回落数量明显增加", f"{follower}跟不上前排节奏", f"{fake}冲高后兑现"],
            "watch_points": ["看强势股能否修复", "看资金是否切到同题材补涨", f"看{laggard}是否拖累情绪"],
            "calibration_note": calibration_note,
        },
        {
            "path": "C",
            "name": "回落降温",
            "likelihood": likelihoods["C"],
            "calibration_status": "uncalibrated",
            "horizon": "3-5 个交易日",
            "role_read": role_text,
            "capital_read": capital_text,
            "catalyst_read": catalyst_text,
            "desk_read": _scenario_desk_read("C", sector, roles, capital_text, catalyst_text, inputs),
            "next_days": _next_days("C", sector, roles),
            "evidence_basis": f"如果{sector}前排失去承接，同时扩散和资金一起收缩，说明这轮更像短线脉冲。",
            "trigger_conditions": [f"{leader}失去承接", "资金净流出扩大", "板块扩散收缩"],
            "failure_signals": [f"{leader}重新放量并带动后排", "资金重新回流核心方向", f"{follower}重新扩散"],
            "watch_points": ["看是否出现快速缩量", "看是否被其他方向替代", f"看{laggard}是否继续走弱"],
            "calibration_note": calibration_note,
        },
    ]
