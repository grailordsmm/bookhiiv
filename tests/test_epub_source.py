"""Restyling an existing EPUB with a template."""

import json
import os
from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image

from backend.epub import build, compare, convert
from backend.epub_source import Unsupported, read
from backend.quality import archive
from backend.word import extract
from backend.workers import engine

PAGE = """<?xml version="1.0"?><!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN"
 "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>x</title><link rel="stylesheet" type="text/css" href="main.css"/></head>
<body>{}</body></html>"""
CSS = """/* .no {font-style:italic} */
.it, p .deep > i.x {font-style:italic} .heavy {font-weight:700}
.sc {font-variant:small-caps} .up {vertical-align:super} .line {display:block}
@media print { .plain {font-weight:bold} }"""


def picture():
    data = BytesIO()
    Image.new("RGB", (6, 9), "navy").save(data, "PNG")
    return data.getvalue()


def package(path, pages, toc, meta=""):
    """A small EPUB 2 as other tools write it."""
    items = "".join(
        f'<item id="p{i}" href="t/p{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(len(pages))
    )
    refs = "".join(f'<itemref idref="p{i}"/>' for i in range(len(pages)))
    points = "".join(
        f'<navPoint id="n{i}" playOrder="{i + 1}"><navLabel><text>{label}</text></navLabel><content src="{href}"/></navPoint>'
        for i, (label, href) in enumerate(toc)
    )
    files = {
        "META-INF/container.xml": '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="O/b.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        "O/b.opf": f"""<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="u"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Old Harbour</dc:title><dc:creator>Ana Ray</dc:creator><dc:creator>Bo Lee</dc:creator><dc:language>en</dc:language><dc:identifier id="u">urn:isbn:978-0-306-40615-7</dc:identifier><meta name="cover" content="pic"/>{meta}</metadata><manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="css" href="t/main.css" media-type="text/css"/><item id="pic" href="i/a.png" media-type="image/png"/>{items}</manifest><spine toc="ncx">{refs}</spine></package>""",
        "O/toc.ncx": f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="urn:isbn:978-0-306-40615-7"/></head><docTitle><text>Old Harbour</text></docTitle><navMap>{points}</navMap></ncx>',
        "O/t/main.css": CSS,
        "O/i/a.png": picture(),
        **{f"O/t/p{i}.xhtml": PAGE.format(body) for i, body in enumerate(pages)},
    }
    with ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        for name, data in files.items():
            z.writestr(name, data)
    return path


def load(path):
    data, opf, _ = archive(path)
    return read(data, opf)


def one(tmp_path, body):
    """The blocks of a single page."""
    book = load(package(tmp_path / "one.epub", [body], [("One", "t/p0.xhtml")]))
    return [b for s in book.sections for b in s.blocks]


def texts(book):
    return ["".join(r.text or "\n" for r in b.runs) for b in book.blocks()]


@pytest.fixture
def novel(tmp_path):
    pages = [
        '<div><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image width="6" height="9" xlink:href="../i/a.png"/></svg></div>',
        '<p class="dedication">For Mira</p>',
        """<p class="ch" id="c1">Chapter One</p>
<p>The   <span class="it">quiet</span>
 sea<a href="p3.xhtml#n1" epub:type="noteref">1</a> and&#160;<span class="heavy">wind</span>.</p>
<ul><li>rope</li><li><p>salt</p><ol type="a"><li>coarse</li></ol></li></ul>
<h1 id="c2">Chapter Two</h1><p>See <a href="#c1">before</a> or <a href="https://example.org/">online</a>.</p>""",
        """<h1>Chapter Three</h1><table><caption>Tides</caption><tr><th>Day</th><td rowspan="1">Low<br/>water</td></tr></table>
<figure><img src="../i/a.png" alt="Boat"/><figcaption>A boat</figcaption></figure>
<aside epub:type="footnote" id="n1"><p>First note.</p><p>More. <a epub:type="backlink" href="p2.xhtml">↩</a></p></aside>""",
    ]
    toc = [
        ("Cover", "t/p0.xhtml"),
        ("Chapter One", "t/p2.xhtml#c1"),
        ("Chapter Two", "t/p2.xhtml#c2"),
        ("Chapter Three", "t/p3.xhtml"),
    ]
    return package(tmp_path / "novel.epub", pages, toc)


def test_foreign_epub(novel):
    book = load(novel)
    meta = book.metadata
    assert (meta.title, meta.author, meta.isbn) == (
        "Old Harbour",
        "Ana Ray, Bo Lee",
        "9780306406157",
    )
    assert meta.coverAssetId == "cover"
    assert [n.label for n in book.toc] == [
        "Chapter One",
        "Chapter Two",
        "Chapter Three",
    ]
    # Two chapters shared a file, and one was only a styled paragraph.
    assert [s.role for s in book.sections] == ["front", "chapter", "chapter", "chapter"]
    assert all(s.blocks[0].level == 1 for s in book.sections[1:])
    body = book.sections[1].blocks[1]
    assert [(r.text, r.marks) for r in body.runs] == [
        ("The ", []),
        ("quiet", ["italic"]),
        (" sea", []),
        ("1", []),
        (" and\xa0", []),
        ("wind", ["bold"]),
        (".", []),
    ]
    note = next(b for b in book.blocks() if b.type == "note")
    assert body.runs[3].noteId == note.id
    assert "".join(r.text or "|" for r in note.runs) == "First note.|More."
    links = [r for r in book.sections[2].blocks[1].runs if r.target or r.href]
    assert links[0].target == book.sections[1].blocks[0].id
    assert links[1].href == "https://example.org/"
    items = book.sections[1].blocks[2].items
    assert len(items) == 2 and items[1][1].numbering == "lower-alpha"
    table = next(b for b in book.blocks() if b.type == "table")
    image = next(b for b in book.blocks() if b.type == "image")
    captions = {b.id for b in book.blocks() if b.type == "caption"}
    assert {table.captionId, image.captionId} == captions


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="EPUBCheck required")
@pytest.mark.parametrize("design", ["classic", "modern", "elegant"])
def test_foreign_epub_in_each_template(novel, design, tmp_path):
    before = novel.read_bytes()
    book = load(novel)
    report = convert(book, design, tmp_path / "new.epub", auto=False)
    assert report["epubcheck"] == "passed" and report["sourceFormat"] == "epub"
    assert not report["checks"][-1]["messages"]
    assert texts(load(tmp_path / "new.epub")) == texts(book)
    assert novel.read_bytes() == before


