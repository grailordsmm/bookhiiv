"""Synthetic pagination evidence for both Word adapters."""

import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree as ET

from backend.epub import convert
from backend.model import Book
from backend.word import extract
from backend.word_layout import typography
from backend.word_structure import prepare


def paginated(folder):
    doc = Document()
    doc.core_properties.author = ""
    doc.add_paragraph("THE TIDE CLOCK").runs[0].font.size = Pt(24)
    doc.add_paragraph("Emily Carter")
    doc.add_page_break()
    doc.add_paragraph("© 2026 Emily Carter.")
    doc.add_paragraph("All rights reserved.")
    p = doc.add_paragraph("For Alice")
    p.paragraph_format.page_break_before = True
    p.alignment = 1
    doc.sections[0].different_first_page_header_footer = True
    doc.sections[0].header.paragraphs[0].text = "The Tide Clock"
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " PAGE ")
    doc.sections[0].footer.paragraphs[0]._p.append(field)
    for index, fmt in enumerate(("lowerRoman", "decimal")):
        section = doc.add_section(WD_SECTION.NEW_PAGE) if index else doc.sections[0]
        num = section._sectPr.find(qn("w:pgNumType"))
        if num is None:
            num = OxmlElement("w:pgNumType")
        num.set(qn("w:fmt"), fmt)
        num.set(qn("w:start"), "1")
        section._sectPr.append(num)
    doc.add_paragraph("The sea at dusk")
    for line in (
        "The tide was already coming in.",
        "Another wave broke against the wall.",
    ):
        p = doc.add_paragraph(line)
        p.runs[0].font.size = Pt(11)
        p.runs[0].font.name = "Georgia"
    p.runs[0]._r.insert(1, OxmlElement("w:lastRenderedPageBreak"))
    doc.add_page_break()
    doc.add_paragraph("The wind continued to blow all morning.")
    doc.add_page_break()
    doc.add_paragraph("Epilogue")
    doc.add_paragraph("It was over.")
    path = folder / "pages.docx"
    doc.save(path)
    return path


def test_layout(tmp_path):
    src = paginated(tmp_path)
    book = extract(src, language="en")
    assert Book.model_validate_json(book.model_dump_json()) == book
    layout = book.source.wordLayout
    assert [s.numbering for s in layout.sections] == ["lowerRoman", "decimal"]
    assert layout.sections[0].firstPageDifferent
    assert (layout.pageFields, layout.headers, layout.footers) == (1, 1, 1)
    assert (layout.manualBreaks, layout.breakBefore, layout.renderedBreaks) == (3, 1, 1)
    stats = typography(book)
    assert (stats["fontFamily"], stats["sizePt"]) == ("Georgia", 11)
    result, roles = prepare(book)
    assert [n.label for n in result.toc] == [
        "THE TIDE CLOCK",
        "Copyright",
        "Dedication",
        "The sea at dusk",
        "Epilogue",
    ]
    assert [d["position"]["region"] for d in roles] == [1, 1, 2, 2, 3, 4, 6]
    assert len(result.sections[3].blocks) == 4
    assert result.sections[3].blocks[2].wordPosition.renderedBefore
    assert result.sections[3].blocks[0].wordPosition.boundary == "section"
    assert len(book.sections) == 1


def test_manual_and_continuous(tmp_path):
    doc = Document()
    r = doc.add_paragraph().add_run("Before.")
    r.bold = True
    r.add_break(WD_BREAK.PAGE)
    r.add_text("After.")
    doc.add_section(WD_SECTION.CONTINUOUS)
    doc.add_paragraph("Another paragraph.")
    doc.add_paragraph()
    doc.add_paragraph()
    doc.add_paragraph("Still prose.")
    path = tmp_path / "inline.docx"
    doc.save(path)
    b = extract(path, language="en")
    blocks = list(b.blocks())
    assert [x.runs[0].text for x in blocks[:3]] == [
        "Before.",
        "After.",
        "Another paragraph.",
    ]
    assert all("bold" in x.runs[0].marks for x in blocks[:2])
    assert [x.wordPosition.region for x in blocks[:3]] == [1, 2, 2]
    assert blocks[2].wordPosition.section == 2
    assert blocks[-1].wordPosition.blanksBefore == 2
    assert len(prepare(b)[0].sections) == 1


