from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("md_to_docx", ROOT / "scripts" / "md_to_docx.py")
assert SPEC and SPEC.loader
md_to_docx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(md_to_docx)


class MarkdownTableParsingTests(unittest.TestCase):
    def test_parse_markdown_table_returns_clean_cells(self) -> None:
        lines = [
            "| 代码 | 名称 | 得分 |",
            "| --- | :--- | ---: |",
            "| 688218 | 江苏北人 | 87.7 |",
        ]

        rows, next_index = md_to_docx._parse_markdown_table(lines, 0)

        self.assertEqual(rows, [["代码", "名称", "得分"], ["688218", "江苏北人", "87.7"]])
        self.assertEqual(next_index, 3)

    def test_parse_markdown_table_rejects_mismatched_columns(self) -> None:
        lines = ["| 代码 | 名称 |", "| --- | --- |", "| 688218 |"]

        with self.assertRaisesRegex(ValueError, "第 3 行.*列数"):
            md_to_docx._parse_markdown_table(lines, 0)

    def test_sequoia_header_gets_enough_width_to_avoid_midword_wrap(self) -> None:
        rows = [
            ["代码", "名称", "统一分", "Pro等级", "Pro分", "AKQ等级", "AKQ分", "买点", "风险", "Sequoia", "权重"],
            ["688218", "江苏北人", "87.7", "A 级重点观察", "96.8", "AKQ-A", "80.0", "强势回踩", "无", "否", "0%"],
        ]

        widths = md_to_docx._choose_column_widths(rows)

        self.assertGreaterEqual(widths[9], 900)
        self.assertEqual(sum(widths), md_to_docx.STYLE["content_width_dxa"])


class DocxRenderingStructureTests(unittest.TestCase):
    def test_conversion_creates_styled_real_table(self) -> None:
        markdown = """# A股精简日报

- 报告日期：2026-06-27
- 报告类型：精简版
- 声明：仅用于研究复盘

## 综合严选观察池 Top 10

| 代码 | 名称 | 统一分 | 风险 |
| --- | --- | --- | --- |
| 688218 | 江苏北人 | 87.7 | 无 |
"""
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "report.md"
            target = Path(tmp) / "report.docx"
            source.write_text(markdown, encoding="utf-8")

            md_to_docx.convert_md_to_docx(source, target)
            document = Document(target)

        self.assertEqual(len(document.tables), 2)
        watchlist = document.tables[1]
        self.assertEqual(watchlist.cell(0, 0).text, "代码")
        self.assertEqual(watchlist.cell(1, 1).text, "江苏北人")
        self.assertIsNotNone(watchlist.rows[0]._tr.get_or_add_trPr().find(qn("w:tblHeader")))
        self.assertIsNotNone(watchlist._tbl.tblPr.find(qn("w:tblW")))
        self.assertEqual(len(watchlist._tbl.tblGrid.gridCol_lst), 4)


class RealDailyReportRegressionTests(unittest.TestCase):
    def test_2026_06_27_report_keeps_content_and_tables(self) -> None:
        source = ROOT / "outputs" / "a_share_daily_report_2026-06-27.md"
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "daily.docx"

            md_to_docx.convert_md_to_docx(source, target)
            document = Document(target)

        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        table_text = "\n".join(
            cell.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        )
        self.assertGreaterEqual(len(document.tables), 3)
        self.assertIn("A股精简日报", text)
        self.assertIn("综合严选观察池 Top 10", text)
        self.assertIn("江苏北人", table_text)
        self.assertNotIn("代码 | 名称", text)


if __name__ == "__main__":
    unittest.main()
