"""Shared process-safe requester for Eastmoney endpoints."""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import random
import tempfile
import time
from typing import Any, Callable, Iterator


class SourceUnavailable(RuntimeError):
    pass


class EastmoneyRequester:
    def __init__(
        self,
        *,
        session: Any,
        state_path: str | Path,
        min_interval: float = 1.0,
        jitter_range: tuple[float, float] = (0.1, 0.5),
        timeout_seconds: float = 10.0,
        retries: int = 2,
        cooldown_seconds: float = 300.0,
        lock_wait_seconds: float = 1.0,
        time_fn: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        random_fn: Callable[[float, float], float] | None = None,
    ) -> None:
        self.session = session
        self.state_path = Path(state_path)
        self.lock_path = self.state_path.with_suffix(self.state_path.suffix + ".lock")
        self.min_interval = max(0.0, float(min_interval))
        low, high = jitter_range
        self.jitter_range = (max(0.0, float(min(low, high))), max(0.0, float(max(low, high))))
        self.timeout_seconds = max(0.1, float(timeout_seconds))
        self.retries = max(1, min(int(retries), 5))
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self.lock_wait_seconds = max(0.0, float(lock_wait_seconds))
        self.time_fn = time_fn or time.time
        self.sleep_fn = sleep_fn or time.sleep
        self.random_fn = random_fn or random.uniform

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as handle:
            deadline = time.monotonic() + self.lock_wait_seconds
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as exc:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise SourceUnavailable(
                            "Eastmoney request lock is busy; cached evidence should be used."
                        ) from exc
                    time.sleep(min(0.05, remaining))
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _default_state(self) -> dict[str, Any]:
        return {
            "last_call": 0.0,
            "circuit_open_until": 0.0,
            "request_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "rate_limit_count": 0,
            "last_status": 0,
            "last_error_kind": "",
        }

    def _read_state(self) -> dict[str, Any]:
        try:
            value = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self._default_state()
        return {**self._default_state(), **(value if isinstance(value, dict) else {})}

    def _write_state(self, state: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{self.state_path.name}.", dir=self.state_path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=True, separators=(",", ":"))
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.state_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _wait_for_slot(self, state: dict[str, Any]) -> None:
        now = self.time_fn()
        remaining = self.min_interval - (now - float(state.get("last_call") or 0.0))
        if remaining > 0:
            jitter = self.random_fn(*self.jitter_range)
            self.sleep_fn(remaining + max(self.jitter_range[0], min(self.jitter_range[1], jitter)))

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        request_headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            **(headers or {}),
        }
        with self._locked():
            state = self._read_state()
            now = self.time_fn()
            if float(state.get("circuit_open_until") or 0.0) > now:
                raise SourceUnavailable("Eastmoney circuit is open; cached evidence should be used.")
            last_failure = "request_failed"
            for attempt in range(self.retries):
                self._wait_for_slot(state)
                state["request_count"] = int(state.get("request_count") or 0) + 1
                try:
                    response = self.session.get(
                        url,
                        params=params or {},
                        headers=request_headers,
                        timeout=self.timeout_seconds,
                    )
                    status_code = int(getattr(response, "status_code", 0) or 0)
                    state["last_status"] = status_code
                    state["last_call"] = self.time_fn()
                    if status_code in {403, 429}:
                        state["failure_count"] = int(state.get("failure_count") or 0) + 1
                        state["rate_limit_count"] = int(state.get("rate_limit_count") or 0) + 1
                        state["last_error_kind"] = f"http_{status_code}"
                        state["circuit_open_until"] = self.time_fn() + self.cooldown_seconds
                        self._write_state(state)
                        raise SourceUnavailable("Eastmoney rate limit opened the circuit.")
                    if status_code < 200 or status_code >= 300:
                        raise RuntimeError(f"http_{status_code}")
                    payload = response.json()
                    state["success_count"] = int(state.get("success_count") or 0) + 1
                    state["last_error_kind"] = ""
                    state["circuit_open_until"] = 0.0
                    self._write_state(state)
                    return payload
                except SourceUnavailable:
                    raise
                except Exception as exc:
                    last_failure = type(exc).__name__
                    state["last_call"] = self.time_fn()
                    state["failure_count"] = int(state.get("failure_count") or 0) + 1
                    state["last_error_kind"] = last_failure
                    self._write_state(state)
                    if attempt + 1 >= self.retries:
                        break
            raise SourceUnavailable(f"Eastmoney request failed after {self.retries} attempts: {last_failure}")

    def get_text(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        request_headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            **(headers or {}),
        }
        with self._locked():
            state = self._read_state()
            now = self.time_fn()
            if float(state.get("circuit_open_until") or 0.0) > now:
                raise SourceUnavailable("Eastmoney circuit is open; cached evidence should be used.")
            last_failure = "request_failed"
            for attempt in range(self.retries):
                self._wait_for_slot(state)
                state["request_count"] = int(state.get("request_count") or 0) + 1
                try:
                    response = self.session.get(
                        url,
                        params=params or {},
                        headers=request_headers,
                        timeout=self.timeout_seconds,
                    )
                    status_code = int(getattr(response, "status_code", 0) or 0)
                    state["last_status"] = status_code
                    state["last_call"] = self.time_fn()
                    if status_code in {403, 429}:
                        state["failure_count"] = int(state.get("failure_count") or 0) + 1
                        state["rate_limit_count"] = int(state.get("rate_limit_count") or 0) + 1
                        state["last_error_kind"] = f"http_{status_code}"
                        state["circuit_open_until"] = self.time_fn() + self.cooldown_seconds
                        self._write_state(state)
                        raise SourceUnavailable("Eastmoney rate limit opened the circuit.")
                    if status_code < 200 or status_code >= 300:
                        raise RuntimeError(f"http_{status_code}")
                    text = str(getattr(response, "text", "") or "")
                    state["success_count"] = int(state.get("success_count") or 0) + 1
                    state["last_error_kind"] = ""
                    state["circuit_open_until"] = 0.0
                    self._write_state(state)
                    return text
                except SourceUnavailable:
                    raise
                except Exception as exc:
                    last_failure = type(exc).__name__
                    state["last_call"] = self.time_fn()
                    state["failure_count"] = int(state.get("failure_count") or 0) + 1
                    state["last_error_kind"] = last_failure
                    self._write_state(state)
                    if attempt + 1 >= self.retries:
                        break
            raise SourceUnavailable(f"Eastmoney request failed after {self.retries} attempts: {last_failure}")

    def health(self) -> dict[str, Any]:
        with self._locked():
            state = self._read_state()
        now = self.time_fn()
        open_until = float(state.get("circuit_open_until") or 0.0)
        circuit_state = "open" if open_until > now else "half_open" if open_until else "closed"
        return {
            "source": "eastmoney",
            "circuit_state": circuit_state,
            "circuit_open_until": open_until,
            "request_count": int(state.get("request_count") or 0),
            "success_count": int(state.get("success_count") or 0),
            "failure_count": int(state.get("failure_count") or 0),
            "rate_limit_count": int(state.get("rate_limit_count") or 0),
            "last_status": int(state.get("last_status") or 0),
            "last_error_kind": str(state.get("last_error_kind") or ""),
        }
