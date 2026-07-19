"""LLM provider boundary for evidence-bounded QQ bot summaries."""

from __future__ import annotations

import json
import os
from queue import Empty, Queue
import threading
from typing import Any, Protocol

from qq_bot.config import (
    DEEPSEEK_BASE_URL,
    QQ_BOT_LLM_MAX_EVIDENCE_CHARS,
    QQ_BOT_LLM_MODEL,
    QQ_BOT_LLM_PROVIDER,
    QQ_BOT_LLM_TIMEOUT_SECONDS,
)


LLM_ALLOWED_EVIDENCE_KEYS = (
    "question",
    "intent",
    "target",
    "data_status",
    "latest_trade_date",
    "sources",
    "observations",
    "evidence_items",
    "resolved_target",
    "entity_confidence",
    "factor_contributions",
    "conflicts",
    "cache_state",
    "tool_plan",
    "metrics",
    "daily_basis",
    "intraday_overlay",
    "evidence_mode",
    "risks",
    "missing_evidence",
    "confidence",
    "market_session",
    "quote_time",
    "fetch_time",
    "stale",
    "fallback_used",
    "available_tools",
    "research_preferences",
    "requested_intents",
    "query_unit_id",
    "research_pro_pack",
    "research_pro_score",
    "research_pro_score_v2",
    "research_pro_scorecard",
    "research_pro_comparison",
    "research_pro_scenarios",
)
SENSITIVE_KEYS = {
    "token",
    "secret",
    "password",
    "cookie",
    "app_secret",
    "api_key",
    "authorization",
    "positions",
    "holdings",
    "cost_basis",
    "pnl",
    "assets",
}
_LIVE_LLM_REQUEST_SLOTS = threading.BoundedSemaphore(2)


class LlmProvider(Protocol):
    def summarize(self, evidence: dict[str, Any]) -> dict[str, Any]:
        ...


class DisabledLlmProvider:
    def summarize(self, evidence: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "text": "", "reason": "LLM provider disabled"}


