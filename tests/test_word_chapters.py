from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET

from backend.epub import build, compare
from backend.word import extract
from backend.word_chapters import paginated_chapters, title_page_author
from backend.word_structure import prepare


@pytest.mark.parametrize("mode", ["preserve", "classic", "modern", "elegant"])
def test_chapter_pairs(tmp_path, mode):
    d = Document()
    d.core_properties.title = "The Harbour"
    d.core_properties.author = "Saved User"
    d.add_heading("The Harbour", 0)
    d.add_paragraph("Avery Ellis-Reed", "Subtitle").alignment = 1
    d.add_page_break()
    d.add_paragraph("Contents")
    for i, title in enumerate(("The Crossing", "Coming Home"), 1):
        d.add_page_break()
        d.add_paragraph(f"Chapter {i}")
        d.add_heading(title, 1)
        d.add_paragraph("We sailed away.")
    path = tmp_path / "source.docx"
    d.save(path)
    source = extract(path, language="en")
    assert paginated_chapters(source) == 2
    assert title_page_author(source) == "Avery Ellis-Reed"
    book = source if mode == "preserve" else prepare(source)[0]
    dest = tmp_path / "book.epub"
    build(book, mode, dest)
    compare(book, dest, mode)
    with ZipFile(dest) as z:
        nav = ET.fromstring(z.read("EPUB/nav.xhtml"))
        labels = [a for a in nav.findall(".//{*}a") if a.text.startswith("Chapter")]
        assert [a.text for a in labels] == [
            "Chapter 1 — The Crossing",
            "Chapter 2 — Coming Home",
        ]
        for a in labels:
            body = ET.fromstring(z.read("EPUB/" + a.get("href").split("#")[0])).find(
                "{*}body"
            )
            assert ["".join(b.itertext()).strip() for b in body[:2]] == a.text.split(
                " — "
            )
            assert "word-break" not in body[1].get("class")
            if mode != "preserve":
                assert "chapter-number" in body[0].get("class")
                assert "chapter-title" in body[1].get("class")
        links = [
            a.get("href")
            for n in z.namelist()
            if n.endswith(".xhtml")
            for a in ET.fromstring(z.read(n)).findall(
                ".//{*}ol[@class='chapter-links']/{*}li/{*}a"
            )
        ]
        assert links == [a.get("href") for a in labels]


def test_distinct_chapters(tmp_path):
    d = Document()
    d.add_heading("Chapter 1", 1)
    d.add_heading("Chapter 2 The Sea", 1)
    d.add_paragraph("Waves rolled in.")
    d.add_heading("Chapter 3", 1)
    d.add_page_break()
    d.add_heading("Home", 1)
    d.add_paragraph("We returned.")
    path = tmp_path / "source.docx"
    d.save(path)
    source = extract(path, language="en")
    for book in (source, prepare(source)[0]):
        assert len(book.sections) == 4
