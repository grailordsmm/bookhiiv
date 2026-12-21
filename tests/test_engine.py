import os
from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Pt
from lxml import etree as ET

from backend.epub import build, compare, convert
from backend.model import Book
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
        page = ET.fromstring(z.read("EPUB/c1.xhtml"))
        assert page.find(".//{*}em").text == "quiet"
        assert page.find(".//{*}br").tail == "Next line"
        assert "A  quiet sea <3 山" in "".join(page.itertext())
        if style == "preserve" and book.styles["s2"].indentPt:
            assert b"text-indent:1.5em" in z.read("EPUB/book.css")
    assert manuscript.read_bytes() == source


def test_reject_unhandled_objects(tmp_path):
    d = Document()
    d.add_table(rows=1, cols=1)
    d.save(tmp_path / "table.docx")
    with pytest.raises(ValueError, match="tbl"):
        extract(tmp_path / "table.docx", language="en")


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
