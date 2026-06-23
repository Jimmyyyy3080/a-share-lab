"""把 Markdown 报告转换为 Word docx。

本脚本只实现日报所需的轻量 Markdown 支持：
- 一级标题：# 标题
- 二级标题：## 标题
- 三级标题：### 标题
- 无序列表：- 条目
- 普通段落

不依赖 pandoc，使用 python-docx。缺少依赖时会打印安装命令。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _import_docx():
    """延迟导入 python-docx，便于缺依赖时输出中文提示。"""
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Pt, RGBColor
        from docx.enum.text import WD_PARAGRAPH_ALIGNMENT

        return Document, qn, Pt, RGBColor, WD_PARAGRAPH_ALIGNMENT
    except ImportError as exc:
        print("缺少依赖 python-docx，无法生成 Word 文件。", file=sys.stderr)
        print("请先运行：python -m pip install python-docx", file=sys.stderr)
        raise SystemExit(2) from exc


def _set_chinese_font(document, qn, Pt, RGBColor) -> None:
    """设置基础中文字体，避免 Word 中中文显示为默认西文字体。"""
    styles = document.styles
    normal = styles["Normal"]
    normal.font.name = "Songti SC"
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    for style_name, size, color in [
        ("Heading 1", 22, RGBColor(31, 78, 121)),
        ("Heading 2", 16, RGBColor(54, 96, 146)),
        ("Heading 3", 13, RGBColor(79, 129, 189)),
    ]:
        style = styles[style_name]
        style.font.name = "Songti SC"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(6)

    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_after = Pt(4)


def _clean_inline_markdown(text: str) -> str:
    """做少量行内 Markdown 清理，保持 Word 中文字干净。"""
    return text.replace("**", "").replace("`", "")


def _is_markdown_table_line(line: str) -> bool:
    """判断一行是否像 Markdown 表格。"""
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|")


def _table_line_to_text(line: str) -> str:
    """把 Markdown 表格行转成普通可读文本。"""
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    if all(set(cell) <= {"-", ":", " "} for cell in cells):
        return ""
    return " | ".join(cells)


def _add_stock_list(document, text: str) -> bool:
    """把很长的股票代码列表拆成多条项目符号。"""
    if "选股结果：" not in text or "," not in text:
        return False

    prefix, values = text.split("选股结果：", 1)
    document.add_paragraph(_clean_inline_markdown(f"{prefix}选股结果：".strip()), style="List Bullet")
    for item in [part.strip() for part in values.split(",") if part.strip()]:
        document.add_paragraph(_clean_inline_markdown(item), style="List Bullet")
    return True


def convert_md_to_docx(input_md: Path, output_docx: Path) -> None:
    """读取 Markdown 并输出 docx。"""
    Document, qn, Pt, RGBColor, WD_PARAGRAPH_ALIGNMENT = _import_docx()
    document = Document()
    _set_chinese_font(document, qn, Pt, RGBColor)

    # 设置页面边距，让 Telegram 下载后的 Word 在手机上更容易阅读。
    for section in document.sections:
        section.top_margin = Pt(54)
        section.bottom_margin = Pt(54)
        section.left_margin = Pt(54)
        section.right_margin = Pt(54)

    content = input_md.read_text(encoding="utf-8")
    for raw_line in content.splitlines():
        line = raw_line.rstrip()

        # 空行在 Word 中用短间距段落表达，避免内容挤在一起。
        if not line:
            document.add_paragraph("")
            continue

        if line.startswith("# "):
            paragraph = document.add_heading(_clean_inline_markdown(line[2:].strip()), level=1)
            paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
        elif line.startswith("## "):
            document.add_heading(_clean_inline_markdown(line[3:].strip()), level=2)
        elif line.startswith("### "):
            document.add_heading(_clean_inline_markdown(line[4:].strip()), level=3)
        elif line.startswith("- "):
            text = line[2:].strip()
            if not _add_stock_list(document, text):
                document.add_paragraph(_clean_inline_markdown(text), style="List Bullet")
        elif _is_markdown_table_line(line):
            text = _table_line_to_text(line)
            if text:
                document.add_paragraph(_clean_inline_markdown(text), style="List Bullet")
        else:
            text = line.strip()
            if not _add_stock_list(document, text):
                document.add_paragraph(_clean_inline_markdown(text))

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_docx)


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="将 Markdown 报告转换为 Word docx")
    parser.add_argument("input_md", help="输入 Markdown 文件路径")
    parser.add_argument("output_docx", help="输出 docx 文件路径")
    return parser.parse_args()


def main() -> int:
    """命令行入口。"""
    args = parse_args()
    input_md = Path(args.input_md).resolve()
    output_docx = Path(args.output_docx).resolve()
    if not input_md.exists():
        print(f"输入 Markdown 文件不存在：{input_md}", file=sys.stderr)
        return 1
    convert_md_to_docx(input_md, output_docx)
    print(f"Word 文件已生成：{output_docx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
