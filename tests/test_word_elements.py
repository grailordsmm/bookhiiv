"""End-to-end Word role inventory, ordered text, navigation and preset checks."""

import os
import re
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree as ET

from backend.epub import convert
from backend.word import extract
from backend.word_structure import prepare

FRONT = [
    "half-title",
    "book-title",
    "subtitle",
    "author-name",
    "publisher",
    "copyright",
    "isbn",
    "dedication",
    "epigraph",
    "contents-title",
    "foreword",
    "preface",
    "introduction",
    "prologue",
]
BODY = [
    "part-number",
    "part-title",
    "chapter-number",
    "chapter-title",
    "chapter-subtitle",
    "section-title",
    "subheading",
    "opening-paragraph",
    "body-paragraph",
    "quote",
    "dialogue",
    "scene-break",
    "verse",
    "caption",
    "list",
    "table",
    "footnotes",
]
BACK = [
    "epilogue",
    "afterword",
    "acknowledgments",
    "about-the-author",
    "other-books",
    "appendix",
    "glossary",
    "references",
    "bibliography",
    "endnotes",
    "index",
    "author-contact",
]
EXPECTED = set(FRONT + BODY + BACK)


def manuscript(folder):
    d = Document()
    d.core_properties.author = ""

    def page(*lines):
        d.add_page_break()
        for line in lines:
            d.add_paragraph(line)

    d.add_paragraph("The Amber Coast")
    page("The Amber Coast", "A Novel", "Emily Carter", "Beacon Press")
    page("© 2026 Emily Carter.", "ISBN 9780306406157")
    page("For my mother.")
    page("“The sea remembers.”", "— A. Reader")
    page("Contents", "Foreword .... iii", "Chapter 1\t12", "Index .... 85")
    for label in ("Foreword", "Preface", "Introduction", "Prologue"):
        page(label, "This is the introductory text.")
    page("Part One", "Winter")
    page("Chapter 1", "The Crossing")
    d.add_paragraph("A night at sea").runs[0].italic = True
    d.add_paragraph("It was already late when we left.")
    d.add_paragraph("Waves struck the hull.")
    d.add_paragraph("THE HORIZON").runs[0].bold = True
    d.add_paragraph("We could see a light ahead.")
    d.add_paragraph("A closer look").runs[0].bold = True
    d.add_paragraph("The light was slowly getting brighter.")
    p = d.add_paragraph("We have only begun to learn the ways of the sea.")
    p.paragraph_format.first_line_indent = Pt(30)
    p.runs[0].italic = True
    d.add_paragraph("“Look ahead,” she said.")
    d.add_paragraph("* * *")
    d.add_paragraph("Winter rain\nOn the shore\nNothing more")
    d.add_paragraph("Figure 1. The harbor")
    d.add_paragraph("The harbor", style="List Bullet")
    d.add_table(1, 1).cell(0, 0).text = "Port"
    ref = d.add_paragraph("The journal confirmed the date.")
    for label in (
        "Epilogue",
        "Afterword",
        "Acknowledgments",
        "About the Author",
        "Other Books",
        "Appendix",
        "Glossary",
        "References",
        "Bibliography",
        "Endnotes",
        "Index",
        "Author Contact",
    ):
        page(label, "Here is the supporting text.")
    for kind in ("footnote", "endnote"):
        n = OxmlElement("w:" + kind + "Reference")
        n.set(qn("w:id"), "1")
        ref.add_run()._r.append(n)
    path = folder / "source.docx"
    d.save(path)
    with ZipFile(path) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    with ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
        for kind in ("footnote", "endnote"):
            z.writestr(
                f"word/{kind}s.xml",
                f'<w:{kind}s xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:{kind} w:id="1"><w:p><w:r><w:{kind}Ref/><w:t>A {kind}.</w:t></w:r></w:p></w:{kind}></w:{kind}s>',
            )
    return extract(path, language="en")


def test_inventory(tmp_path):
    original = manuscript(tmp_path)
    snapshot = original.model_dump_json()
    result, decisions = prepare(original)
    roles = {b.wordRole for b in result.blocks()}
    assert not EXPECTED - roles, EXPECTED - roles
    assert result.metadata.author == "Emily Carter"
    assert original.model_dump_json() == snapshot
    assert [b.runs for b in original.blocks()] == [b.runs for b in result.blocks()]
    nav = [n.label for n in result.toc]
    assert "Part One — Winter" in nav
    assert "Chapter 1 — The Crossing" in nav
    assert not any("...." in label or "\t" in label for label in nav)
    assert sum(d["role"] == "toc-entry" for d in decisions) == 3
    assert nav.count("The Amber Coast") == 1
    assert len(FRONT) + len(BODY) - 1 + len(BACK) == 42


