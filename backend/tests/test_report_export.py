import io
import uuid
from datetime import UTC, datetime

from app.report import download_filename, render_download
from app.report_export import export_docx, export_pdf, parse_blocks
from docx import Document
from pypdf import PdfReader

BODY = """# Heat pumps

Intro with a [link](https://example.com/a) and **bold** words.

## Costs

- First cost: café “quoted”
- Second cost

1. Step one
2. Step two

Последний абзац. Ελληνικά.
"""


def _report(body: str = BODY, name: str = "Heat pumps: a “review”"):
    return (
        uuid.uuid4(),
        uuid.uuid4(),
        None,
        uuid.uuid4(),
        name,
        "Which is better?",
        body,
        "It stopped after 3 rounds.",
        "ready",
        "text/markdown",
        0,
        datetime.now(UTC),
        None,
    )


SOURCES = [
    (1, "page", "A page", "https://example.com/a", "a fact", None),
    (2, "file", "notes.md", None, "background", None),
]


def test_filename_takes_an_extension():
    assert download_filename("Heat pumps: a review") == "heat-pumps-a-review.md"
    assert download_filename("Heat pumps", "pdf") == "heat-pumps.pdf"
    assert download_filename("???", "docx") == "report.docx"


def test_blocks_read_headings_lists_links_and_bold():
    blocks = parse_blocks(BODY)

    kinds = [block.kind for block in blocks]
    assert kinds == [
        "heading", "paragraph", "heading", "bullet", "bullet", "number", "number", "paragraph"
    ]  # fmt: skip
    assert blocks[0].level == 1 and blocks[2].level == 2
    runs = blocks[1].runs
    assert [r.text for r in runs] == ["Intro with a ", "link", " and ", "bold", " words."]
    assert runs[1].url == "https://example.com/a"
    assert runs[3].bold and not runs[0].bold
    assert blocks[3].runs[0].text == "First cost: café “quoted”"


def test_unknown_markup_is_kept_as_text():
    blocks = parse_blocks("A `code` and [broken](link and *star*")

    assert "".join(r.text for r in blocks[0].runs) == "A `code` and [broken](link and *star*"


def test_docx_holds_every_part_of_the_report():
    data = export_docx(_report(), SOURCES)

    document = Document(io.BytesIO(data))
    texts = [p.text for p in document.paragraphs]
    joined = "\n".join(texts)
    assert texts[0] == "Heat pumps: a “review”"
    assert "Question: Which is better?" in joined
    assert "1. Step one" in joined
    assert "First cost: café “quoted”" in joined
    assert "Последний абзац. Ελληνικά." in joined
    assert "It stopped after 3 rounds." in joined
    assert "A page" in joined and "notes.md" in joined and "Used for: a fact" in joined
    styles = {p.style.name for p in document.paragraphs}
    assert {"Title", "Heading 1", "Heading 2", "List Bullet"} <= styles
    targets = [rel.target_ref for rel in document.part.rels.values() if rel.is_external]
    assert "https://example.com/a" in targets


def test_pdf_holds_the_text_and_keeps_accents_and_curly_quotes():
    data = export_pdf(_report(), SOURCES)

    assert data.startswith(b"%PDF")
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    for expected in ("Heat pumps", "Which is better?", "café", "“quoted”", "Step one",
                     "Последний", "Ελληνικά", "A page", "Used for: a fact",
                     "It stopped after 3 rounds."):  # fmt: skip
        assert expected in text


def test_pdf_writes_a_question_mark_where_the_font_has_no_glyph():
    data = export_pdf(_report(body="Chinese 你好 and emoji \U0001fae0 end."), SOURCES)

    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    assert "Chinese ?? and emoji ? end." in text


def test_a_long_report_makes_many_pages_and_does_not_fail():
    body = "\n\n".join(f"## Part {n}\n\n" + ("A sentence about heat. " * 60) for n in range(80))

    data = export_pdf(_report(body=body), SOURCES)

    assert len(PdfReader(io.BytesIO(data)).pages) > 30
    assert len(export_docx(_report(body=body), SOURCES)) > 1000


def test_a_very_long_word_does_not_crash():
    export_pdf(_report(body="x" * 5000 + " https://example.com/" + "a" * 3000), SOURCES)


def test_the_markdown_download_is_unchanged():
    assert render_download(_report(), SOURCES).startswith("# Heat pumps: a “review”\n")
