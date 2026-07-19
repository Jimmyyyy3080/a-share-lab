from __future__ import annotations

import unittest

from qq_bot.rollout import choose_research_path


class QQBotV2RolloutTest(unittest.TestCase):
    def test_shadow_computes_v2_but_returns_v1(self) -> None:
        decision = choose_research_path(
            mode="shadow",
            actor_key="actor_hash_demo_a",
            canary_actors={"actor_hash_demo_a"},
        )

        self.assertTrue(decision.run_v2)
        self.assertFalse(decision.send_v2)

    def test_canary_sends_v2_only_to_allowlisted_actor(self) -> None:
        self.assertTrue(
            choose_research_path(
                "canary", "actor_hash_demo_a", {"actor_hash_demo_a"}
            ).send_v2
        )
        self.assertFalse(
            choose_research_path(
                "canary", "actor_hash_demo_b", {"actor_hash_demo_a"}
            ).send_v2
        )

    def test_off_and_on_are_explicit(self) -> None:
        self.assertFalse(choose_research_path("off", "", set()).run_v2)
        decision = choose_research_path("on", "", set())
        self.assertTrue(decision.run_v2)
        self.assertTrue(decision.send_v2)

    def test_unknown_mode_fails_closed(self) -> None:
        decision = choose_research_path("unexpected", "actor_hash_demo_a", {"actor_hash_demo_a"})

        self.assertFalse(decision.run_v2)
        self.assertFalse(decision.send_v2)


if __name__ == "__main__":
    unittest.main()
