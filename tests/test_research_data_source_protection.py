from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from qq_bot.research_data.rate_limit import EastmoneyRequester, SourceUnavailable


class _Response:
    def __init__(self, status_code: int, payload=None) -> None:
        self.status_code = status_code
        self._payload = payload if payload is not None else {"ok": True}

    def json(self):
        return self._payload


class _Session:
    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class ResearchDataSourceProtectionTest(unittest.TestCase):
    def test_serialized_request_enforces_interval_jitter_timeout_and_shared_state(self) -> None:
        with TemporaryDirectory() as tmp:
            clock = [100.0]
            sleeps = []

            def sleep(seconds):
                sleeps.append(seconds)
                clock[0] += seconds

            state = Path(tmp) / "eastmoney_state.json"
            first_session = _Session([_Response(200, {"n": 1})])
            first = EastmoneyRequester(
                session=first_session,
                state_path=state,
                min_interval=1.0,
                jitter_range=(0.1, 0.5),
                timeout_seconds=7,
                time_fn=lambda: clock[0],
                sleep_fn=sleep,
                random_fn=lambda _low, _high: 0.3,
            )
            self.assertEqual(first.get_json("https://example.eastmoney.com/a"), {"n": 1})

            clock[0] = 100.2
            second_session = _Session([_Response(200, {"n": 2})])
            second = EastmoneyRequester(
                session=second_session,
                state_path=state,
                min_interval=1.0,
                jitter_range=(0.1, 0.5),
                timeout_seconds=7,
                time_fn=lambda: clock[0],
                sleep_fn=sleep,
                random_fn=lambda _low, _high: 0.3,
            )
            self.assertEqual(second.get_json("https://example.eastmoney.com/b"), {"n": 2})

            self.assertAlmostEqual(sleeps[-1], 1.1, places=6)
            self.assertEqual(second_session.calls[0][1]["timeout"], 7)
            self.assertTrue(second.lock_path.exists())

    def test_retry_is_bounded_and_health_has_no_response_body(self) -> None:
        with TemporaryDirectory() as tmp:
            session = _Session([TimeoutError("slow secret body"), _Response(500), _Response(200, {"ok": 3})])
            requester = EastmoneyRequester(
                session=session,
                state_path=Path(tmp) / "state.json",
                retries=3,
                min_interval=0,
                jitter_range=(0, 0),
                sleep_fn=lambda _seconds: None,
            )

            self.assertEqual(requester.get_json("https://example.eastmoney.com/a"), {"ok": 3})
            health = requester.health()

            self.assertEqual(len(session.calls), 3)
            self.assertEqual(health["request_count"], 3)
            self.assertEqual(health["failure_count"], 2)
            self.assertNotIn("body", str(health).lower())
            self.assertNotIn("secret", str(health).lower())

    def test_busy_cross_process_request_lock_fails_fast_for_cache_fallback(self) -> None:
        with TemporaryDirectory() as tmp:
            requester = EastmoneyRequester(
                session=_Session([_Response(200)]),
                state_path=Path(tmp) / "state.json",
                lock_wait_seconds=0.01,
            )

            with (
                patch("qq_bot.research_data.rate_limit.fcntl.flock", side_effect=BlockingIOError),
                self.assertRaisesRegex(SourceUnavailable, "request lock is busy"),
            ):
                with requester._locked():
                    self.fail("busy request lock must not enter the network section")

    def test_403_opens_circuit_and_half_open_success_recovers(self) -> None:
        with TemporaryDirectory() as tmp:
            clock = [100.0]
            state = Path(tmp) / "state.json"
            blocked_session = _Session([_Response(403)])
            requester = EastmoneyRequester(
                session=blocked_session,
                state_path=state,
                cooldown_seconds=60,
                min_interval=0,
                jitter_range=(0, 0),
                time_fn=lambda: clock[0],
                sleep_fn=lambda _seconds: None,
            )

            with self.assertRaises(SourceUnavailable):
                requester.get_json("https://example.eastmoney.com/a")
            with self.assertRaisesRegex(SourceUnavailable, "circuit"):
                requester.get_json("https://example.eastmoney.com/a")
            self.assertEqual(len(blocked_session.calls), 1)

            clock[0] = 161.0
            recovering = EastmoneyRequester(
                session=_Session([_Response(200, {"recovered": True})]),
                state_path=state,
                cooldown_seconds=60,
                min_interval=0,
                jitter_range=(0, 0),
                time_fn=lambda: clock[0],
                sleep_fn=lambda _seconds: None,
            )
            self.assertTrue(recovering.get_json("https://example.eastmoney.com/a")["recovered"])
            self.assertEqual(recovering.health()["circuit_state"], "closed")


if __name__ == "__main__":
    unittest.main()