class OpenAICompatibleLlmProvider:
    """OpenAI-compatible provider shell.

    Tests inject a fake client. Production can inject a real client that exposes
    summarize(model=..., evidence_json=..., timeout=...).
    """

    def __init__(
        self,
        *,
        client: Any | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
        max_evidence_chars: int | None = None,
    ):
        self.client = client
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self.model = model if model is not None else QQ_BOT_LLM_MODEL
        self.timeout_seconds = QQ_BOT_LLM_TIMEOUT_SECONDS if timeout_seconds is None else float(timeout_seconds)
        self.max_evidence_chars = QQ_BOT_LLM_MAX_EVIDENCE_CHARS if max_evidence_chars is None else int(max_evidence_chars)

    def summarize(self, evidence: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "text": "", "reason": "LLM API key is not configured"}
        if self.client is None:
            return {"ok": False, "text": "", "reason": "LLM client is not configured"}
        try:
            evidence_json = serialize_evidence_for_llm(evidence, max_chars=self.max_evidence_chars)
            text = self.client.summarize(
                model=self.model,
                evidence_json=evidence_json,
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            return {"ok": False, "text": "", "reason": str(exc)}
        return {"ok": bool(text), "text": str(text or ""), "reason": "" if text else "empty LLM response"}


class DeepSeekLlmProvider:
    """DeepSeek chat-completion provider using only serialized evidence."""

    def __init__(
        self,
        *,
        client: Any | None = None,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        max_evidence_chars: int | None = None,
    ):
        self.client = client
        self.api_key = api_key if api_key is not None else os.environ.get("DEEPSEEK_API_KEY", "")
        self.model = model if model is not None else (QQ_BOT_LLM_MODEL or "deepseek-chat")
        self.base_url = (base_url if base_url is not None else DEEPSEEK_BASE_URL).rstrip("/")
        self.timeout_seconds = QQ_BOT_LLM_TIMEOUT_SECONDS if timeout_seconds is None else float(timeout_seconds)
        self.max_evidence_chars = QQ_BOT_LLM_MAX_EVIDENCE_CHARS if max_evidence_chars is None else int(max_evidence_chars)

    def _client(self) -> Any:
        if self.client is not None:
            return self.client
        try:
            import httpx  # type: ignore
        except ModuleNotFoundError as exc:
            raise RuntimeError("httpx is required for DeepSeek provider") from exc
        self.client = httpx
        return self.client

    def _post_live(self, url: str, *, headers: dict[str, str], payload: dict[str, Any]) -> Any:
        request_slots = _LIVE_LLM_REQUEST_SLOTS
        if not request_slots.acquire(blocking=False):
            raise TimeoutError("DeepSeek live request capacity is saturated")

        outcome: Queue[tuple[str, Any]] = Queue(maxsize=1)

        def request() -> None:
            try:
                import httpx  # type: ignore

                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.post(
                        url,
                        headers=headers,
                        json=payload,
                    )
                outcome.put(("response", response))
            except BaseException as exc:
                outcome.put(("error", exc))
            finally:
                request_slots.release()

        worker = threading.Thread(
            target=request,
            name="deepseek-live-request",
            daemon=True,
        )
        worker.start()
        worker.join(timeout=max(0.001, self.timeout_seconds))
        if worker.is_alive():
            raise TimeoutError(
                f"DeepSeek total deadline exceeded ({self.timeout_seconds:.1f}s)"
            )
        try:
            kind, value = outcome.get_nowait()
        except Empty as exc:
            raise RuntimeError("DeepSeek request ended without a response") from exc
        if kind == "error":
            raise value
        return value

    def summarize(self, evidence: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "text": "", "reason": "DeepSeek API key is not configured"}
        try:
            evidence_json = serialize_evidence_for_llm(evidence, max_chars=self.max_evidence_chars)
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "你是资深盘中研究助理，不喊单，只解释盘面。只能依据 evidence JSON 推理，不得修改数字、"
                            "编造来源、日期或催化，不得给出交易指令或收益承诺。只返回一个 JSON 对象，"
                            "daily_basis 是截至可信交易日的已确认历史日线；intraday_overlay 是盘中临时观察，"
                            "不得把它当成确认收盘价。盘中实时缺失时，仍应基于 daily_basis 完成历史分析并明确缺口。"
                            "语言要结论先行、具体、克制，像给老板发盘中简报；不得输出原始JSON或后台字段。"
                            "先读取 requested_intents 并逐项回答 requested_intents；板块龙头必须从"
                            "research_pro_pack.leaders判断，不能把“龙头”二字误当作股票名称。"
                            "interpretations、cross_section 和 capital_migration 应尽量按"
                            "“证据→机制→影响→验证方法”写完整因果链，而不是只复述涨跌。"
                            "不得用笼统的“证据不足”或“没有明确证据表明”代替分析；若某域确实缺失，"
                            "必须在 data_gaps 写明缺少的具体数据域、对应对象和数据日期。"
                            "research_pro_pack 已提供的字段不得再次声明缺失；买入可研究性问题必须分别给出"
                            "支持证据、反对证据、确认条件和失效条件。"
                            "必须包含 summary、confirmed_facts、interpretations、cross_section、capital_migration、"
                            "hypotheses、scenarios、trigger_conditions、failure_signals、watch_points、data_gaps、"
                            "data_caveats、additional_tool_requests。分别完成横向对比、资金迁移、路径A/B/C、"
                            "触发条件、失败信号和数据缺口；证据不足时对应数组必须留空并写入data_gaps。"
                            "除watch_points、data_gaps、data_caveats外，每项对象必须使用 text 字段表达结论，"
                            "并使用 evidence_ids 字段列出依据；scenario还要使用path、confidence、trigger、failure_signal。"
                            "路径和条件不得新增证据中不存在的数字、价位、涨跌幅或时间期限，只能做定性推演。"
                            "只有证据足够时才生成路径A/B/C，不得给未经校准的数字概率，可用高/中/低置信度。"
                            "confirmed_facts、interpretations、cross_section、capital_migration、scenarios、"
                            "trigger_conditions、failure_signals 必须绑定 evidence_ids；假设必须明确待验证。补充取数只能从 "
                            "available_tools 选择，最终回答时 additional_tool_requests 必须为空。"
                        ),
                    },
                    {"role": "user", "content": evidence_json},
                ],
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
            }
            response = (
                self._post_live(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    payload=payload,
                )
                if self.client is None
                else self.client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_seconds,
                )
            )
            if int(getattr(response, "status_code", 0)) < 200 or int(getattr(response, "status_code", 0)) >= 300:
                return {"ok": False, "text": "", "reason": f"DeepSeek HTTP {getattr(response, 'status_code', 'unknown')}"}
            payload = response.json()
            choices = payload.get("choices") if isinstance(payload, dict) else None
            first = choices[0] if choices else {}
            message = first.get("message") if isinstance(first, dict) else {}
            text = str((message or {}).get("content") or "").strip()
            raw_usage = payload.get("usage") if isinstance(payload, dict) else {}
            usage = {
                "prompt_tokens": int((raw_usage or {}).get("prompt_tokens") or 0),
                "completion_tokens": int((raw_usage or {}).get("completion_tokens") or 0),
                "total_tokens": int((raw_usage or {}).get("total_tokens") or 0),
            }
        except Exception as exc:
            return {"ok": False, "text": "", "reason": str(exc)}
        return {"ok": bool(text), "text": text, "reason": "" if text else "empty DeepSeek response", "usage": usage}


