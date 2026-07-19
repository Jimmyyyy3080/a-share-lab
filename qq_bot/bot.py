"""Main entry point for the Phase 1 QQ stock-selection bot."""

from __future__ import annotations

import asyncio
import json
import signal
from dataclasses import dataclass, field
from typing import Any

try:
    import websockets
    _WEBSOCKETS_AVAILABLE = True
except ModuleNotFoundError:  # pragma: no cover - depends on optional runtime package
    _WEBSOCKETS_AVAILABLE = False

    class _MissingWebsockets:
        @staticmethod
        def connect(*_: object, **__: object) -> object:
            raise RuntimeError("websockets is not installed")

    websockets = _MissingWebsockets()

from qq_bot.config import NAPCAT_WS_URL
from qq_bot.market_watcher import MarketWatcher
from qq_bot.message_handler import handle_message
from qq_bot.push_scheduler import PushScheduler


@dataclass
class BotRuntime:
    """Owns the long-running QQ bot services."""

    target_groups: list[int]
    debug: bool = True
    watcher: MarketWatcher = field(init=False)
    push_scheduler: PushScheduler = field(init=False)

    def __post_init__(self) -> None:
        self.target_groups = [int(group_id) for group_id in self.target_groups]
        self.watcher = MarketWatcher(debug=self.debug)
        self.push_scheduler = PushScheduler(target_groups=self.target_groups, debug=self.debug)

    def start_services(self) -> None:
        """Start watcher and scheduled pushes."""
        self.watcher.start(groups=self.target_groups)
        self.push_scheduler.start()
        print(f"[Bot] services started, groups={self.target_groups}, debug={self.debug}")

    def stop_services(self) -> None:
        """Stop watcher and scheduled pushes."""
        self.watcher.stop()
        self.push_scheduler.stop()
        print("[Bot] services stopped")


async def listen_ws(target_groups: list[int], *, debug: bool = True) -> None:
    """Connect to NapCat WebSocket and route message events."""
    if debug:
        print("[Bot] debug mode: skip NapCat WebSocket connection")
        while True:
            await asyncio.sleep(3600)
    if not _WEBSOCKETS_AVAILABLE:
        raise RuntimeError("websockets is required when debug=False")
    async with websockets.connect(NAPCAT_WS_URL) as websocket:
        async for raw in websocket:
            try:
                data: dict[str, Any] = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if data.get("post_type") == "message":
                handle_message(data, send=True, debug=debug)


def main(target_groups: list[int] | None = None, *, debug: bool = False, run_forever: bool = True) -> BotRuntime:
    """Start the bot runtime.

    Tests and local dry-runs pass run_forever=False.
    """
    runtime = BotRuntime(target_groups=target_groups or [123456789], debug=debug)
    runtime.start_services()
    if not run_forever:
        return runtime

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _shutdown(*_: object) -> None:
        runtime.stop_services()
        loop.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _shutdown)
        except NotImplementedError:
            pass
    try:
        loop.run_until_complete(listen_ws(runtime.target_groups, debug=debug))
    finally:
        runtime.stop_services()
        loop.close()
    return runtime


if __name__ == "__main__":
    main()
