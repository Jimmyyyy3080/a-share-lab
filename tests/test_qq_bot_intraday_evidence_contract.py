from __future__ import annotations

import json
import unittest

from qq_bot.tools import ToolResult


class IntradayEvidenceContractTest(unittest.TestCase):
    def test_daily_basis_calculates_confirmed_history_metrics(self) -> None:
        from qq_bot.intraday_evidence import build_daily_basis

        basis = build_daily_basis(
            [
                {"date": f"2026-07-0{idx}", "close": 9 + idx, "high": 10 + idx, "low": 8 + idx, "amount": idx * 100}
                for idx in range(1, 6)
            ],
            trusted_trade_date="2026-07-05",
            source="full_market_recent_price_cache",
        )

        self.assertEqual(basis["status"], "ok")
        self.assertTrue(basis["confirmed"])
        self.assertFalse(basis["temporary"])
        self.assertEqual(basis["as_of"], "2026-07-05")
        self.assertEqual(basis["close"], 14.0)
        self.assertEqual(basis["ma5"], 12.0)
        self.assertAlmostEqual(basis["return_1d_pct"], 7.6923)
        self.assertAlmostEqual(basis["return_5d_pct"], 40.0)
        self.assertEqual(basis["trend"], "短线偏强")

    def test_intraday_overlay_is_temporary_and_preserves_verified_quote(self) -> None:
        from qq_bot.intraday_evidence import build_intraday_overlay

        overlay = build_intraday_overlay(
            {
                "status": "ok",
                "market_session": "open",
                "quotes": {
                    "000977": {
                        "price": 63.79,
                        "change_pct": -5.16,
                        "amount": 4_706_240_000,
                        "latest_quote_time": "2026-07-10 10:39:20",
                        "source": "a-stock-data/tencent",
                        "stale": False,
                    }
                },
            },
            target="000977",
        )

        self.assertEqual(overlay["status"], "ok")
        self.assertTrue(overlay["temporary"])
        self.assertFalse(overlay["confirmed_close"])
        self.assertEqual(overlay["price"], 63.79)
        self.assertEqual(overlay["amount_yi"], 47.0624)
        self.assertEqual(overlay["as_of"], "2026-07-10 10:39:20")

    def test_evidence_pack_keeps_daily_basis_when_realtime_is_missing(self) -> None:
        from qq_bot.evidence import build_evidence_pack

        evidence = build_evidence_pack(
            question="浪潮信息现在怎么看",
            intent="stock_deep_analysis",
            target="000977",
            required_tools=["data_trust", "realtime_quote", "stock_research_snapshot"],
            tool_results=[
                ToolResult(
                    "data_trust",
                    status="ok",
                    data={
                        "status": "degraded",
                        "latest_trade_date": "2026-07-09",
                        "daily_cache": {"effective_trade_date": "2026-07-09", "status": "ok"},
                    },
                    latest_trade_date="2026-07-09",
                ),
                ToolResult("realtime_quote", "000977", "empty", reason="实时报价暂不可用。"),
                ToolResult(
                    "stock_research_snapshot",
                    "000977",
                    "ok",
                    data={
                        "profile": {"name": "浪潮信息"},
                        "factors": {},
                        "daily_basis": {
                            "status": "ok",
                            "confirmed": True,
                            "temporary": False,
                            "as_of": "2026-07-09",
                            "close": 65.0,
                            "ma5": 63.0,
                            "return_5d_pct": 4.2,
                            "trend": "短线偏强",
                            "source": "full_market_recent_price_cache",
                        },
                    },
                    latest_trade_date="2026-07-09",
                ),
            ],
        )

        self.assertEqual(evidence["daily_basis"]["as_of"], "2026-07-09")
        self.assertEqual(evidence["daily_basis"]["close"], 65.0)
        self.assertEqual(evidence["intraday_overlay"]["status"], "missing")
        self.assertEqual(evidence["evidence_mode"], "historical_only")

    def test_stock_renderer_explains_historical_basis_and_intraday_overlay(self) -> None:
        from qq_bot.qq_message_renderer import render_stock_analysis

        text = render_stock_analysis(
            {"summary": "历史趋势偏强，盘中回落，需要观察承接。", "interpretations": [], "watch_points": []},
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "daily_basis": {
                    "status": "ok",
                    "as_of": "2026-07-09",
                    "close": 65.0,
                    "ma5": 63.0,
                    "return_5d_pct": 4.2,
                    "drawdown_20d_pct": -3.1,
                    "trend": "短线偏强",
                },
                "intraday_overlay": {
                    "status": "ok",
                    "as_of": "2026-07-10 10:39:20",
                    "price": 63.79,
                    "change_pct": -5.16,
                    "amount_yi": 47.0624,
                    "temporary": True,
                    "stale": False,
                },
                "observations": [],
                "metrics": {},
                "missing_evidence": [],
            },
        )

        self.assertIn("【历史日线基础】", text)
        self.assertIn("截至 2026-07-09", text)
        self.assertIn("近5日 +4.2%", text)
        self.assertIn("【盘中实时观察】", text)
        self.assertIn("63.79 元", text)
        self.assertIn("盘中临时数据", text)
        for forbidden in ("cache", "fresh", "market_sync_status"):
            self.assertNotIn(forbidden, text)

    def test_deepseek_serialization_keeps_bounded_two_layer_contract(self) -> None:
        from qq_bot.llm_provider import serialize_evidence_for_llm

        encoded = serialize_evidence_for_llm(
            {
                "question": "分析000977",
                "daily_basis": {"as_of": "2026-07-09", "close": 65.0, "confirmed": True},
                "intraday_overlay": {"as_of": "2026-07-10 10:39:20", "price": 63.79, "temporary": True},
                "token": "must-not-leak",
            }
        )
        payload = json.loads(encoded)

        self.assertEqual(payload["daily_basis"]["close"], 65.0)
        self.assertEqual(payload["intraday_overlay"]["price"], 63.79)
        self.assertNotIn("token", payload)

    def test_stock_renderer_explains_incompatible_source_times_in_plain_chinese(self) -> None:
        from qq_bot.qq_message_renderer import render_stock_analysis

        text = render_stock_analysis(
            {"summary": "价格保持活跃。", "interpretations": [], "watch_points": []},
            {
                "target": "000001",
                "resolved_target": {"name": "测试股票"},
                "daily_basis": {"status": "ok", "as_of": "2026-07-09", "close": 10.0},
                "intraday_overlay": {"status": "ok", "as_of": "2026-07-10 14:30:00", "price": 10.5},
                "blocked_claim_types": ["simultaneous_flow"],
                "observations": [],
                "metrics": {},
                "missing_evidence": [],
            },
        )

        self.assertIn("价格与资金数据时间不一致", text)
        self.assertNotIn("simultaneous_flow", text)

    def test_legacy_stock_renderer_never_turns_missing_intraday_change_into_zero(self) -> None:
        from qq_bot.qq_message_renderer import render_stock_analysis

        text = render_stock_analysis(
            {"summary": "", "interpretations": [], "watch_points": []},
            {
                "target": "000977",
                "resolved_target": {"name": "浪潮信息"},
                "daily_basis": {"status": "ok", "as_of": "2026-07-09", "close": 65.0},
                "intraday_overlay": {
                    "status": "ok",
                    "as_of": "2026-07-10 10:39:20",
                    "price": 63.79,
                    "change_pct": None,
                },
                "observations": [],
                "metrics": {},
                "missing_evidence": [],
            },
        )

        self.assertIn("涨跌幅未核验", text)
        self.assertNotIn("涨跌幅 +0.00%", text)


if __name__ == "__main__":
    unittest.main()