def serialize_evidence_for_llm(evidence: dict[str, Any], *, max_chars: int = QQ_BOT_LLM_MAX_EVIDENCE_CHARS) -> str:
    cleaned = {key: _strip_sensitive(evidence.get(key)) for key in LLM_ALLOWED_EVIDENCE_KEYS if key in evidence}
    text = json.dumps(cleaned, ensure_ascii=False, sort_keys=True)
    if len(text) <= max_chars:
        return text
    return _fit_json(cleaned, max_chars=max_chars)


def _fit_json(value: dict[str, Any], *, max_chars: int) -> str:
    limit = max(2, int(max_chars))
    selected: dict[str, Any] = {}
    priority = (
        "question",
        "intent",
        "target",
        "data_status",
        "latest_trade_date",
        "available_tools",
        "research_preferences",
        "metrics",
        "daily_basis",
        "intraday_overlay",
        "evidence_mode",
        "requested_intents",
        "research_pro_pack",
        "research_pro_score_v2",
        "research_pro_score",
        "research_pro_scorecard",
        "research_pro_comparison",
        "research_pro_scenarios",
        "evidence_items",
        "conflicts",
        "missing_evidence",
        "risks",
    )
    for key in priority:
        if key not in value:
            continue
        candidate = {**selected, key: value[key]}
        encoded = json.dumps(candidate, ensure_ascii=False, sort_keys=True)
        if len(encoded) <= limit:
            selected = candidate
            continue
        raw = value[key]
        if isinstance(raw, str):
            available = max(0, limit - len(json.dumps({**selected, key: ""}, ensure_ascii=False, sort_keys=True)))
            candidate = {**selected, key: raw[:available]}
            encoded = json.dumps(candidate, ensure_ascii=False, sort_keys=True)
            if len(encoded) <= limit:
                selected = candidate
        elif isinstance(raw, list):
            candidates = (
                [_compact_evidence_item(item) for item in _balanced_evidence_items(raw)]
                if key == "evidence_items"
                else raw
            )
            kept: list[Any] = []
            for item in candidates:
                candidate = {**selected, key: kept + [item]}
                if len(json.dumps(candidate, ensure_ascii=False, sort_keys=True)) > limit:
                    compact_item = (
                        _compact_evidence_item(item)
                        if key == "evidence_items"
                        else _compact_evidence_value(item)
                    )
                    candidate = {**selected, key: kept + [compact_item]}
                    if len(json.dumps(candidate, ensure_ascii=False, sort_keys=True)) > limit:
                        continue
                    kept.append(compact_item)
                else:
                    kept.append(item)
            if kept:
                selected[key] = kept
        elif isinstance(raw, dict):
            compact_value = _compact_evidence_value(raw)
            candidate = {**selected, key: compact_value}
            if len(json.dumps(candidate, ensure_ascii=False, sort_keys=True)) <= limit:
                selected = candidate
    encoded = json.dumps(selected, ensure_ascii=False, sort_keys=True)
    return encoded if len(encoded) <= limit else "{}"


