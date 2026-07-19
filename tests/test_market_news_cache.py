from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from qq_bot import config
from qq_bot import sector_evidence
from scripts import fetch_market_news as market_news


class MarketNewsPayloadTest(unittest.TestCase):
    def test_atomic_structured_sidecar_has_schema_timezone_and_source_ids(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "market_news_2026-06-29.json"
            items = [
                {"source": "东方财富7x24快讯", "title": "医药行业消息"},
                {"source": "新浪财经滚动新闻", "title": "创新药获批"},
                {"source": "其他公开源", "title": "医疗器械更新"},
            ]

            payload = market_news.build_news_cache_payload(
                "2026-06-29",
                items,
                [{"source": "eastmoney_fast_news", "success": True}],
            )
            written = market_news.write_news_cache_atomic(payload, path)
            loaded = json.loads(written.read_text(encoding="utf-8"))

            self.assertEqual(loaded["schema_version"], "1.0")
            self.assertEqual(loaded["target_date"], "2026-06-29")
            self.assertIsNotNone(datetime.fromisoformat(loaded["generated_at"]).utcoffset())
            self.assertEqual(
                [item["source_id"] for item in loaded["items"]],
                ["eastmoney_fast_news", "sina_finance_roll", "unknown_news_source"],
            )
            self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_payload_keeps_only_public_whitelist_fields(self):
        payload = market_news.build_news_cache_payload(
            "2026-06-29",
            [
                {
                    "source": "东方财富7x24快讯",
                    "source_id": "eastmoney_fast_news",
                    "time": "2026-06-29 09:10:00",
                    "title": "医药行业消息",
                    "summary": "创新药相关背景",
                    "url": "https://example.test/news/1",
                    "related_stocks": "600000",
                    "category": "行业消息",
                    "impact_direction": "利好",
                    "themes": ["医药生物"],
                    "cookie": "session=secret",
                    "headers": {"Authorization": "Bearer secret"},
                    "token": "secret-token",
                    "traceback": "private stack",
                }
            ],
            [
                {
                    "source": "eastmoney_fast_news",
                    "success": True,
                    "fetched_count": 3,
                    "matched_count": 1,
                    "http_status": 200,
                    "endpoint": "https://example.test/private",
                    "api_key": "secret-key",
                    "error": "private failure",
                    "traceback": "private stack",
                }
            ],
        )

        self.assertEqual(
            set(payload["items"][0]),
            {
                "source",
                "source_id",
                "time",
                "title",
                "summary",
                "url",
                "related_stocks",
                "category",
                "impact_direction",
                "themes",
            },
        )
        self.assertEqual(
            set(payload["sources"][0]),
            {"source", "success", "fetched_count", "matched_count", "http_status"},
        )
        serialized = json.dumps(payload, ensure_ascii=False)
        for secret in ("session=secret", "Bearer secret", "secret-token", "secret-key", "private stack"):
            self.assertNotIn(secret, serialized)

    def test_failed_replace_does_not_create_final_file(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "market_news_latest.json"
            payload = market_news.build_news_cache_payload("2026-06-29", [], [])

            with mock.patch.object(Path, "replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    market_news.write_news_cache_atomic(payload, path)

            self.assertFalse(path.exists())
            self.assertFalse(path.with_suffix(".json.tmp").exists())


class MarketNewsConfigTest(unittest.TestCase):
    def test_cache_path_defaults_to_latest_output(self):
        self.assertEqual(
            config.QQ_BOT_MARKET_NEWS_CACHE_PATH,
            config.OUTPUTS_DIR / "market_news_latest.json",
        )

    def test_env_example_has_credential_free_cache_path(self):
        example = (market_news.PROJECT_ROOT / "config" / "qq_bot.env.example").read_text(encoding="utf-8")
        self.assertIn("QQ_BOT_MARKET_NEWS_CACHE_PATH=outputs/market_news_latest.json", example)


class SectorNewsContextTest(unittest.TestCase):
    def _write(self, directory: str, target_date: str, items: list[dict]) -> Path:
        path = Path(directory) / "market_news_latest.json"
        payload = market_news.build_news_cache_payload(target_date, items, [])
        market_news.write_news_cache_atomic(payload, path)
        return path

    def _complete_item(self) -> dict:
        return {
            "source": "公开财经源",
            "source_id": "public_source",
            "time": "2026-06-29 09:10:00",
            "title": "医药板块盘前动态",
            "summary": "创新药行业背景",
            "url": "https://example.test/news/valid",
            "related_stocks": "600000",
            "category": "行业消息",
            "impact_direction": "利好",
            "themes": ["医药生物"],
        }

    def test_invalid_public_scalar_fields_fail_closed(self):
        invalid_values = {
            "title": {"text": "医药"},
            "summary": ["医药"],
            "source": 123,
            "source_id": {"id": "public_source"},
            "time": 20260629,
            "url": ["https://example.test/news/invalid"],
            "related_stocks": {"code": "600000"},
            "category": 1,
            "impact_direction": True,
        }
        for field, invalid_value in invalid_values.items():
            with self.subTest(field=field), TemporaryDirectory() as tmp:
                item = self._complete_item()
                item[field] = invalid_value
                path = self._write(tmp, "2026-06-29", [item])

                result = sector_evidence.load_sector_news_context(
                    path, "医药", ["医药生物"], ["创新药"], now=datetime(2026, 6, 29, 10, 0)
                )

                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["items"], [])
                self.assertEqual(result["source"], "local_news_cache")

    def test_invalid_theme_element_fails_closed_without_text_matching(self):
        with TemporaryDirectory() as tmp:
            item = self._complete_item()
            item.update(title="银行板块盘前动态", summary="市场背景", themes=[{"text": "医药"}])
            path = self._write(tmp, "2026-06-29", [item])

            result = sector_evidence.load_sector_news_context(
                path, "医药", [], [], now=datetime(2026, 6, 29, 10, 0)
            )

            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["items"], [])
            self.assertEqual(result["reason"], "未找到可确认的新闻催化")

    def test_malformed_and_wrong_type_cache_fail_closed(self):
        with TemporaryDirectory() as tmp:
            malformed = Path(tmp) / "malformed.json"
            malformed.write_text("{not-json", encoding="utf-8")
            wrong_type = Path(tmp) / "wrong-type.json"
            wrong_type.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
            wrong_items = Path(tmp) / "wrong-items.json"
            wrong_items.write_text(
                json.dumps({"target_date": "2026-06-29", "items": {"title": "not-a-list"}}),
                encoding="utf-8",
            )
            wrong_item = Path(tmp) / "wrong-item.json"
            wrong_item.write_text(
                json.dumps({"target_date": "2026-06-29", "items": ["not-an-object"]}),
                encoding="utf-8",
            )

            for path in (Path(tmp) / "missing.json", malformed, wrong_type, wrong_items, wrong_item):
                result = sector_evidence.load_sector_news_context(
                    path, "医药", ["医药生物"], ["中药"], now=datetime(2026, 6, 29, 10, 0)
                )
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["items"], [])
                self.assertEqual(result["source"], "local_news_cache")
                self.assertTrue(result["reason"])

    def test_stale_matches_are_historical_context(self):
        with TemporaryDirectory() as tmp:
            path = self._write(
                tmp,
                "2026-06-29",
                [{"source_id": "eastmoney_fast_news", "title": "中药行业消息", "themes": ["中药"]}],
            )

            result = sector_evidence.load_sector_news_context(
                path, "医药", ["医药生物"], ["中药"], now=datetime(2026, 6, 30, 10, 0)
            )

            self.assertEqual(result["status"], "stale")
            self.assertEqual(result["target_date"], "2026-06-29")
            self.assertEqual(result["items"][0]["causality_status"], "historical_context")
            self.assertNotEqual(result["reason"], "未找到可确认的新闻催化")

    def test_canonical_alias_source_name_theme_title_and_summary_match(self):
        with TemporaryDirectory() as tmp:
            path = self._write(
                tmp,
                "2026-06-29",
                [
                    {
                        "source": "公开财经源",
                        "source_id": "one",
                        "time": "2026-06-29 09:10:00",
                        "title": "医药板块盘前动态",
                        "summary": "背景",
                        "url": "https://example.test/news/one",
                        "related_stocks": "600000",
                        "category": "行业消息",
                        "impact_direction": "利好",
                        "themes": [],
                    },
                    {"source_id": "two", "title": "医 药 生 物获政策支持", "summary": "背景", "themes": []},
                    {"source_id": "three", "title": "行业盘中动态", "summary": "中药需求增长", "themes": []},
                    {"source_id": "four", "title": "行业盘中动态", "summary": "背景", "themes": ["创新 药"]},
                    {"source_id": "five", "title": "医疗器械更新", "summary": "背景", "themes": []},
                ],
            )

            result = sector_evidence.load_sector_news_context(
                path,
                " 医药 ",
                ["医药生物", "", "  "],
                ["中药", "创新药", "医疗器械"],
                now=datetime(2026, 6, 29, 10, 0),
            )

            self.assertEqual(result["status"], "ok")
            self.assertEqual([item["source_id"] for item in result["items"]], ["one", "two", "three", "four", "five"])
            self.assertTrue(all(item["causality_status"] == "candidate_catalyst" for item in result["items"]))
            self.assertEqual(
                set(result["items"][0]),
                {
                    "source",
                    "source_id",
                    "time",
                    "title",
                    "summary",
                    "url",
                    "related_stocks",
                    "category",
                    "impact_direction",
                    "themes",
                    "causality_status",
                },
            )
            self.assertIn("候选", result["reason"])
            self.assertNotIn("已证明", result["reason"])

    def test_no_match_and_empty_aliases_do_not_match_everything(self):
        with TemporaryDirectory() as tmp:
            path = self._write(
                tmp,
                "2026-06-29",
                [{"source_id": "unrelated", "title": "银行板块调整", "summary": "利率背景", "themes": ["金融"]}],
            )

            result = sector_evidence.load_sector_news_context(
                path, "光伏设备", ["", "  "], [""], now=datetime(2026, 6, 29, 10, 0)
            )

            self.assertEqual(result["status"], "empty")
            self.assertEqual(result["items"], [])
            self.assertEqual(result["reason"], "未找到可确认的新闻催化")