@pytest.mark.parametrize("mode", ["classic", "modern", "elegant"])
def test_all_preset_classes(mode, tmp_path):
    book = manuscript(tmp_path)
    css = Path(f"backend/templates/{mode}/word.css").read_text()
    for role in EXPECTED:
        assert "." + role + " {" in css
    if not os.getenv("EPUBCHECK_JAR"):
        pytest.skip("EPUBCheck required")
    target = tmp_path / "result.epub"
    report = convert(book, mode, target)
    assert report["epubcheck"] == "passed"
    assert EXPECTED <= report["elementCounts"].keys()
    with ZipFile(target) as z:
        rules = z.read("EPUB/style.css").decode()
        assert all(re.search(rf"\.{role}\b", rules) for role in EXPECTED)
        classes = set()
        for name in z.namelist():
            if name.endswith(".xhtml") and name != "EPUB/nav.xhtml":
                for el in ET.fromstring(z.read(name)).iter():
                    classes.update(el.get("class", "").split())
        assert EXPECTED <= classes
        if os.getenv("CHROMIUM_PATH"):
            from playwright.sync_api import sync_playwright

            for filename in ("style.css", "chapter-1.xhtml"):
                (tmp_path / filename).write_bytes(z.read("EPUB/" + filename))
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=os.environ["CHROMIUM_PATH"]
                )
                page = browser.new_page(viewport={"width": 390, "height": 720})
                page.goto((tmp_path / "chapter-1.xhtml").as_uri())

                def size(role, prop="fontSize"):
                    return page.locator("." + role).first.evaluate(
                        "(el,prop)=>parseFloat(getComputedStyle(el)[prop])", prop
                    )

                i = ("classic", "modern", "elegant").index(mode)
                assert size("chapter-title") == pytest.approx(16 * (1.8, 1.8, 2)[i])
                assert size("chapter-subtitle") == pytest.approx(
                    16 * (1.15, 1.1, 1.2)[i]
                )
                assert size("caption") == pytest.approx(16 * (0.9, 0.9, 0.95)[i])
                assert size("opening-paragraph", "textIndent") == 0
                assert size("body-paragraph", "textIndent") == pytest.approx(
                    16 * (1.2, 0, 1.2)[i]
                )
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                browser.close()


def test_saved_toc(tmp_path):
    d = Document()
    d.add_paragraph("Contents")
    p = d.add_paragraph()

    def marker(kind):
        node = OxmlElement("w:fldChar")
        node.set(qn("w:fldCharType"), kind)
        p.add_run()._r.append(node)

    marker("begin")
    code = OxmlElement("w:instrText")
    code.text = " TOC "
    p.add_run()._r.append(code)
    marker("separate")
    p.add_run("Chapter 1")
    p = d.add_paragraph("Chapter 2")
    marker("end")
    d.add_page_break()
    d.add_heading("Chapter 1", 1)
    d.add_paragraph("A door opened.")
    d.add_heading("Chapter 2", 1)
    d.add_paragraph("The door closed.")
    path = tmp_path / "toc.docx"
    d.save(path)
    book = extract(path, language="en", title="Tides", author="Sam")
    assert any(w.code == "saved_toc" for w in book.warnings)
    result, decisions = prepare(book)
    assert [x.label for x in result.toc] == ["Contents", "Chapter 1", "Chapter 2"]
    assert [x["role"] for x in decisions[:3]] == [
        "contents-title",
        "toc-entry",
        "toc-entry",
    ]
    code.text = " DATE "
    d.save(path)
    dated = extract(path, language="en")
    assert [b.runs[0].text for b in dated.blocks()][1:3] == ["Chapter 1", "Chapter 2"]
    assert not any(w.code == "saved_toc" for w in dated.warnings)


def test_plain_text_patterns(tmp_path):
    doc = Document()
    for line in ("Contents", "Chapter 1", "Endnotes"):
        doc.add_paragraph(line)
    doc.add_page_break()
    for line in (
        "Chapter 1",
        "The bell rang.[1]",
        "• Red",
        "• Blue",
        "Time\tPlace\tDate",
        "Dawn\tPort\tMonday",
        "[1] The ship log.",
        "Endnotes",
        "[1] Second edition.",
        "Contact the author at author@example.org",
    ):
        doc.add_paragraph(line)
    path = tmp_path / "plain.docx"
    doc.save(path)
    result, _ = prepare(extract(path, language="en"))
    assert [b.wordRole for b in result.blocks()] == [
        "contents-title",
        "toc-entry",
        "toc-entry",
        "chapter-title",
        "opening-paragraph",
        "list",
        "list",
        "table",
        "table",
        "footnotes",
        "endnotes",
        "endnotes",
        "author-contact",
    ]
    assert [n.label for n in result.toc] == ["Contents", "Chapter 1", "Endnotes"]


def test_no_promotion_of_ordinary_text(tmp_path):
    doc = Document()
    doc.add_heading("Chapter 1", 1)
    for line in (
        "I went to the press.",
        "A simple sentence with a [2] reference.",
        "ISBN is an abbreviation.",
        "I saw a figure 1 on the wall.",
        "1. This is a single observation.",
        "The shop sold Other Books.",
        "For my part, I was glad.",
    ):
        doc.add_paragraph(line)
    path = tmp_path / "prose.docx"
    doc.save(path)
    result, _ = prepare(extract(path, language="en"))
    assert [b.wordRole for b in result.blocks()] == [
        "chapter-title",
        "opening-paragraph",
    ] + ["body-paragraph"] * 6