def _balanced_evidence_items(items: list[Any]) -> list[Any]:
    """Round-robin evidence records so one verbose tool cannot starve the others."""
    groups: dict[str, list[Any]] = {}
    for index, item in enumerate(items):
        tool_name = str(item.get("tool_name") or "") if isinstance(item, dict) else ""
        record = item.get("record") if isinstance(item, dict) else None
        record_type = str(record.get("record_type") or "") if isinstance(record, dict) else ""
        group_name = f"{tool_name}:{record_type}" if record_type else tool_name
        groups.setdefault(group_name or f"ungrouped-{index}", []).append(item)
    priority = {
        "data_trust": 0,
        "realtime_quote": 1,
        "stock_research_snapshot": 2,
        "limit_up_sentiment": 3,
        "market_heat": 4,
        "concept_hit": 5,
        "investor_interaction": 6,
    }
    group_items = list(groups.items())
    group_items.sort(
        key=lambda pair: (
            priority.get(pair[0].split(":")[-1], priority.get(pair[0], 20)),
            list(groups).index(pair[0]),
        )
    )
    ordered: list[Any] = []
    depth = 0
    while True:
        added = False
        for _, values in group_items:
            if depth < len(values):
                ordered.append(values[depth])
                added = True
        if not added:
            break
        depth += 1
    return ordered


def _compact_evidence_item(item: Any) -> Any:
    if not isinstance(item, dict):
        return _compact_evidence_value(item)
    metadata_keys = (
        "evidence_id",
        "tool_name",
        "target",
        "source",
        "as_of",
        "status",
        "trust_state",
        "freshness",
        "completeness",
        "fallback_used",
    )
    compact = {key: item[key] for key in metadata_keys if key in item}
    if "record" in item:
        compact["record"] = _compact_evidence_value(item["record"])
    return compact


def _compact_evidence_value(value: Any, *, depth: int = 0) -> Any:
    if isinstance(value, str):
        return value[:160]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if isinstance(value, list):
        return [_compact_evidence_value(item, depth=depth + 1) for item in value[:3]]
    if isinstance(value, dict):
        if depth >= 2:
            return {
                str(key): _compact_evidence_value(item, depth=depth + 1)
                for key, item in list(value.items())[:4]
                if item is None or isinstance(item, (str, int, float, bool))
            }
        return {
            str(key): _compact_evidence_value(item, depth=depth + 1)
            for key, item in list(value.items())[:10]
        }
    return str(value)[:160]


def create_llm_provider(*, api_key: str | None = None, client: Any | None = None) -> LlmProvider:
    if QQ_BOT_LLM_PROVIDER == "deepseek":
        return DeepSeekLlmProvider(api_key=api_key, client=client)
    if QQ_BOT_LLM_PROVIDER in {"openai", "openai-compatible", "compatible"}:
        return OpenAICompatibleLlmProvider(api_key=api_key, client=client)
    return DisabledLlmProvider()


def _strip_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _strip_sensitive(item)
            for key, item in value.items()
            if str(key).strip().lower() not in SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [_strip_sensitive(item) for item in value]
    return value