@pytest.mark.parametrize("first", ["classic", "modern", "elegant", "preserve"])
def test_generated_epub_changes_template(first, tmp_path):
    doc = Document()
    doc.core_properties.title, doc.core_properties.author = "Tide", "Lee"
    for name in ("Chapter One", "Chapter Two"):
        doc.add_heading(name, 1)
        p = doc.add_paragraph("Two  spaces and ")
        p.add_run("stress").italic = True
        p.add_run(" then\na line")
        doc.add_paragraph("* * *")
        doc.add_paragraph("A point", style="List Bullet")
    doc.save(tmp_path / "book.docx")
    source = extract(tmp_path / "book.docx", language="en")
    build(source, first, tmp_path / "first.epub")
    book = load(tmp_path / "first.epub")
    assert texts(book) == texts(source)
    assert [n.label for n in book.toc] == ["Chapter One", "Chapter Two"]
    assert [s.role for s in book.sections] == ["chapter", "chapter"]
    other = "modern" if first != "modern" else "elegant"
    build(book, other, tmp_path / "second.epub")
    compare(book, tmp_path / "second.epub", other)
    again = load(tmp_path / "second.epub")
    assert [(b.type, b.level, b.wordRole, b.runs) for b in again.blocks()] == [
        (b.type, b.level, b.wordRole, b.runs) for b in book.blocks()
    ]


def test_css_emphasis(tmp_path):
    p = one(
        tmp_path,
        '<p>a<span class="sc">b</span><span class="up">c</span><b class="deep"><i class="x">d</i></b><span class="plain no">e</span><em style="font-style:normal">f</em></p>',
    )[0]
    assert {r.text: r.marks for r in p.runs} == {
        "a": [],
        "b": ["smallCaps"],
        "c": ["superscript"],
        "d": ["bold", "italic"],
        "e": [],
        "f": [],
    }


def test_block_spans_and_inline_pictures(tmp_path):
    heading, before, image, after = one(
        tmp_path,
        '<h1><span class="line">Part A</span>Shore</h1><p id="q">one <img src="../i/a.png" alt="x"/> two</p>',
    )
    assert "".join(r.text or "|" for r in heading.runs) == "Part A|Shore"
    assert [b.type for b in (before, image, after)] == [
        "paragraph",
        "image",
        "paragraph",
    ]
    assert (before.runs[0].text, after.runs[0].text) == ("one", "two")


@pytest.mark.parametrize(
    "body, what",
    [
        ('<video src="a.mp4"/>', "audio or video"),
        ('<p>x <math xmlns="http://www.w3.org/1998/Math/MathML"/></p>', "formulas"),
        ('<ol start="4"><li>x</li></ol>', "custom numbering"),
        ("<ul>stray<li>x</li></ul>", "unusual place"),
        ('<p>x</p><img src="missing.svg"/>', "pictures other"),
        ('<p><img src="../i/a.png"/></p>', "no text"),
    ],
)
def test_refuses_what_a_template_would_lose(tmp_path, body, what):
    with pytest.raises(Unsupported, match=what):
        one(tmp_path, body)


def analyze(path, work):
    work.mkdir()
    engine.analyze(path, work)
    return json.loads((work / "analysis.json").read_bytes())


def test_analysis_offers_templates(novel, tmp_path):
    info = analyze(novel, tmp_path / "work")
    assert info["modes"] == ["preserve_formatting", "apply_template"]
    assert info["recommendedMode"] == "preserve_formatting"
    assert info["templates"] == ["classic", "modern", "elegant"]
    assert list(info["chapters"]) == ["apply_template"]
    assert info["counts"]["chapters"] == 3
    path = package(
        tmp_path / "media.epub",
        ['<p>Hello</p><audio src="a.mp3"/>'],
        [("One", "t/p0.xhtml")],
    )
    info = analyze(path, tmp_path / "media")
    assert info["modes"] == ["preserve_formatting"] and not info["templates"]
    assert "audio or video" in info["warnings"][0]["message"]
    assert not (tmp_path / "media/book.json").exists()


def test_lost_details_are_reported(tmp_path):
    path = package(
        tmp_path / "meta.epub",
        ['<p>Go <a href="gone.xhtml">there</a></p>'],
        [("One", "t/p0.xhtml")],
        "<dc:subject>Sea</dc:subject>",
    )
    assert {w.code for w in load(path).warnings} == {"link_removed", "extra_details"}


def test_unticked_chapter_stays_in_the_text(novel):
    from backend.chapters import apply_outline, outline

    book = load(novel)
    rows = [r for r in outline(book) if r["detected"]]
    assert [r["label"] for r in rows] == ["Chapter One", "Chapter Two", "Chapter Three"]
    changed = apply_outline(book, {rows[1]["id"]: False})
    assert [n.label for n in changed.toc][-2:] == ["Chapter One", "Chapter Three"]
    assert texts(changed) == texts(book)
