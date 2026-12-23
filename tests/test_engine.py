import os
from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Pt
from lxml import etree as ET

from backend.epub import build, compare, convert
from backend.model import Book
from backend.reasons import Refusal
from backend.word import extract


@pytest.fixture(params=[False, True], ids=["raw", "styled"])
def manuscript(request, tmp_path):
    doc = Document()
    doc.core_properties.title = "Salt & Light"
    doc.core_properties.author = "Lee"
    for chapter in ("Chapter One", "Chapter Two"):
        if request.param:
            doc.add_heading(chapter, 1)
        else:
            doc.add_paragraph(chapter)
        p = doc.add_paragraph("A  ")
        if request.param:
            p.paragraph_format.first_line_indent = Pt(18)
        p.add_run("quiet").italic = True
        p.add_run(" sea <3 山\nNext line")
    path = tmp_path / "book.docx"
    doc.save(path)
    return path


@pytest.mark.parametrize("style", ["classic", "modern", "elegant", "preserve"])
def test_book(manuscript, style, tmp_path):
    source = manuscript.read_bytes()
    book = extract(manuscript, language="en")
    assert Book.model_validate_json(book.model_dump_json()) == book
    assert [n.label for n in book.toc] == ["Chapter One", "Chapter Two"]
    path = tmp_path / "test.epub"
    build(book, style, path)
    compare(book, path)
    with ZipFile(path) as z:
        assert z.namelist()[0] == "mimetype"
        assert z.getinfo("mimetype").compress_type == 0
        page = ET.fromstring(z.read("EPUB/chapter-1.xhtml"))
        assert page.find(".//{*}em").text == "quiet"
        assert page.find(".//{*}br").tail == "Next line"
        assert "A  quiet sea <3 山" in "".join(page.itertext())
        if style == "preserve" and book.styles["s2"].indentPt:
            assert b"text-indent: 1.5em" in z.read("EPUB/style.css")
    assert manuscript.read_bytes() == source


def test_reject_unhandled_objects(tmp_path):
    d = Document()
    d.add_table(rows=1, cols=1)
    d.save(tmp_path / "table.docx")
    with pytest.raises(Refusal) as stop:
        extract(tmp_path / "table.docx", language="en")
    assert stop.value.code == "word_empty"


def test_detect_content_loss(manuscript, tmp_path):
    book = extract(manuscript, language="en")
    path = tmp_path / "book.epub"
    build(book, "classic", path)
    other = book.model_copy(deep=True)
    other.sections[0].blocks[1].runs[0].text = "B  "
    with pytest.raises(ValueError, match="mismatch"):
        compare(other, path)
    other = book.model_copy(deep=True)
    other.sections[0].blocks[1].runs[1].marks = []
    with pytest.raises(ValueError, match="mismatch"):
        compare(other, path)


@pytest.mark.skipif(
    not os.getenv("EPUBCHECK_JAR"), reason="Set EPUBCHECK_JAR for Java integration"
)
def test_validate(manuscript, tmp_path):
    output = tmp_path / "checked.epub"
    report = convert(extract(manuscript, language="en"), "classic", output)
    assert report["epubcheck"] == "passed"
    with pytest.raises(FileExistsError):
        convert(extract(manuscript, language="en"), "classic", output)


@pytest.mark.parametrize(
    "mode,font,title,heading,leading,indent,gap,align,top,bottom",
    [
        ("classic", "Georgia", 2.2, 1.8, 1.5, 1.2, 0, "center", 3, 2),
        ("modern", "Arial", 2.4, 1.8, 1.6, 0, 0.8, "left", 1, 1),
        ("elegant", "Garamond", 2.5, 2, 1.5, 1.2, 0, "center", 3.5, 2),
    ],
)
def test_word_preset(
    tmp_path, mode, font, title, heading, leading, indent, gap, align, top, bottom
):
    from docx.enum.style import WD_STYLE_TYPE

    doc = Document()
    doc.add_heading("The Harbour", 0)
    doc.styles.add_style("Dedication", WD_STYLE_TYPE.PARAGRAPH)
    doc.add_paragraph("For May", "Dedication")
    doc.add_heading("The Window", 1)
    doc.add_paragraph("First line.")
    doc.add_paragraph("Second line.")
    doc.add_paragraph("* * *")
    doc.add_paragraph("Next scene.")
    source = tmp_path / "source.docx"
    doc.save(source)
    book = extract(source, title="The Harbour", author="May", language="en")
    output = tmp_path / "book.epub"
    build(book, mode, output)
    compare(book, output, mode)
    with ZipFile(output) as archive:
        for name in ("style.css", "title-page.xhtml", "chapter-1.xhtml"):
            (tmp_path / name).write_bytes(archive.read("EPUB/" + name))
    if not os.getenv("CHROMIUM_PATH"):
        pytest.skip("Set CHROMIUM_PATH for rendered preset checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM_PATH"])
        page = browser.new_page(viewport={"width": 390, "height": 700})

        def size(selector, prop):
            return page.locator(selector).evaluate(
                "(el, prop) => parseFloat(getComputedStyle(el)[prop])", prop
            )

        page.goto((tmp_path / "title-page.xhtml").as_uri())
        assert size(".book-title", "fontSize") == pytest.approx(16 * title)
        assert (
            page.locator(".dedication").evaluate("el => getComputedStyle(el).fontStyle")
            == "italic"
        )
        page.goto((tmp_path / "chapter-1.xhtml").as_uri())
        assert (
            page.locator("body")
            .evaluate("el => getComputedStyle(el).fontFamily")
            .startswith(font)
        )
        assert (
            page.locator("h1").evaluate("el => getComputedStyle(el).textAlign") == align
        )
        assert size("h1", "fontSize") == pytest.approx(16 * heading)
        assert size("h1", "marginTop") == pytest.approx(16 * heading * top)
        assert size("h1", "marginBottom") == pytest.approx(16 * heading * bottom)
        assert size("h1 + p", "lineHeight") == pytest.approx(16 * leading)
        assert (
            size("h1 + p", "textIndent") == size(".scene-break + p", "textIndent") == 0
        )
        assert size(".paragraph + .paragraph", "textIndent") == pytest.approx(
            16 * indent
        )
        assert size("h1 + p", "marginBottom") == pytest.approx(16 * gap)
        browser.close()
