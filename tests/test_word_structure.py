"""Structure and content checks for preset-only Word interpretation."""

import os
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET

from backend.epub import convert
from backend.word import extract
from backend.word_structure import prepare

LINES = [
    "THE LAST HORIZON",
    "A Novel",
    "Emily Carter",
    "© 2026 Emily Carter.",
    "All rights reserved.",
    "For my mother.",
    "ONE",
    "The Beginning",
    "The morning sun rose over the mountains.",
    "TWO",
    "The Road",
    "The path led down into the valley.",
    "About the Author",
    "Emily grew up near the mountains.",
]


def raw(folder, lines=LINES):
    path = folder / "manuscript.docx"
    d = Document()
    d.core_properties.author = ""
    for line in lines:
        d.add_paragraph(line)
    d.save(path)
    return extract(path, language="en")


def test_unmarked_book(tmp_path):
    book = raw(tmp_path)
    original = book.model_dump_json()
    result, decisions = prepare(book)
    assert [d["role"] for d in decisions] == [
        "book-title",
        "subtitle",
        "author-name",
        "copyright",
        "copyright",
        "dedication",
        "chapter-number",
        "chapter-title",
        "chapter-number",
        "chapter-title",
        "about-the-author",
    ]
    assert [n.label for n in result.toc] == [
        LINES[0],
        "ONE — The Beginning",
        "TWO — The Road",
        "About the Author",
    ]
    assert result.metadata.author == "Emily Carter"
    assert result.metadata.title == LINES[0]
    assert [s.role for s in result.sections] == ["front", "chapter", "chapter", "back"]
    assert [b.runs for b in result.blocks()] == [b.runs for b in book.blocks()]
    assert original == book.model_dump_json()


def test_unlabelled_titles_and_false_positives(tmp_path):
    book = raw(
        tmp_path,
        [
            "The First Storm",
            "The boat arrived before the rain.",
            "The Return",
            "They had waited for many years.",
            "For my part, I could not agree.",
            "She called the book Copyright and the Law.",
        ],
    )
    structured, roles = prepare(book)
    assert [n.label for n in structured.toc] == ["The First Storm", "The Return"]
    assert [r["role"] for r in roles] == ["chapter-title", "chapter-title"]
    _, roles = prepare(
        raw(
            tmp_path,
            ["I went out.", "A Quiet Day", "The rain arrived before the boat."],
        )
    )
    assert roles == []


def test_explicit_structure(tmp_path):
    d = Document()
    d.add_heading("Chapter 1", 1)
    d.add_heading("A quiet morning", 2)
    d.add_paragraph("For my part, I was glad.")
    d.add_heading("Chapter 2", 1)
    d.add_paragraph("Ice fell on the road.")
    path = tmp_path / "nested.docx"
    d.save(path)
    book = extract(path, language="en")
    result, _ = prepare(book)
    assert result.toc == book.toc
    assert result.sections[0].blocks[-1].wordRole == "opening-paragraph"


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
def test_verified_presets_and_preserve(tmp_path):
    book = raw(tmp_path)
    book.metadata.title = "Publisher title"
    book.metadata.author = "E. Carter"
    original = book.model_dump_json()
    for mode in ("classic", "modern", "elegant", "preserve"):
        path = tmp_path / (mode + ".epub")
        report = convert(book, mode, path)
        assert report["epubcheck"] == "passed"
        assert original == book.model_dump_json()
        with ZipFile(path) as z:
            nav = ET.fromstring(z.read("EPUB/nav.xhtml"))
            if mode == "preserve":
                assert len(nav.findall(".//{*}a")) == 1
                assert "detectedElements" not in report
                pages = [n for n in z.namelist() if n.endswith(".xhtml")]
                assert not any(b"book-title" in z.read(n) for n in pages)
                continue
            assert len(nav.findall(".//{*}a")) == 4
            front = ET.fromstring(z.read("EPUB/title-page.xhtml"))
            assert "book-title" in front.find(".//{*}p").get("class")
            assert "dedication" in z.read("EPUB/title-page.xhtml").decode()
            chapter = ET.fromstring(z.read("EPUB/chapter-1.xhtml"))
            assert chapter.find(".//{*}h1").text == "The Beginning"
            assert "chapter-number" in chapter.find(".//{*}p").get("class")
            assert b"Publisher title" in z.read("EPUB/content.opf")


def test_title_and_byline_without_copyright(tmp_path):
    book = raw(
        tmp_path, ["A Northern Sky", "Emily Carter", "Chapter 1", "A storm arrived."]
    )
    result, _ = prepare(book)
    assert result.metadata.author == "Emily Carter"
    assert result.metadata.title == "A Northern Sky"
    assert [n.label for n in result.toc] == ["A Northern Sky", "Chapter 1"]


def test_legacy_word_preset(tmp_path):
    from pathlib import Path

    if not Path(".tools/poi").exists() or not os.getenv("EPUBCHECK_JAR"):
        pytest.skip("POI and EPUBCheck required")
    book = extract(
        Path("tests/fixtures/raw.doc"), language="en", title="Tides", author="Lee"
    )
    report = convert(book, "classic", tmp_path / "legacy.epub")
    assert report["epubcheck"] == "passed"
    assert report["sourceFormat"] == "doc"
    assert report["detectedElements"][0]["role"] == "chapter-title"
    assert report["detectedElements"][0]["sourceRef"].startswith("normalized/")
