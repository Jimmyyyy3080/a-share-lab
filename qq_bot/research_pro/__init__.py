"""Research Pro evidence, scoring, and rendering helpers."""

from qq_bot.research_pro.cross_section import compare_research_targets
from qq_bot.research_pro.capital_migration import build_capital_migration_story
from qq_bot.research_pro.catalyst_conviction import build_catalyst_conviction
from qq_bot.research_pro.cross_section_matrix import build_cross_section_matrix
from qq_bot.research_pro.attribution import build_sector_driver_attribution, build_stock_driver_attribution
from qq_bot.research_pro.evidence_pack import build_sector_evidence_pack, build_stock_evidence_pack
from qq_bot.research_pro.scenario_engine import build_scenarios
from qq_bot.research_pro.scorecard import build_formal_scorecard
from qq_bot.research_pro.scoring import score_sector_pack, score_stock_pack, score_stock_pack_v2
from qq_bot.research_pro.writer import render_sector_research_pro, render_stock_research_pro

__all__ = [
    "compare_research_targets",
    "build_capital_migration_story",
    "build_catalyst_conviction",
    "build_cross_section_matrix",
    "build_stock_driver_attribution",
    "build_sector_driver_attribution",
    "build_scenarios",
    "build_formal_scorecard",
    "build_stock_evidence_pack",
    "build_sector_evidence_pack",
    "score_stock_pack",
    "score_stock_pack_v2",
    "score_sector_pack",
    "render_stock_research_pro",
    "render_sector_research_pro",
]
