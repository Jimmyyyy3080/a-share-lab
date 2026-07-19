"""把 Markdown 日报转换为专业机构研究简报风格的 Word 文档。

支持日报所需的标题、正文、两级项目符号和 Markdown 表格。表格会转换为
具有固定几何、重复表头和明确对齐方式的真实 Word 表格。
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

try:
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor
except ImportError as exc:  # pragma: no cover - exercised only in an incomplete runtime.
    print("缺少依赖 python-docx，无法生成 Word 文件。", file=sys.stderr)
    print("请先运行：python -m pip install python-docx", file=sys.stderr)
    raise SystemExit(2) from exc


STYLE = {
    "preset": "standard_business_brief/a_share_daily_brief",
    "page_mm": (210, 297),
    "margins_mm": (15, 15, 15, 15),
    "header_footer_mm": 8,
    "content_width_dxa": 10206,
    "table_indent_dxa": 120,
    "cell_margins_dxa": {"top": 90, "bottom": 90, "start": 120, "end": 120},
    "font_ascii": "Arial",
    "font_east_asia": "PingFang SC",
    "body_size": 10.5,
    "body_after": 5,
    "body_line_spacing": 1.10,
    "title_size": 24,
    "h2_size": 14,
    "h3_size": 11.5,
    "navy": "123B5D",
    "ink": "17212B",
    "muted": "667785",
    "risk": "9C2F2F",
    "risk_fill": "F7EEEE",
    "stripe_fill": "F4F6F8",
    "border": "D7E0E6",
    "meta_fill": "F1F4F6",
}

COMPACT_HEADERS = {
    "代码",
    "得分",
    "统一分",
    "Pro分",
    "AKQ分",
    "等级",
    "Pro等级",
    "AKQ等级",
    "风险",
    "权重",
    "Sequoia",
}


def _set_run_font(
    run,
    *,
    size: float | None = None,
    bold: bool | None = None,
    color: str | None = None,
    italic: bool | None = None,
) -> None:
    """同时设置西文与中文字体，避免渲染器采用不一致的回退字体。"""
    run.font.name = STYLE["font_ascii"]
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.get_or_add_rFonts()
    r_fonts.set(qn("w:ascii"), STYLE["font_ascii"])
    r_fonts.set(qn("w:hAnsi"), STYLE["font_ascii"])
    r_fonts.set(qn("w:eastAsia"), STYLE["font_east_asia"])
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    if italic is not None:
        run.italic = italic


def _configure_styles(document) -> None:
    """解析并应用 A 方案的固定字体、层级和段落节奏。"""
    normal = document.styles["Normal"]
    normal.font.name = STYLE["font_ascii"]
    normal._element.rPr.rFonts.set(qn("w:ascii"), STYLE["font_ascii"])
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), STYLE["font_ascii"])
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), STYLE["font_east_asia"])
    normal.font.size = Pt(STYLE["body_size"])
    normal.font.color.rgb = RGBColor.from_string(STYLE["ink"])
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(STYLE["body_after"])
    normal.paragraph_format.line_spacing = STYLE["body_line_spacing"]

    heading_tokens = (
        ("Heading 1", STYLE["title_size"], 0, 8),
        ("Heading 2", STYLE["h2_size"], 14, 6),
        ("Heading 3", STYLE["h3_size"], 9, 4),
    )
    for name, size, before, after in heading_tokens:
        style = document.styles[name]
        style.font.name = STYLE["font_ascii"]
        style._element.rPr.rFonts.set(qn("w:ascii"), STYLE["font_ascii"])
        style._element.rPr.rFonts.set(qn("w:hAnsi"), STYLE["font_ascii"])
        style._element.rPr.rFonts.set(qn("w:eastAsia"), STYLE["font_east_asia"])
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(STYLE["navy"])
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.widow_control = True

    list_tokens = {
        "List Bullet": (Inches(0.25), Inches(-0.14)),
        "List Bullet 2": (Inches(0.5), Inches(-0.14)),
    }
    for name, (left, first) in list_tokens.items():
        style = document.styles[name]
        style.font.name = STYLE["font_ascii"]
        style._element.rPr.rFonts.set(qn("w:eastAsia"), STYLE["font_east_asia"])
        style.font.size = Pt(STYLE["body_size"])
        style.paragraph_format.left_indent = left
        style.paragraph_format.first_line_indent = first
        style.paragraph_format.space_after = Pt(3)
        style.paragraph_format.line_spacing = 1.10


def _configure_section(section) -> None:
    """设置 A4 页面和紧凑但留白充足的版心。"""
    section.page_width = Mm(STYLE["page_mm"][0])
    section.page_height = Mm(STYLE["page_mm"][1])
    top, right, bottom, left = STYLE["margins_mm"]
    section.top_margin = Mm(top)
    section.right_margin = Mm(right)
    section.bottom_margin = Mm(bottom)
    section.left_margin = Mm(left)
    section.header_distance = Mm(STYLE["header_footer_mm"])
    section.footer_distance = Mm(STYLE["header_footer_mm"])


def _append_field(paragraph, instruction: str, fallback: str = "1") -> None:
    """添加带可见回退值的 Word 字段。"""
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    code = OxmlElement("w:instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = fallback
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, code, separate, text, end))
    _set_run_font(run, size=8, color=STYLE["muted"])


def _set_paragraph_border(paragraph, *, side: str, color: str, size: int, space: int) -> None:
    """给段落添加单侧细线，用于克制的研究简报层级。"""
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        p_pr.append(borders)
    border = OxmlElement(f"w:{side}")
    border.set(qn("w:val"), "single")
    border.set(qn("w:sz"), str(size))
    border.set(qn("w:space"), str(space))
    border.set(qn("w:color"), color)
    borders.append(border)


def _configure_header_footer(section) -> None:
    """添加安静的运行页眉、研究边界与页码。"""
    header = section.header.paragraphs[0]
    header.text = "A-SHARE DAILY RESEARCH  |  A股每日研究简报"
    header.paragraph_format.space_after = Pt(0)
    _set_run_font(header.runs[0], size=8.2, bold=True, color=STYLE["muted"])

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.paragraph_format.space_before = Pt(0)
    footer.paragraph_format.space_after = Pt(0)
    run = footer.add_run("仅用于研究复盘，不构成投资建议  |  ")
    _set_run_font(run, size=8, color=STYLE["muted"])
    _append_field(footer, "PAGE")


def _clean_inline_markdown(text: str) -> str:
    """清除日报使用的轻量 Markdown 标记。"""
    return text.replace("**", "").replace("`", "")


def _add_inline_runs(paragraph, text: str, *, size: float | None = None) -> None:
    """保留粗体与代码片段的弱层级，不把 Markdown 标记带入 Word。"""
    cursor = 0
    for match in re.finditer(r"(\*\*.*?\*\*|`.*?`)", text):
        if match.start() > cursor:
            run = paragraph.add_run(text[cursor : match.start()])
            _set_run_font(run, size=size)
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            _set_run_font(run, size=size, bold=True, color=STYLE["ink"])
        else:
            run = paragraph.add_run(token[1:-1])
            _set_run_font(run, size=size, color=STYLE["muted"])
        cursor = match.end()
    if cursor < len(text):
        run = paragraph.add_run(text[cursor:])
        _set_run_font(run, size=size)


def _is_markdown_table_line(line: str) -> bool:
    """判断一行是否像 Markdown 表格。"""
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|")


def _split_table_row(line: str) -> list[str]:
    """把 Markdown 表格行拆成清理后的单元格。"""
    return [_clean_inline_markdown(cell.strip()) for cell in line.strip().strip("|").split("|")]


def _is_table_separator(cells: list[str]) -> bool:
    """判断单元格是否构成 Markdown 表头分隔行。"""
    return bool(cells) and all(cell and set(cell) <= {"-", ":", " "} for cell in cells)


def _parse_markdown_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    """解析一个连续 Markdown 表格块，并返回数据与下一个行号。"""
    raw_rows: list[tuple[int, list[str]]] = []
    index = start
    while index < len(lines) and _is_markdown_table_line(lines[index]):
        raw_rows.append((index + 1, _split_table_row(lines[index])))
        index += 1
    if len(raw_rows) < 2 or not _is_table_separator(raw_rows[1][1]):
        raise ValueError(f"第 {start + 1} 行表格缺少合法分隔行")
    expected_columns = len(raw_rows[0][1])
    rows = [raw_rows[0][1]]
    for line_number, cells in raw_rows[2:]:
        if len(cells) != expected_columns:
            raise ValueError(
                f"第 {line_number} 行表格列数为 {len(cells)}，预期 {expected_columns}"
            )
        rows.append(cells)
    return rows, index


def _set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)
    shading.set(qn("w:val"), "clear")


def _set_cell_margins(cell) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in STYLE["cell_margins_dxa"].items():
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _set_table_borders(table, *, color: str, size: int = 4) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = borders.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), str(size))
        node.set(qn("w:color"), color)


def _set_table_geometry(table, widths_dxa: list[int]) -> None:
    """让 tblW、tblInd、tblGrid 和每个 tcW 使用一致的 DXA 几何。"""
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths_dxa)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(STYLE["table_indent_dxa"]))
    tbl_ind.set(qn("w:type"), "dxa")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        grid_col = OxmlElement("w:gridCol")
        grid_col.set(qn("w:w"), str(width))
        grid.append(grid_col)

    for row in table.rows:
        for cell, width in zip(row.cells, widths_dxa):
            tc_w = cell._tc.get_or_add_tcPr().get_or_add_tcW()
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")


def _visual_length(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in {"W", "F", "A"} else 1 for char in text)


def _choose_column_widths(rows: list[list[str]]) -> list[int]:
    """按字段语义和内容长度分配列宽，并精确归一到版心宽度。"""
    headers = rows[0]
    minimums: list[int] = []
    weights: list[float] = []
    for index, header in enumerate(headers):
        longest = max(_visual_length(row[index]) for row in rows)
        if header == "代码":
            minimums.append(900)
            weights.append(1.0)
        elif header == "Sequoia":
            minimums.append(820)
            weights.append(1.3)
        elif header in COMPACT_HEADERS:
            minimums.append(650 if "等级" not in header else 850)
            weights.append(0.8 if longest <= 8 else 1.1)
        elif header in {"名称", "板块"}:
            minimums.append(850)
            weights.append(1.2)
        else:
            minimums.append(1100)
            weights.append(min(4.5, max(1.6, longest / 8)))

    total = STYLE["content_width_dxa"]
    minimum_total = sum(minimums)
    if minimum_total >= total:
        widths = [max(500, round(total * width / minimum_total)) for width in minimums]
    else:
        remaining = total - minimum_total
        weight_total = sum(weights)
        widths = [minimum + round(remaining * weight / weight_total) for minimum, weight in zip(minimums, weights)]
    widths[-1] += total - sum(widths)
    return widths


def _mark_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    marker = OxmlElement("w:tblHeader")
    marker.set(qn("w:val"), "true")
    tr_pr.append(marker)


def _prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    marker = OxmlElement("w:cantSplit")
    marker.set(qn("w:val"), "true")
    tr_pr.append(marker)


def _style_table_cell(cell, *, header: bool, stripe: bool, center: bool, font_size: float) -> None:
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if header:
        _set_cell_shading(cell, STYLE["navy"])
    elif stripe:
        _set_cell_shading(cell, STYLE["stripe_fill"])
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.05
    for run in paragraph.runs:
        _set_run_font(
            run,
            size=font_size,
            bold=header,
            color="FFFFFF" if header else STYLE["ink"],
        )


def _add_markdown_table(document, rows: list[list[str]]) -> None:
    """创建适合跨页阅读的专业数据表格。"""
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    font_size = 8.0 if len(rows[0]) >= 8 else 8.8
    for row_index, values in enumerate(rows):
        _prevent_row_split(table.rows[row_index])
        for column_index, value in enumerate(values):
            cell = table.cell(row_index, column_index)
            cell.text = value
            header_text = rows[0][column_index]
            center = header_text in COMPACT_HEADERS
            _style_table_cell(
                cell,
                header=row_index == 0,
                stripe=row_index > 0 and row_index % 2 == 0,
                center=center,
                font_size=font_size,
            )
    _mark_repeat_header(table.rows[0])
    _set_table_geometry(table, _choose_column_widths(rows))
    _set_table_borders(table, color=STYLE["border"], size=4)
    after = document.add_paragraph()
    after.paragraph_format.space_after = Pt(1)


def _add_metadata_table(document, rows: list[tuple[str, str]]) -> None:
    """把标题后的日期、类型和声明整理为紧凑元数据表。"""
    table = document.add_table(rows=len(rows), cols=2)
    for row_index, (label, value) in enumerate(rows):
        label_cell = table.cell(row_index, 0)
        value_cell = table.cell(row_index, 1)
        label_cell.text = label
        value_cell.text = value
        for cell in (label_cell, value_cell):
            _style_table_cell(cell, header=False, stripe=True, center=False, font_size=8.8)
        _set_run_font(label_cell.paragraphs[0].runs[0], size=8.8, bold=True, color=STYLE["navy"])
    _set_table_geometry(table, [1800, STYLE["content_width_dxa"] - 1800])
    _set_table_borders(table, color=STYLE["meta_fill"], size=3)


def _add_title_block(document, title: str) -> None:
    kicker = document.add_paragraph()
    kicker.paragraph_format.space_before = Pt(0)
    kicker.paragraph_format.space_after = Pt(3)
    _set_paragraph_border(kicker, side="top", color=STYLE["navy"], size=24, space=8)
    run = kicker.add_run("A-SHARE DAILY RESEARCH")
    _set_run_font(run, size=8.5, bold=True, color=STYLE["muted"])
    heading = document.add_paragraph(style="Heading 1")
    heading.paragraph_format.keep_with_next = True
    run = heading.add_run(_clean_inline_markdown(title))
    _set_run_font(run, size=STYLE["title_size"], bold=True, color=STYLE["navy"])


def _add_section_heading(document, text: str, *, level: int) -> None:
    paragraph = document.add_paragraph(style=f"Heading {level}")
    run = paragraph.add_run(_clean_inline_markdown(text))
    _set_run_font(
        run,
        size=STYLE["h2_size"] if level == 2 else STYLE["h3_size"],
        bold=True,
        color=STYLE["navy"],
    )
    if level == 2:
        _set_paragraph_border(paragraph, side="bottom", color=STYLE["border"], size=6, space=3)


def _add_risk_callout(document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.05)
    paragraph.paragraph_format.right_indent = Inches(0.05)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(6)
    p_pr = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), STYLE["risk_fill"])
    shading.set(qn("w:val"), "clear")
    p_pr.append(shading)
    _set_paragraph_border(paragraph, side="left", color=STYLE["risk"], size=18, space=6)
    run = paragraph.add_run(_clean_inline_markdown(text))
    _set_run_font(run, size=9.3, bold=True, color=STYLE["risk"])


def _add_stock_list(document, text: str) -> bool:
    """把很长的股票代码列表拆成多条项目符号。"""
    if "选股结果：" not in text or "," not in text:
        return False
    prefix, values = text.split("选股结果：", 1)
    paragraph = document.add_paragraph(style="List Bullet")
    _add_inline_runs(paragraph, f"{prefix}选股结果：".strip())
    for item in [part.strip() for part in values.split(",") if part.strip()]:
        paragraph = document.add_paragraph(style="List Bullet 2")
        _add_inline_runs(paragraph, item)
    return True


def convert_md_to_docx(input_md: Path, output_docx: Path) -> None:
    """读取 Markdown 并输出采用 A 方案的专业 Word 日报。"""
    document = Document()
    _configure_styles(document)
    for section in document.sections:
        _configure_section(section)
        _configure_header_footer(section)

    lines = input_md.read_text(encoding="utf-8").splitlines()
    index = 0
    lead_metadata: list[tuple[str, str]] = []
    lead_open = False
    content_blocks = 0

    while index < len(lines):
        line = lines[index].rstrip()
        if not line.strip():
            index += 1
            continue
        if line.startswith("# "):
            _add_title_block(document, line[2:].strip())
            lead_open = True
            content_blocks += 1
            index += 1
            continue
        if lead_open and line.startswith("- ") and "：" in line:
            label, value = _clean_inline_markdown(line[2:].strip()).split("：", 1)
            lead_metadata.append((label, value))
            index += 1
            continue
        if lead_open:
            if lead_metadata:
                _add_metadata_table(document, lead_metadata)
                content_blocks += 1
            lead_metadata = []
            lead_open = False
        if _is_markdown_table_line(line):
            rows, index = _parse_markdown_table(lines, index)
            _add_markdown_table(document, rows)
            content_blocks += 1
            continue
        if line.startswith("## "):
            _add_section_heading(document, line[3:].strip(), level=2)
        elif line.startswith("### "):
            _add_section_heading(document, line[4:].strip(), level=3)
        elif line.lstrip().startswith("- "):
            text = line.lstrip()[2:].strip()
            normalized = _clean_inline_markdown(text).lower()
            if "risk_off" in normalized or normalized.startswith("检查提示："):
                _add_risk_callout(document, text)
            elif not _add_stock_list(document, text):
                paragraph = document.add_paragraph(
                    style="List Bullet 2" if line.startswith("  ") else "List Bullet"
                )
                _add_inline_runs(paragraph, text)
        else:
            text = line.strip()
            if not _add_stock_list(document, text):
                paragraph = document.add_paragraph()
                _add_inline_runs(paragraph, text)
        content_blocks += 1
        index += 1

    if lead_metadata:
        _add_metadata_table(document, lead_metadata)
        content_blocks += 1
    if content_blocks == 0:
        raise ValueError("输入 Markdown 没有可转换的正文内容")

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_docx)
    if not output_docx.exists() or output_docx.stat().st_size == 0:
        raise OSError(f"Word 文件保存失败：{output_docx}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="将 Markdown 日报转换为专业 Word docx")
    parser.add_argument("input_md", help="输入 Markdown 文件路径")
    parser.add_argument("output_docx", help="输出 docx 文件路径")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_md = Path(args.input_md).resolve()
    output_docx = Path(args.output_docx).resolve()
    if not input_md.exists():
        print(f"输入 Markdown 文件不存在：{input_md}", file=sys.stderr)
        return 1
    try:
        convert_md_to_docx(input_md, output_docx)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Word 生成失败：{exc}", file=sys.stderr)
        return 1
    print(f"Word 文件已生成：{output_docx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
