"""A report as a PDF or a Word file, built from the same data as the Markdown download."""

import io
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph
from fontTools.ttLib import TTFont
from fpdf import FPDF

from app.report import ReportRow
from app.report_source import SourceRow

_FONTS = Path(__file__).resolve().parent / "fonts"
_INLINE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)|\*\*([^*\n]+)\*\*")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^(\s*)(\d{1,4})[.)]\s+(.*)$")
_STOPPED = "How this research stopped"
_LINK_COLOR = (0x1A, 0x55, 0xB0)


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    url: str | None = None


@dataclass
class Block:
    # title, heading, paragraph, bullet, number
    kind: str
    runs: list[Run] = field(default_factory=list)
    level: int = 0
    number: int = 0


def _runs(text: str) -> list[Run]:
    """Links and bold words. Anything else, including markup not understood, stays as text."""
    runs: list[Run] = []
    last = 0
    for match in _INLINE.finditer(text):
        if match.start() > last:
            runs.append(Run(text[last : match.start()]))
        if match.group(1) is not None:
            runs.append(Run(match.group(1), url=match.group(2)))
        else:
            runs.append(Run(match.group(3), bold=True))
        last = match.end()
    if last < len(text) or not runs:
        runs.append(Run(text[last:]))
    return runs


def parse_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    paragraph: list[str] = []
    # The block a continuation line may extend: a list item, then a plain paragraph.
    item: Block | None = None
    item_text = ""

    def finish_paragraph() -> None:
        if paragraph:
            blocks.append(Block("paragraph", _runs(" ".join(paragraph))))
            paragraph.clear()

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.expandtabs(4).rstrip()
        if line.strip() == "":
            finish_paragraph()
            item = None
            continue
        heading = _HEADING.match(line)
        bullet = _BULLET.match(line)
        number = _NUMBER.match(line)
        if heading:
            finish_paragraph()
            item = None
            blocks.append(Block("heading", _runs(heading.group(2)), level=len(heading.group(1))))
        elif bullet or number:
            finish_paragraph()
            if bullet:
                item_text = bullet.group(2)
                item = Block("bullet", level=len(bullet.group(1)) // 2)
            else:
                assert number is not None
                item_text = number.group(3)
                item = Block("number", level=len(number.group(1)) // 2, number=int(number.group(2)))
            item.runs = _runs(item_text)
            blocks.append(item)
        elif item is not None and raw[:1] in (" ", "\t"):
            item_text += " " + line.strip()
            item.runs = _runs(item_text)
        else:
            item = None
            paragraph.append(line.strip())
    finish_paragraph()
    return blocks


def build_blocks(report: ReportRow, sources: Sequence[SourceRow]) -> list[Block]:
    blocks = [
        Block("title", [Run(report[4])]),
        Block("paragraph", [Run(f"Question: {report[5]}")]),
        *parse_blocks(report[6]),
        Block("heading", [Run(_STOPPED)], level=2),
        *parse_blocks(report[7]),
        Block("heading", [Run("Sources")], level=2),
    ]
    for position, _kind, title, url, used_for, _file_id in sources:
        runs = [Run(title)]
        if url:
            runs += [Run("\n"), Run(url, url=url)]
        runs.append(Run(f"\nUsed for: {used_for}"))
        blocks.append(Block("number", runs, number=position))
    return blocks


# --- Word -------------------------------------------------------------------------------------


def _add_hyperlink(paragraph: Paragraph, text: str, url: str, bold: bool) -> None:
    relation = paragraph.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relation)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), f"{_LINK_COLOR[0]:02X}{_LINK_COLOR[1]:02X}{_LINK_COLOR[2]:02X}")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    props.append(color)
    props.append(underline)
    if bold:
        props.append(OxmlElement("w:b"))
    run.append(props)
    content = OxmlElement("w:t")
    content.set(qn("xml:space"), "preserve")
    content.text = text
    run.append(content)
    link.append(run)
    paragraph._p.append(link)


def _xml_safe(text: str) -> str:
    # Control characters are not allowed in a Word file.
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc")


