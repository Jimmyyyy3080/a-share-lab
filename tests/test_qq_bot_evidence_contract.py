from qq_bot.evidence import build_evidence_pack
from qq_bot.evidence_contract import normalize_tool_result
from qq_bot.tools import ToolResult


def test_normalized_evidence_preserves_zero_missing_units_and_lineage():
    rows = normalize_tool_result(
        ToolResult(
            "stock_capital_flow",
            "000001",
            "ok",
            data={
                "records": [
                    {
                        "date": "2026-07-10",
                        "main_net_yuan": None,
                        "small_net_yuan": 0.0,
                    }
                ]
            },
            sources=["fixture/flow"],
            latest_trade_date="2026-07-10",
        )
    )

    by_field = {item["raw_field"]: item for item in rows}
    assert by_field["main_net_yuan"]["value"] is None
    assert by_field["small_net_yuan"]["value"] == 0.0
    assert by_field["small_net_yuan"]["unit"] == "yuan"
    assert by_field["small_net_yuan"]["trade_date"] == "2026-07-10"
    assert by_field["small_net_yuan"]["source"] == "fixture/flow"
    assert by_field["small_net_yuan"]["lineage"] == "stock_capital_flow.records.small_net_yuan"


def test_normalized_evidence_represents_failed_tool_without_fake_value():
    rows = normalize_tool_result(
        ToolResult("stock_reports", "000001", "failed", reason="upstream timeout")
    )

    assert rows == [
        {
            "metric": "stock_reports",
            "value": None,
            "unit": "",
            "as_of": "",
            "trade_date": "",
            "report_period": "",
            "source": "",
            "status": "failed",
            "quality": "low",
            "raw_field": "",
            "unavailable_reason": "upstream timeout",
            "lineage": "stock_reports",
        }
    ]


def test_evidence_pack_exposes_normalized_contract_for_writer_and_scoring():
    pack = build_evidence_pack(
        question="测试股票资金",
        intent="stock_deep_analysis",
        target="000001",
        tool_results=[
            ToolResult(
                "stock_financials",
                "000001",
                "ok",
                data={
                    "records": [
                        {
                            "report_period": "2026-03-31",
                            "revenue_yuan": 900_000_000.0,
                            "roe_pct": 12.0,
                        }
                    ]
                },
                sources=["mootdx_finance"],
                latest_trade_date="2026-03-31",
            )
        ],
    )

    metrics = {item["metric"]: item for item in pack["normalized_evidence"]}
    assert metrics["revenue"]["value"] == 900_000_000.0
    assert metrics["revenue"]["unit"] == "yuan"
    assert metrics["revenue"]["report_period"] == "2026-03-31"
    assert metrics["roe"]["unit"] == "percent"
