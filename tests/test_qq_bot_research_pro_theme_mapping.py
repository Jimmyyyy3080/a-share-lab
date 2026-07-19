import json
from pathlib import Path

from qq_bot.research_pro.catalyst_library import build_catalyst_pack
from qq_bot.research_pro.theme_mapping import confirm_mapped_theme, match_theme_mappings


ROOT = Path(__file__).resolve().parents[1]
MAPPING_PATH = ROOT / "config" / "research_theme_mappings.example.json"


def test_example_theme_mapping_config_has_required_fields_and_no_secrets():
    mappings = json.loads(MAPPING_PATH.read_text(encoding="utf-8"))

    assert mappings["version"] == 1
    for group in ("policy_mappings", "overseas_mappings"):
        assert mappings[group]
        for item in mappings[group]:
            assert item["id"]
            assert item["keywords"]
            assert item["themes"]
            assert all(theme["name"] for theme in item["themes"])
    raw = MAPPING_PATH.read_text(encoding="utf-8").lower()
    for forbidden in ("token", "secret", "cookie", "sk-", "http://", "https://"):
        assert forbidden not in raw


def test_match_theme_mappings_handles_exact_alias_ambiguous_and_no_match():
    mappings = {
        "policy_mappings": [
            {
                "id": "ai_policy",
                "keywords": ["人工智能", "算力"],
                "themes": [{"name": "算力", "aliases": ["AI服务器", "服务器"]}],
                "confidence": "medium",
            },
            {
                "id": "domestic_substitution",
                "keywords": ["国产替代", "信创"],
                "themes": [{"name": "半导体", "aliases": ["芯片"]}, {"name": "信创", "aliases": []}],
                "confidence": "medium",
            },
        ],
        "overseas_mappings": [
            {
                "id": "nvidia_ai",
                "keywords": ["英伟达", "NVIDIA"],
                "themes": [{"name": "算力", "aliases": ["AI服务器"]}, {"name": "光模块", "aliases": ["CPO"]}],
                "confidence": "medium",
            }
        ],
    }

    exact = match_theme_mappings({"type": "policy_catalyst", "summary": "人工智能政策支持算力建设"}, mappings)
    alias = match_theme_mappings({"type": "overseas_mapping", "summary": "NVIDIA 隔夜走强，AI服务器映射"}, mappings)
    ambiguous = match_theme_mappings({"type": "policy_catalyst", "summary": "国产替代与信创方向活跃"}, mappings)
    none = match_theme_mappings({"type": "policy_catalyst", "summary": "农业机械补贴更新"}, mappings)

    assert exact[0]["mapping_id"] == "ai_policy"
    assert "算力" in exact[0]["related_themes"]
    assert alias[0]["mapping_id"] == "nvidia_ai"
    assert alias[0]["mapping_type"] == "overseas"
    assert ambiguous[0]["match_status"] == "ambiguous"
    assert none == []


def test_confirm_mapped_theme_requires_ashare_confirmation():
    mapping = {
        "related_themes": ["算力", "服务器"],
        "mapping_type": "overseas",
        "source": "overseas_market",
        "date": "2026-07-08",
    }

    confirmed = confirm_mapped_theme(
        mapping,
        {"primary": {"name": "算力", "change_pct": 3.2, "up_count": 72}},
        {"continuity": {"label": "continuous_inflow"}},
    )
    watch_only = confirm_mapped_theme(
        mapping,
        {"primary": {"name": "算力", "change_pct": 0.2, "up_count": 12}},
        None,
    )
    rejected = confirm_mapped_theme({"related_themes": []}, {}, None)

    assert confirmed["status"] == "confirmed"
    assert "A 股方向已有涨幅或扩散确认" in confirmed["explanation"]
    assert watch_only["status"] == "watch_only"
    assert rejected["status"] == "rejected"


def test_catalyst_pack_downgrades_unconfirmed_mapping_and_confirms_supported_mapping():
    mappings = {
        "overseas_mappings": [
            {
                "id": "nvidia_ai",
                "keywords": ["英伟达"],
                "themes": [{"name": "算力", "aliases": ["服务器"]}],
                "confidence": "medium",
            }
        ],
        "policy_mappings": [],
    }

    unconfirmed = build_catalyst_pack(
        {
            "theme_mappings": mappings,
            "sector_news": [
                {"date": "2026-07-08", "type": "overseas", "title": "英伟达隔夜走强", "source": "overseas_market"}
            ],
            "sector_context": {"primary": {"name": "算力", "change_pct": 0.3, "up_count": 8}},
        }
    )
    confirmed = build_catalyst_pack(
        {
            "theme_mappings": mappings,
            "sector_news": [
                {"date": "2026-07-08", "type": "overseas", "title": "英伟达隔夜走强", "source": "overseas_market"}
            ],
            "sector_context": {"primary": {"name": "算力", "change_pct": 3.2, "up_count": 72}},
            "capital_timeline": {"continuity": {"label": "continuous_inflow"}},
        }
    )

    assert unconfirmed["items"][0]["mapping_status"] == "watch_only"
    assert unconfirmed["items"][0]["confidence"] == "low"
    assert confirmed["items"][0]["mapping_status"] == "confirmed"
    assert confirmed["items"][0]["confidence"] == "high"