def render_docx(blocks: Sequence[Block]) -> bytes:
    document = Document()
    document.styles["Normal"].font.name = "Calibri"
    document.styles["Normal"].font.size = Pt(11)
    for block in blocks:
        if block.kind == "title":
            paragraph = document.add_heading("", 0)
        elif block.kind == "heading":
            paragraph = document.add_heading("", min(block.level, 4))
        elif block.kind == "bullet":
            style = "List Bullet" if block.level == 0 else "List Bullet 2"
            paragraph = document.add_paragraph(style=style)
        elif block.kind == "number":
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Pt(24 + 18 * block.level)
            paragraph.paragraph_format.first_line_indent = Pt(-18)
            paragraph.add_run(f"{block.number}. ")
        else:
            paragraph = document.add_paragraph()
        for run in block.runs:
            text = _xml_safe(run.text)
            if run.url:
                _add_hyperlink(paragraph, text, run.url, run.bold)
            else:
                added = paragraph.add_run(text)
                added.bold = True if run.bold else None
                if block.kind in ("title", "heading"):
                    added.font.color.rgb = RGBColor(0, 0, 0)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# --- PDF --------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _drawable() -> frozenset[int]:
    font = TTFont(str(_FONTS / "DejaVuSans.ttf"))
    return frozenset(font.getBestCmap())


def _pdf_text(text: str) -> str:
    """The text with each character the font cannot draw written as a question mark."""
    drawable = _drawable()
    out: list[str] = []
    for char in text.expandtabs(4):
        if char == "\n" or ord(char) in drawable:
            out.append(char)
        elif unicodedata.category(char) not in ("Cf", "Cc", "Mn", "Me"):
            out.append("?")
    return "".join(out)


_PDF_SIZES = {0: 20, 1: 17, 2: 14, 3: 12}
_BODY = 11
_LINE = 6


def _break_long_words(text: str, limit: int = 60) -> str:
    # A word wider than the page has no place to wrap, so it is cut into pieces.
    def cut(match: re.Match[str]) -> str:
        word = match.group(0)
        return " ".join(word[i : i + limit] for i in range(0, len(word), limit))

    return re.sub(rf"\S{{{limit},}}", cut, text)


def render_pdf(blocks: Sequence[Block]) -> bytes:
    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(_FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(_FONTS / "DejaVuSans-Bold.ttf"))
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()
    base_margin = pdf.l_margin
    for block in blocks:
        heading = block.kind in ("title", "heading")
        size = _PDF_SIZES.get(0 if block.kind == "title" else min(block.level, 3), _BODY)
        height = size * 0.55 if heading else _LINE
        if heading:
            pdf.ln(3)
        indent = 0.0 if heading or block.kind == "paragraph" else 6.0 + 5.0 * block.level
        pdf.set_left_margin(base_margin + indent)
        pdf.set_x(base_margin + indent)
        if block.kind == "bullet":
            pdf.set_font("DejaVu", "", _BODY)
            pdf.set_x(base_margin + indent - 4)
            pdf.write(height, "• ")
        elif block.kind == "number":
            pdf.set_font("DejaVu", "", _BODY)
            label = f"{block.number}. "
            pdf.set_x(base_margin + indent - 6)
            pdf.write(height, label)
        for run in block.runs:
            bold = heading or run.bold
            pdf.set_font("DejaVu", "B" if bold else "", size if heading else _BODY)
            text = _break_long_words(_pdf_text(run.text))
            if run.url:
                pdf.set_text_color(*_LINK_COLOR)
                pdf.write(height, text, link=run.url)
                pdf.set_text_color(0, 0, 0)
            else:
                pdf.write(height, text)
        pdf.ln(height + (1 if heading else 2.5))
        pdf.set_left_margin(base_margin)
        pdf.set_x(base_margin)
    return bytes(pdf.output())


def export_docx(report: ReportRow, sources: Sequence[SourceRow]) -> bytes:
    return render_docx(build_blocks(report, sources))


def export_pdf(report: ReportRow, sources: Sequence[SourceRow]) -> bytes:
    return render_pdf(build_blocks(report, sources))
