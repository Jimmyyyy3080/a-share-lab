"""QQ官方机器人接入模块 - 使用 botpy SDK 支持群聊和私聊"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
from itertools import count
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Mapping

from botpy import Client, Intents
from botpy.message import GroupMessage, C2CMessage

from qq_bot.env_loader import load_env_file
from qq_bot.compliance import finalize_output, sanitize_output


from qq_bot.config import (
    QQ_BOT_APP_ID,
    QQ_BOT_APP_SECRET,
    QQ_BOT_LLM_TIMEOUT_SECONDS,
    QQ_BOT_OUTBOX_PATH,
    QQ_BOT_QA_TIMEOUT_SECONDS,
    QQ_BOT_RESEARCH_MAX_ROUNDS,
    QQ_BOT_RUNTIME_STATE_DIR,
    QQ_BOT_TARGET_GROUPS,
)
from qq_bot.entitlements import load_entitlement_store, record_audit
from qq_bot.agent_query import derive_actor_key
from qq_bot.message_handler import _audit_data_status, _reply_for_entitlement, parse_intent
from qq_bot.official_targets import OfficialGroupOpenidStore
from qq_bot.push_scheduler import PushScheduler
from qq_bot.outbox import OutboxDrainer, OutboxStore
from qq_bot.market_watcher import MarketWatcher
from qq_bot.qq_message_renderer import FIXED_RISK_LINE, split_qq_message
from qq_bot.runtime_info import runtime_log_line


_MSG_SEQ_COUNTER = count(1)
_DELIVERY_STATE_PATH = QQ_BOT_RUNTIME_STATE_DIR / "official_delivery_state.json"


def next_msg_seq() -> int:
    """Return a process-local unique official Bot message sequence."""
    return next(_MSG_SEQ_COUNTER)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def _delivery_file_lock(path: Path):
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class OfficialDeliveryStore:
    """Persist inbound-event and per-chunk terminal delivery state."""

    def __init__(self, path: str | Path = _DELIVERY_STATE_PATH) -> None:
        self.path = Path(path)

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"events": {}, "chunks": {}}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"events": {}, "chunks": {}}
        if not isinstance(payload, dict):
            return {"events": {}, "chunks": {}}
        return {
            "events": dict(payload.get("events") or {}),
            "chunks": dict(payload.get("chunks") or {}),
        }

    def _write_unlocked(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            dir=self.path.parent,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _prune(payload: dict[str, Any]) -> None:
        events = payload.get("events") or {}
        if len(events) <= 1000:
            return
        keep_keys = {
            key
            for key, _ in sorted(
                events.items(),
                key=lambda pair: str((pair[1] or {}).get("updated_at") or ""),
                reverse=True,
            )[:750]
        }
        payload["events"] = {key: value for key, value in events.items() if key in keep_keys}
        payload["chunks"] = {
            key: value
            for key, value in (payload.get("chunks") or {}).items()
            if str((value or {}).get("event_key") or "") in keep_keys
        }

    def claim_event(self, event_key: str) -> bool:
        with _delivery_file_lock(self.path):
            payload = self._read_unlocked()
            existing = payload["events"].get(event_key) or {}
            if existing.get("status") in {"processing", "completed"}:
                return False
            payload["events"][event_key] = {
                "status": "processing",
                "updated_at": _now(),
            }
            self._prune(payload)
            self._write_unlocked(payload)
            return True

    def set_event_status(self, event_key: str, status: str, *, error: str = "") -> None:
        with _delivery_file_lock(self.path):
            payload = self._read_unlocked()
            payload["events"][event_key] = {
                "status": str(status),
                "error": str(error)[:300] if error else "",
                "updated_at": _now(),
            }
            self._prune(payload)
            self._write_unlocked(payload)

    @staticmethod
    def chunk_key(event_key: str, index: int, content: str) -> tuple[str, str]:
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]
        raw = f"{event_key}:{int(index)}:{content_hash}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32], content_hash

    def prepare_chunk(self, event_key: str, index: int, content: str) -> dict[str, Any]:
        key, content_hash = self.chunk_key(event_key, index, content)
        with _delivery_file_lock(self.path):
            payload = self._read_unlocked()
            existing = payload["chunks"].get(key)
            if isinstance(existing, dict):
                return dict(existing)
            item = {
                "event_key": event_key,
                "index": int(index),
                "content_hash": content_hash,
                "msg_seq": next_msg_seq(),
                "status": "pending",
                "attempts": 0,
                "updated_at": _now(),
            }
            payload["chunks"][key] = item
            self._write_unlocked(payload)
            return dict(item)

    def record_chunk(
        self,
        event_key: str,
        index: int,
        content: str,
        *,
        delivered: bool,
        error: str = "",
    ) -> None:
        key, content_hash = self.chunk_key(event_key, index, content)
        with _delivery_file_lock(self.path):
            payload = self._read_unlocked()
            item = payload["chunks"].setdefault(
                key,
                {
                    "event_key": event_key,
                    "index": int(index),
                    "content_hash": content_hash,
                    "msg_seq": next_msg_seq(),
                    "attempts": 0,
                },
            )
            item["status"] = "delivered" if delivered else "failed"
            item["attempts"] = int(item.get("attempts") or 0) + 1
            item["error"] = "" if delivered else str(error)[:300]
            item["updated_at"] = _now()
            self._write_unlocked(payload)


def _official_message_chunks(content: str, *, max_chars: int | None = None) -> list[str]:
    cleaned = sanitize_output(str(content or "")).strip()
    cleaned = cleaned.replace(FIXED_RISK_LINE, "").strip()
    chunks = split_qq_message(cleaned, **({"max_chars": max_chars} if max_chars is not None else {}))
    if not chunks:
        chunks = [""]
    chunks[-1] = finalize_output(chunks[-1])
    return chunks


async def post_group_message_chunks(
    api: Any,
    *,
    group_openid: str,
    content: str,
    msg_id: str | None = None,
    max_chars: int | None = None,
    max_retries: int = 2,
    retry_delay: float = 0.2,
    event_key: str = "",
    delivery_store: OfficialDeliveryStore | None = None,
) -> list[Any]:
    responses: list[Any] = []
    for index, chunk in enumerate(_official_message_chunks(content, max_chars=max_chars)):
        chunk_state = (
            delivery_store.prepare_chunk(event_key, index, chunk)
            if delivery_store is not None and event_key
            else {}
        )
        if chunk_state.get("status") == "delivered":
            continue
        msg_seq = int(chunk_state.get("msg_seq") or next_msg_seq())
        payload: dict[str, Any] = {
            "group_openid": group_openid,
            "content": chunk,
            "msg_seq": msg_seq,
        }
        if msg_id:
            payload["msg_id"] = msg_id
        for attempt in range(max(0, int(max_retries)) + 1):
            try:
                responses.append(await api.post_group_message(**payload))
                if delivery_store is not None and event_key:
                    delivery_store.record_chunk(
                        event_key,
                        index,
                        chunk,
                        delivered=True,
                    )
                break
            except Exception as exc:
                if delivery_store is not None and event_key:
                    delivery_store.record_chunk(
                        event_key,
                        index,
                        chunk,
                        delivered=False,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                if attempt >= max(0, int(max_retries)):
                    raise
                if retry_delay > 0:
                    await asyncio.sleep(float(retry_delay) * (attempt + 1))
    return responses


async def resolve_entitled_reply(
    intent: dict[str, Any],
    target_type: str,
    target_id: int,
    *,
    actor_key: str = "",
    timeout: float | None = None,
) -> tuple[str, bool, str, str]:
    """Run the synchronous research pipeline outside the gateway event loop."""
    budget = _entitled_reply_timeout_seconds(intent, override=timeout)
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _reply_for_entitlement,
                intent,
                target_type,
                target_id,
                actor_key=actor_key,
            ),
            timeout=max(0.1, budget),
        )
    except asyncio.TimeoutError:
        reply = finalize_output(
            "⏱️ 【研究降级】本次查询超过时间预算，核心证据尚未汇齐，因此不输出推断。请稍后重试。"
        )
        return reply, False, "qa_deep_analysis", "unknown"


def _entitled_reply_timeout_seconds(
    intent: Mapping[str, Any],
    *,
    override: float | None = None,
) -> float:
    """Cover the bounded tool and LLM phases for every preserved query unit."""
    if override is not None:
        return max(0.1, float(override))

    contract = intent.get("query_contract")
    units = contract.get("query_units") if isinstance(contract, Mapping) else None
    research_units = (
        sum(
            1
            for unit in units
            if isinstance(unit, Mapping)
            and str(unit.get("status") or "pending") != "clarification_required"
        )
        if isinstance(units, list)
        else 0
    )
    unit_count = max(1, research_units)
    per_unit = (
        max(0.1, float(QQ_BOT_QA_TIMEOUT_SECONDS))
        + max(0.1, float(QQ_BOT_LLM_TIMEOUT_SECONDS))
        * max(1, int(QQ_BOT_RESEARCH_MAX_ROUNDS))
        + 5.0
    )
    return per_unit * unit_count


def _mask_openid(value: str) -> str:
    text = str(value or "")
    if len(text) <= 10:
        return "***"
    return f"{text[:4]}...{text[-4:]}"


def _official_actor_key(message: Any) -> str:
    author = getattr(message, "author", None)
    raw = ""
    for attribute in ("member_openid", "user_openid", "id"):
        value = getattr(author, attribute, None) if author is not None else None
        if value:
            raw = str(value)
            break
    if not raw:
        raw = str(getattr(message, "id", "anonymous"))
    return derive_actor_key(raw)


def _configured_target_groups() -> list[int]:
    raw = os.environ.get("QQ_BOT_TARGET_GROUPS", "").strip()
    if raw:
        groups = [int(part.strip()) for part in raw.split(",") if part.strip().isdigit()]
        if groups:
            return groups
    return list(QQ_BOT_TARGET_GROUPS)


class OfficialMessageSender:
    """Synchronous sender adapter used by scheduled jobs for QQ official Bot."""

    def __init__(
        self,
        *,
        api: Any,
        openid_store: OfficialGroupOpenidStore | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
        audit_log_path: str | Path | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.api = api
        self.openid_store = openid_store or OfficialGroupOpenidStore()
        self.loop = loop
        self.audit_log_path = audit_log_path
        self.timeout = float(timeout)

    def _run(self, coro) -> Any:
        if self.loop and self.loop.is_running():
            return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=self.timeout)
        return asyncio.run(coro)

    def send_sync(
        self,
        target_type: str,
        target_id: int,
        message: str,
        *,
        feature_name: str = "unknown",
        tier: str = "free_trial",
        data_status: str = "",
        **_: Any,
    ) -> bool:
        sent = False
        if target_type != "group":
            record_audit(
                target_type=target_type,
                target_id=int(target_id),
                feature_name=feature_name,
                tier=tier,
                data_status=data_status,
                send_result=False,
                audit_log_path=self.audit_log_path,
            )
            return False
        group_openid = self.openid_store.group_openid_for(int(target_id))
        if not group_openid:
            print(f"[QQBot Official] missing group_openid for local group {target_id}")
        else:
            try:
                print(f"[QQBot Official] scheduled send group={target_id}")
                self._run(
                    post_group_message_chunks(
                        self.api,
                        group_openid=group_openid,
                        content=message,
                    )
                )
                sent = True
            except Exception as exc:
                print(f"[QQBot Official] scheduled send failed: {exc}")
                sent = False
        record_audit(
            target_type="group",
            target_id=int(target_id),
            feature_name=feature_name,
            tier=tier,
            data_status=data_status,
            send_result=sent,
            audit_log_path=self.audit_log_path,
        )
        return sent


class QQOfficialBot(Client):
    """支持群聊和私聊的官方机器人"""

    _MENTION_PATTERN = re.compile(r"<@[^>]+>")

    def __init__(self, **kwargs):
        intents = Intents(
            public_messages=True,
            public_guild_messages=True,
        )
        super().__init__(intents=intents, **kwargs)
        self._running = True
        self.openid_store = OfficialGroupOpenidStore(target_groups=_configured_target_groups())
        self.delivery_store = OfficialDeliveryStore()
        self.push_scheduler: PushScheduler | None = None
        self.market_watcher: MarketWatcher | None = None

    async def on_ready(self):
        print(f"[QQBot Official] 机器人 {self.robot.name} 已就绪，intents={self.intents}")
        print(runtime_log_line())
        if self.push_scheduler is None:
            sender = OfficialMessageSender(
                api=self.api,
                openid_store=self.openid_store,
                loop=asyncio.get_running_loop(),
            )
            outbox_store = OutboxStore(QQ_BOT_OUTBOX_PATH)
            self.push_scheduler = PushScheduler(
                target_groups=_configured_target_groups(),
                debug=False,
                message_sender=sender.send_sync,
                outbox_drainer=OutboxDrainer(
                    store=outbox_store,
                    sender=sender.send_sync,
                    tier_resolver=lambda target_type, target_id: load_entitlement_store().tier_for(target_type, target_id),
                ),
                outbox_store=outbox_store,
            )
            self.push_scheduler.start()
            print(f"[QQBot Official] scheduled pushes enabled, groups={_configured_target_groups()}")
            self.market_watcher = MarketWatcher(debug=False, message_sender=sender.send_sync)
            self.market_watcher.start(_configured_target_groups())
            print(f"[QQBot Official] intraday watcher enabled, groups={_configured_target_groups()}")

    async def _bot_login(self, token):
        await super()._bot_login(token)
        parsers = self._connection.state.parsers
        if "group_at_message_create" in parsers:
            # qq-botpy 1.2.1 still uses the old event name; the current gateway sends group_message_create.
            parsers.setdefault("group_message_create", parsers["group_at_message_create"])

    async def on_group_at_message_create(self, message: GroupMessage):
        """群聊 @ 消息"""
        await self._handle_message(message, "group")

    async def on_c2c_message_create(self, message: C2CMessage):
        """私聊消息"""
        await self._handle_message(message, "c2c")

    async def on_at_message_create(self, message):
        """频道 @ 消息（兜底）"""
        await self._handle_message(message, "channel")

    @staticmethod
    def _clean_content(content: str) -> str:
        text = content.strip()
        text = QQOfficialBot._MENTION_PATTERN.sub("", text).strip()
        text = re.sub(r"^@[\w\u4e00-\u9fa5._-]+\s*", "", text).strip()
        return text

    @classmethod
    def _is_group_mention(cls, message, content: str) -> bool:
        mentions = getattr(message, "mentions", None)
        return bool(mentions) or bool(cls._MENTION_PATTERN.search(content))

    async def _handle_message(self, message, msg_type: str):
        raw_content = str(message.content or "")
        if msg_type == "group" and not self._is_group_mention(message, raw_content):
            return

        content = self._clean_content(raw_content)
        if not content:
            content = "帮助"

        event_key = self._event_key(message, msg_type)
        if not self.delivery_store.claim_event(event_key):
            print(f"[QQBot] duplicate event ignored key={event_key[:12]}")
            return

        print(f"[QQBot] [{msg_type}] {content[:80]}")

        intent = parse_intent(content)
        actor_key = _official_actor_key(message)

        try:
            if msg_type == "group":
                group_openid = getattr(message, "group_openid", None)
                if group_openid:
                    local_group_id = self.openid_store.observe_group_openid(str(group_openid))
                    permission_group_id = local_group_id or 0
                    reply, _, feature_name, tier = await resolve_entitled_reply(
                        intent,
                        "group",
                        permission_group_id,
                        actor_key=actor_key,
                    )
                    data_status = _audit_data_status(intent.get("type", "help"))
                    print(
                        "[QQBot] "
                        f"group_openid={_mask_openid(str(group_openid))} "
                        f"local_group_id={permission_group_id or 'unmapped'} msg_id={message.id}"
                    )
                    await post_group_message_chunks(
                        self.api,
                        group_openid=group_openid,
                        content=reply,
                        msg_id=message.id,
                        event_key=event_key,
                        delivery_store=self.delivery_store,
                    )
                    record_audit(
                        target_type="group",
                        target_id=int(permission_group_id or 0),
                        feature_name=feature_name,
                        tier=tier,
                        data_status=data_status,
                        send_result=True,
                    )
                    self.delivery_store.set_event_status(event_key, "completed")
                else:
                    print("[QQBot] 群消息缺少 group_openid，无法回复")
                    self.delivery_store.set_event_status(event_key, "failed", error="missing group_openid")
            elif msg_type == "c2c":
                user_openid = getattr(message.author, "user_openid", None)
                if user_openid:
                    reply, _, _, _ = await resolve_entitled_reply(
                        intent, "private", 0, actor_key=actor_key
                    )
                    await self.api.post_c2c_message(
                        openid=user_openid,
                        content=reply,
                        msg_id=message.id,
                    )
                    self.delivery_store.set_event_status(event_key, "completed")
                else:
                    print("[QQBot] 私聊消息缺少 user_openid，无法回复")
                    self.delivery_store.set_event_status(event_key, "failed", error="missing user_openid")
            else:
                reply, _, _, _ = await resolve_entitled_reply(
                    intent, "private", 0, actor_key=actor_key
                )
                await message.reply(content=reply)
                self.delivery_store.set_event_status(event_key, "completed")
        except Exception as e:
            self.delivery_store.set_event_status(
                event_key,
                "failed",
                error=f"{type(e).__name__}: {e}",
            )
            print(f"[QQBot] 发送失败: {e}")

    def _event_key(self, message: Any, msg_type: str) -> str:
        try:
            self_id = str(getattr(self.robot, "id", None) or QQ_BOT_APP_ID or "official-bot")
        except Exception:
            self_id = str(QQ_BOT_APP_ID or "official-bot")
        if msg_type == "group":
            target = str(getattr(message, "group_openid", "") or "")
        else:
            author = getattr(message, "author", None)
            target = str(
                getattr(author, "user_openid", None)
                or getattr(author, "member_openid", None)
                or getattr(message, "channel_id", None)
                or ""
            )
        raw = "\x1f".join(
            (
                self_id,
                str(msg_type),
                target,
                str(getattr(message, "id", "") or ""),
            )
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def close(self):
        self._running = False
        if self.push_scheduler is not None:
            self.push_scheduler.stop()
        if self.market_watcher is not None:
            self.market_watcher.stop()
        await super().close()


def run_bot():
    """启动机器人（阻塞）"""
    load_env_file(Path(__file__).resolve().parents[1] / "config" / "qq_bot.env")
    app_id = os.environ.get("QQ_BOT_APP_ID", QQ_BOT_APP_ID)
    app_secret = os.environ.get("QQ_BOT_APP_SECRET", QQ_BOT_APP_SECRET)
    bot = QQOfficialBot()
    bot.run(appid=app_id, secret=app_secret)


if __name__ == "__main__":
    run_bot()
