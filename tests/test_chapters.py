"""Author corrections to detected chapters, and reasons for a refusal."""

from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image

from backend import reasons
from backend.chapters import apply_outline, outline, word_outline, word_overrides
from backend.epub import build, compare
from backend.word import extract
from backend.word_structure import prepare


def write(path, lines):
    doc = Document()
    for line, level in lines:
        if level:
            doc.add_heading(line, level=level)
        elif line.startswith("*"):
            doc.add_paragraph().add_run(line[1:]).bold = True
        else:
            doc.add_paragraph(line)
    doc.save(path)
    return extract(path, title="Tide", author="Lee", language="en")


@pytest.fixture
def book(tmp_path):
    return write(
        tmp_path / "book.docx",
        [
            ("Chapter 1", 1),
            ("Mara watched the tide.", 0),
            ("*The Lamp Room", 0),
            ("The light came on at dusk.", 0),
            ("Chapter 2", 1),
            ("Nobody answered the bell.", 0),
        ],
    )


def words(book):
    return ["".join(r.text or "\n" for r in b.runs) for b in book.blocks()]


def test_outline_offers_detected_and_missed(book):
    assert [(r["label"], r["detected"]) for r in outline(book)] == [
        ("Chapter 1", True),
        ("The Lamp Room", False),
        ("Chapter 2", True),
    ]


@pytest.mark.parametrize(
    "picked,labels",
    [
        ({"The Lamp Room": True}, ["Chapter 1", "The Lamp Room", "Chapter 2"]),
        ({"Chapter 2": False}, ["Chapter 1"]),
        ({"Chapter 1": False}, ["Tide", "Chapter 2"]),
        ({"Chapter 1": False, "Chapter 2": False}, ["Tide"]),
    ],
)
def test_choices_move_starts_and_keep_text(book, tmp_path, picked, labels):
    ids = {r["label"]: r["id"] for r in outline(book)}
    before = book.model_dump_json()
    result = apply_outline(book, {ids[k]: v for k, v in picked.items()})
    assert [n.label for n in result.toc] == labels
    assert len(result.sections) == len(labels)
    assert words(result) == words(book)
    assert book.model_dump_json() == before
    assert apply_outline(book, {}) is book
    for template in ("preserve", "classic"):
        path = tmp_path / f"{template}.epub"
        build(result, template, path)
        compare(result, path)


def test_unknown_choice_is_refused(book):
    with pytest.raises(ValueError, match="chapter choice"):
        apply_outline(book, {"missing": True})


def test_word_template_uses_role_corrections(book):
    rows = []
    structured, _ = prepare(book, rows=rows)
    offered = word_outline(rows, structured.toc)
    ids = {r["label"]: r["id"] for r in offered}
    assert [r["label"] for r in offered if r["detected"]] == ["Chapter 1", "Chapter 2"]
    changes = word_overrides(
        rows, {ids["The Lamp Room"]: True, ids["Chapter 2"]: False}
    )
    assert changes == {
        ids["The Lamp Room"]: "chapter-title",
        ids["Chapter 2"]: "body-paragraph",
    }
    corrected, _ = prepare(book, overrides=changes)
    assert [n.label for n in corrected.toc] == ["Chapter 1", "The Lamp Room"]


def test_uploaded_cover_gets_a_page(tmp_path):
    cover = tmp_path / "cover.png"
    Image.new("RGB", (60, 90), "navy").save(cover)
    source = tmp_path / "book.docx"
    doc = Document()
    doc.add_heading("Chapter 1", level=1)
    doc.add_paragraph("Mara watched the tide.")
    doc.save(source)
    book = extract(source, title="Tide", author="Lee", language="en", cover=cover)
    path = tmp_path / "book.epub"
    build(book, "classic", path)
    compare(book, path)
    with ZipFile(path) as z:
        package = ET.fromstring(z.read("EPUB/content.opf"))
        assert b"images/cover.png" in z.read("EPUB/cover.xhtml")
    refs = [e.get("idref") for e in package.iter() if e.tag.endswith("itemref")]
    assert refs[0] == "cover"


def test_accessibility_metadata(book, tmp_path):
    path = tmp_path / "book.epub"
    build(book, "classic", path)
    with ZipFile(path) as z:
        package = ET.fromstring(z.read("EPUB/content.opf"))
    found = {}
    for e in package.iter():
        if (e.get("property") or "").startswith("schema:"):
            found.setdefault(e.get("property")[7:], []).append(e.text)
    assert found["accessMode"] == found["accessModeSufficient"] == ["textual"]
    assert "structuralNavigation" in found["accessibilityFeature"]
    assert found["accessibilityHazard"] == ["none"]
    assert found["accessibilitySummary"]


def test_reasons_never_repeat_worker_text():
    assert reasons.message("pdf_locked") == reasons.MESSAGES["pdf_locked"]
    for value in ("C:/secret/book.docx", "nonsense", None, 4, ["pdf_locked"]):
        assert reasons.message(value) == reasons.MESSAGES["unreadable"]
    assert reasons.code_for(reasons.Refusal("pdf_pages", "x"), "pdf") == "pdf_pages"
    assert reasons.code_for(ValueError("private text"), "docx") == "word_structure"
    with pytest.raises(KeyError):
        reasons.Refusal("not_a_code")
