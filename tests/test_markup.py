"""The generated files must stay small, readable and unchanged in meaning."""

import re
from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Pt
from lxml import etree as ET

from backend.epub import build, compare
from backend.markup import printed_number
from backend.stylesheet import tidy
from backend.word import extract
from backend.word_structure import prepare


def export(doc, folder, mode):
    source = folder / "book.docx"
    doc.save(source)
    book = extract(source, title="Tide", author="Lee Park", language="en")
    if mode != "preserve":
        book, _ = prepare(book)
    path = folder / (mode + ".epub")
    build(book, mode, path)
    compare(book, path, mode)
    with ZipFile(path) as z:
        return book, {n: z.read(n) for n in z.namelist()}


@pytest.mark.parametrize(
    ("label", "number"),
    [
        ("Chapter 12 — Ice", 12),
        ("Chapter Twenty-One", 21),
        ("CHAPTER IV", 4),
        ("7. Rain", 7),
        ("IX", 9),
        ("Last", None),
        ("I Remember", None),
        ("One Morning", None),
        ("1984 was cold", None),
        ("The Lamp", None),
    ],
)
def test_printed_number(label, number):
    assert printed_number(label) == number


@pytest.mark.parametrize("mode", ["classic", "modern", "elegant", "preserve"])
def test_split_runs_become_plain_text(tmp_path, mode):
    doc = Document()
    for n in (1, 2):
        doc.add_heading(level=1).add_run(f"Chapter {n}").bold = True
        for _ in range(3):
            p = doc.add_paragraph()
            for text in ("The s", "e", "a ", "was", " calm ", "today."):
                run = p.add_run(text)
                run.font.name = "Georgia"
                run.font.size = Pt(13)
                run.italic = text == " calm "
    _, files = export(doc, tmp_path, mode)
    assert {"EPUB/chapter-1.xhtml", "EPUB/chapter-2.xhtml"} <= files.keys()
    raw = files["EPUB/chapter-1.xhtml"].decode()
    assert raw.startswith('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n')
    assert raw.count("The sea was <em>calm</em> today.</p>\n") == 3
    assert "<span" not in raw and " id=" not in raw and "<strong" not in raw


@pytest.mark.parametrize("mode", ["classic", "modern", "elegant", "preserve"])
def test_every_class_has_a_rule_and_every_id_a_link(tmp_path, mode):
    from tests.test_phases import rich

    book = rich(tmp_path)
    if mode != "preserve":
        book, _ = prepare(book)
    path = tmp_path / (mode + ".epub")
    build(book, mode, path)
    compare(book, path, mode)
    with ZipFile(path) as z:
        rules = z.read("EPUB/style.css").decode()
        pages = {
            n: ET.fromstring(z.read(n)) for n in z.namelist() if n.endswith(".xhtml")
        }
    used, ids, links = set(), set(), set()
    for name, page in pages.items():
        file = name.removeprefix("EPUB/")
        for el in page.iter():
            if name != "EPUB/nav.xhtml":
                used.update((el.get("class") or "").split())
            if el.get("id"):
                assert (file, el.get("id")) not in ids
                ids.add((file, el.get("id")))
            if "#" in (el.get("href") or ""):
                links.add(tuple(el.get("href").split("#")))
            links.update((file, i) for i in (el.get("aria-describedby") or "").split())
    assert used - {"return"} <= set(re.findall(r"\.([a-z][\w-]*)", rules))
    assert ids == links
    assert all(re.fullmatch(r"[a-z]+-\d+", i) for _, i in ids)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"<strong>calm</strong>", b"calm"),
        (b"sea", b"see"),
        (b"<h1", b'<h1 id="x"'),
        (b"</p>", b" </p>"),
        (b"opening-paragraph", b"body-paragraph"),
    ],
)
def test_edited_page_is_detected(tmp_path, old, new):
    doc = Document()
    doc.add_heading("Chapter 1", 1)
    p = doc.add_paragraph("The sea was ")
    p.add_run("calm").bold = True
    book, files = export(doc, tmp_path, "classic")
    changed = files["EPUB/chapter-1.xhtml"].replace(old, new)
    assert changed != files["EPUB/chapter-1.xhtml"]
    path = tmp_path / "changed.epub"
    with ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, changed if "chapter-1" in name else data)
    with pytest.raises(ValueError, match="mismatch"):
        compare(book, path, "classic")


def test_edge_spaces_leave_tags_and_words_keep_them(tmp_path):
    doc = Document()
    doc.add_heading("Chapter 1", 1)
    p = doc.add_paragraph("A")
    p.add_run(" bold ").bold = True
    p.add_run("word and ")
    p.add_run("two").bold = True
    p.add_run(" ").bold = True
    p.add_run("joined").bold = True
    p.add_run(" line ").underline = True
    _, files = export(doc, tmp_path, "classic")
    text = files["EPUB/chapter-1.xhtml"].decode()
    assert "A <strong>bold</strong> word and <strong>two joined</strong>" in text
    assert "<u> line </u>" in text


def test_section_names(tmp_path):
    doc = Document()
    for title in ("Dedication", "Prologue", "Chapter 3", "Chapter 4", "Epilogue"):
        doc.add_heading(title, 1)
        doc.add_paragraph("The tide turned.")
    _, files = export(doc, tmp_path, "classic")
    names = [n[5:-6] for n in files if n.endswith(".xhtml") and "nav" not in n]
    assert names == ["dedication", "prologue", "chapter-3", "chapter-4", "epilogue"]
    package = ET.fromstring(files["EPUB/content.opf"])
    assert [i.get("idref") for i in package.iter("{*}itemref")] == names


def test_repeated_chapter_numbers_are_counted(tmp_path):
    doc = Document()
    for _ in range(2):
        for n in (1, 2):
            doc.add_heading(f"Chapter {n}", 1)
            doc.add_paragraph("The tide turned.")
    _, files = export(doc, tmp_path, "classic")
    names = {n[5:-6] for n in files if n.startswith("EPUB/chapter")}
    assert names == {f"chapter-{n}" for n in range(1, 5)}


def test_stylesheet_is_pruned_and_merged():
    css = (
        ".a{color:red;margin:1em} .gone{color:blue} .gone p{margin:0} "
        ".a{margin:2em} @media print{.gone{margin:0}} p , .gone{margin:0}"
    )
    used = {("p", frozenset({"a"}))}
    assert tidy(css, used) == (
        ".a {\n  color: red;\n  margin: 2em;\n}\n\np {\n  margin: 0;\n}\n"
    )


def test_stylesheet_keeps_deciding_order():
    # Both classes meet on one element, so the last margin must stay last.
    css = ".a{margin:1em} .b{margin:2em} .a{color:red}"
    together = tidy(css, {("p", frozenset({"a", "b"}))})
    assert together.index("margin: 1em") < together.index("margin: 2em")
    apart = tidy(css, {("p", frozenset({"a"})), ("p", frozenset({"b"}))})
    assert apart.count(".a") == 1