@pytest.mark.parametrize("fmt", ["docx", "doc"])
def test_paginated_export(tmp_path, fmt):
    path = paginated(tmp_path)
    if fmt == "doc":
        if not Path(".tools/poi").exists():
            pytest.skip("POI required")
        path = Path("tests/fixtures/paginated.doc")
    book = extract(path, language="en")
    assert [s.numbering for s in book.source.wordLayout.sections] == [
        "lowerRoman",
        "decimal",
    ]
    assert book.source.wordLayout.sections[1].restart == 1
    result, _ = prepare(book)
    assert [n.label for n in result.toc] == [
        "THE TIDE CLOCK",
        "Copyright",
        "Dedication",
        "The sea at dusk",
        "Epilogue",
    ]
    if not os.getenv("EPUBCHECK_JAR"):
        pytest.skip("EPUBCheck required")
    target = tmp_path / "book.epub"
    report = convert(book, "classic", target)
    assert report["epubcheck"] == "passed"
    with ZipFile(target) as z:
        assert (
            len(ET.fromstring(z.read("EPUB/content.opf")).findall(".//{*}itemref")) == 5
        )
        for name, kind in (
            ("title-page", "titlepage"),
            ("copyright", "copyright-page"),
            ("dedication", "dedication"),
        ):
            body = ET.fromstring(z.read(f"EPUB/{name}.xhtml")).find("{*}body")
            assert body.get("{http://www.idpf.org/2007/ops}type") == kind
    direct = tmp_path / "direct.epub"
    # Preserve uses the metadata confirmed in Configure without inferring roles.
    book.metadata.title = "THE TIDE CLOCK"
    book.metadata.author = "Emily Carter"
    assert convert(book, "preserve", direct)["epubcheck"] == "passed"
    with ZipFile(direct) as z:
        assert b"word-break" in z.read("EPUB/style.css")
        pages = [n for n in z.namelist() if n.endswith(".xhtml") and "nav" not in n]
        assert len(pages) == 1
        assert z.read(pages[0]).count(b"word-break") == 5


def test_inherited_breaks_and_legal_prose(tmp_path):
    doc = Document()
    doc.core_properties.author = ""
    style = doc.styles.add_style("New leaf", 1)
    style.paragraph_format.page_break_before = True
    doc.add_paragraph("Winter Light")
    doc.add_page_break()
    doc.add_paragraph("© 2026 Maya Reed", style)
    doc.add_paragraph("This is a work of fiction.")
    doc.add_paragraph("For my mother.", style)
    doc.add_paragraph("The garden", style)
    p = doc.add_paragraph("The roses ", style)
    p.paragraph_format.page_break_before = False
    p.add_run()._r.append(OxmlElement("w:lastRenderedPageBreak"))
    p.add_run("had faded away.")
    path = tmp_path / "style.docx"
    doc.save(path)
    book = extract(path, language="en")
    result, decisions = prepare(book)
    assert [n.label for n in result.toc] == [
        "Winter Light",
        "Copyright",
        "Dedication",
        "The garden",
    ]
    assert [d["position"]["region"] for d in decisions] == [1, 2, 2, 3, 4]
    last = result.sections[-1].blocks[-1]
    assert not last.wordPosition.renderedBefore
    assert "".join(r.text for r in last.runs) == "The roses had faded away."
    assert book.source.wordLayout.renderedBreaks == 1
    assert book.source.wordLayout.breakBefore == 3


def test_complex_margin_is_left_out(tmp_path):
    doc = Document()
    doc.add_paragraph("Some prose.")
    doc.sections[0].header.add_table(1, 1, Pt(300))
    path = tmp_path / "table.docx"
    doc.save(path)
    book = extract(path, language="en")
    assert [r.text for b in book.blocks() for r in b.runs] == ["Some prose."]
    assert "print_margins" in {w.code for w in book.warnings}


def test_vertical_title_page(tmp_path):
    doc = Document()
    doc.add_paragraph("beneath the moon")
    align = OxmlElement("w:vAlign")
    align.set(qn("w:val"), "center")
    doc.sections[0]._sectPr.append(align)
    doc.add_section(WD_SECTION.NEW_PAGE)
    doc.add_paragraph("The waves were already breaking on the shore.")
    path = tmp_path / "centered.docx"
    doc.save(path)
    book = extract(path, language="en")
    structured, roles = prepare(book)
    assert structured.metadata.title == "beneath the moon"
    assert [d["role"] for d in roles] == ["book-title"]