class MarketNewsOrchestrationTest(unittest.TestCase):
    def test_cli_default_markdown_path_follows_explicit_target_date(self):
        with mock.patch("sys.argv", ["fetch_market_news.py", "--date", "2026-06-29"]):
            args = market_news.parse_args()

        self.assertEqual(
            Path(args.output),
            market_news.OUTPUT_DIR / "market_news_2026-06-29.md",
        )

    def test_cli_success_writes_date_specific_and_latest_sidecars(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(
                date="2026-06-29",
                output=str(root / "outputs" / "market_news_2026-06-29.md"),
                status_output=str(root / "outputs" / "market_news_fetch_status.json"),
                limit=8,
                timeout=10,
            )
            raw_item = {
                "source": "东方财富7x24快讯",
                "time": "2026-06-29 09:10:00",
                "title": "医药行业上涨",
                "summary": "创新药获批推动板块走强",
                "url": "https://example.test/news/1",
                "related_stocks": "",
                "category": "行业消息",
                "impact_direction": "利好",
                "themes": ["医药生物"],
                "token": "secret-token",
            }
            source_status = {
                "source": "eastmoney_fast_news",
                "success": True,
                "fetched_count": 1,
                "matched_count": 1,
            }

            with (
                mock.patch.object(market_news, "parse_args", return_value=args),
                mock.patch.object(market_news, "fetch_eastmoney_fast_news", return_value=([raw_item], source_status)),
                mock.patch.object(market_news, "fetch_sina_roll_news") as sina,
                mock.patch.object(market_news, "load_watchlist_stocks", return_value=[]),
                mock.patch.object(market_news, "OUTPUT_DIR", root / "outputs"),
                mock.patch.object(market_news, "DATA_DIR", root / "data"),
            ):
                self.assertEqual(market_news.main(), 0)

            dated = root / "outputs" / "market_news_2026-06-29.json"
            latest = root / "outputs" / "market_news_latest.json"
            status_payload = json.loads(Path(args.status_output).read_text(encoding="utf-8"))
            self.assertTrue(dated.exists())
            self.assertEqual(json.loads(dated.read_text(encoding="utf-8")), json.loads(latest.read_text(encoding="utf-8")))
            self.assertNotIn("items", status_payload)
            self.assertNotIn("secret-token", Path(args.status_output).read_text(encoding="utf-8"))
            self.assertNotIn("secret-token", latest.read_text(encoding="utf-8"))
            sina.assert_not_called()

    def test_fetch_market_news_keeps_markdown_status_tuple_contract(self):
        raw_item = {
            "source": "东方财富7x24快讯",
            "time": "2026-06-29 09:10:00",
            "title": "医药行业上涨",
            "summary": "创新药获批推动板块走强",
            "url": "https://example.test/news/1",
            "related_stocks": "",
            "category": "行业消息",
            "impact_direction": "利好",
            "themes": ["医药生物"],
        }
        source_status = {
            "source": "eastmoney_fast_news",
            "success": True,
            "fetched_count": 1,
            "matched_count": 1,
        }

        with (
            mock.patch.object(market_news, "fetch_eastmoney_fast_news", return_value=([raw_item], source_status)),
            mock.patch.object(market_news, "fetch_sina_roll_news") as sina,
            mock.patch.object(market_news, "load_watchlist_stocks", return_value=[]),
        ):
            result = market_news.fetch_market_news("2026-06-29")

        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)
        markdown, status = result
        self.assertIsInstance(markdown, str)
        self.assertIsInstance(status, dict)
        self.assertNotIn("items", status)
        self.assertIn("# 今日A股重大消息", markdown)
        self.assertEqual(status["item_count"], 1)
        sina.assert_not_called()


if __name__ == "__main__":
    unittest.main()
