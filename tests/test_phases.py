import os
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree as ET
from PIL import Image

from backend.epub import build, compare, convert, recommend
from backend.model import Book
from backend.quality import ReviewRequired, qualify
from backend.word import extract

java = pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="Requires EPUBCheck")


def rewrite(source, dest, patch):
    with ZipFile(source) as z:
        files = {name: z.read(name) for name in z.namelist()}
    patch(files)
    with ZipFile(dest, "x") as z:
        for name, data in files.items():
            z.writestr(name, data)


def rich(folder):
    d = Document()
    d.core_properties.title = "Harbour"
    d.core_properties.author = "Sam"
    d.add_heading("First", 1)
    d.add_heading("A smaller tide", 2)
    d.styles.add_style("Verse", WD_STYLE_TYPE.PARAGRAPH)
    poem = d.add_paragraph("  Near\n    Far", style="Verse")
    poem.runs[0].italic = True
    p = d.add_paragraph("Read ")
    link = OxmlElement("w:hyperlink")
    link.set(
        qn("r:id"),
        p.part.relate_to("https://example.org/", RT.HYPERLINK, is_external=True),
    )
    label = p.add_run("here")
    label.font.name = "Georgia"
    label.font.size = Pt(10)
    link.append(label._r)
    p._p.append(link)
    note = OxmlElement("w:footnoteReference")
    note.set(qn("w:id"), "1")
    p.add_run()._r.append(note)
    d.add_paragraph("One", style="List Number")
    d.add_paragraph("Two", style="List Number")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "West"
    t.cell(0, 1).text = "東"
    img = folder / "art.png"
    Image.new("RGB", (36, 24), "navy").save(img)
    d.add_picture(str(img))
    d.add_paragraph("The water", style="Caption")
    d.add_heading("Last", 1)
    d.add_paragraph("Sunset", style="Quote")
    d.save(folder / "base.docx")

    def patch(f):
        f["word/footnotes.xml"] = (
            b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:footnote w:id="1"><w:p><w:r><w:footnoteRef/><w:t>Low tide</w:t></w:r></w:p></w:footnote></w:footnotes>'
        )
        f["[Content_Types].xml"] = f["[Content_Types].xml"].replace(
            b"</Types>",
            b'<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/></Types>',
        )
        key = "word/_rels/document.xml.rels"
        f[key] = f[key].replace(
            b"</Relationships>",
            b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/></Relationships>',
        )

    file = folder / "rich.docx"
    rewrite(folder / "base.docx", file, patch)
    return extract(
        file, language="en", cover=img, publisher="Test House", isbn="9780306406157"
    )


def test_rich(tmp_path):
    b = rich(tmp_path)
    assert Book.model_validate_json(b.model_dump_json()).model_dump() == b.model_dump()
    assert recommend(b) == "elegant"
    assert [x.label for x in b.toc] == ["First", "Last"]
    assert b.toc[0].children[0].label == "A smaller tide"
    assert [
        "".join(r.text or "\n" for r in block.runs)
        for block in b.blocks()
        if block.runs
    ] == [
        "First",
        "A smaller tide",
        "  Near\n    Far",
        "Read here1",
        "One",
        "Two",
        "West",
        "東",
        "The water",
        "Last",
        "Sunset",
        "Low tide",
    ]
    for mode in ("classic", "modern", "elegant", "preserve"):
        path = tmp_path / (mode + ".epub")
        build(b, mode, path)
        compare(b, path, mode)
        with ZipFile(path) as z:
            root = ET.fromstring(z.read("EPUB/chapter-1.xhtml"))
            assert len(root.findall(".//{*}td")) == 2
            assert len(root.findall(".//{*}li")) == 2
            assert root.find(".//{*}a").get("href") == "https://example.org/"
            assert b"noteref-1" in z.read("EPUB/chapter-2.xhtml")
            assert b"cover-image" in z.read("EPUB/content.opf")
            assert b"9780306406157" in z.read("EPUB/content.opf")
    for key, value in [("version", 2), ("unknown", 1), ("assets", [])]:
        with pytest.raises(ValueError):
            Book.model_validate({**b.model_dump(), key: value})


@java
def test_rich_java(tmp_path):
    report = convert(rich(tmp_path), "preserve", tmp_path / "checked.epub")
    assert report["checks"][-1]["passed"]


@pytest.mark.skipif(
    not Path(".tools/poi").exists(), reason="Run tools/install_poi.py for DOC"
)
@pytest.mark.parametrize("styled", [False, True])
def test_legacy(tmp_path, styled):
    path = Path("tests/fixtures") / ("styled.doc" if styled else "raw.doc")
    before = path.read_bytes()
    b = extract(path, language="en", title="Salt", author="Lee")
    assert b.source.format == "doc"
    assert [n.label for n in b.toc] == ["Chapter One"]
    assert ["".join(r.text or "" for r in block.runs) for block in b.blocks()] == [
        "Chapter One",
        "The sea at noon",
    ]
    assert ("italic" in b.sections[0].blocks[-1].runs[-1].marks) == styled
    assert before == path.read_bytes()
    build(b, "preserve", tmp_path / "doc.epub")
    compare(b, tmp_path / "doc.epub")


def epub2(path):
    with ZipFile(path, "x", ZIP_STORED) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        z.writestr(
            "book.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Water</dc:title><dc:language>en</dc:language><dc:identifier id="uid">water1</dc:identifier></metadata><manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest><spine toc="ncx"><itemref idref="a"/></spine></package>',
        )
        z.writestr(
            "toc.ncx",
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="water1"/></head><docTitle><text>Water</text></docTitle><navMap><navPoint id="n" playOrder="1"><navLabel><text>Water</text></navLabel><content src="A.xhtml"/></navPoint></navMap></ncx>',
        )
        z.writestr(
            "a.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Water</title></head><body><p>Water</p></body></html>',
        )


@java
@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_native(tmp_path, version):
    source = tmp_path / "in.epub"
    if version == "2.0":
        epub2(source)
    else:
        base = tmp_path / "base.epub"
        build(rich(tmp_path), "modern", base)

        def corrupt(f):
            f.pop("mimetype")
            f["EPUB/nav.xhtml"] = f["EPUB/nav.xhtml"].replace(
                b"chapter-1.xhtml", b"Chapter-1.xhtml"
            )
            f["EPUB/content.opf"] = f["EPUB/content.opf"].replace(
                b"image/png", b"image/jpeg"
            )

        rewrite(base, source, corrupt)
    before = source.read_bytes()
    out = tmp_path / "fixed.epub"
    report = qualify(source, out)
    assert report["version"] == version and report["repairs"]
    assert [c["passed"] for c in report["checks"]] == [False, True]
    assert before == source.read_bytes()
    clean = tmp_path / "unchanged.epub"
    assert not qualify(out, clean)["repairs"]
    assert clean.read_bytes() == out.read_bytes()
    if version == "3.0":
        with ZipFile(out) as z:
            assert b"<!DOCTYPE html>" in z.read("EPUB/nav.xhtml")


@java
def test_no_guess(tmp_path):
    src = tmp_path / "src.epub"
    epub2(src)
    broken = tmp_path / "broken.epub"

    def patch(f):
        f["toc.ncx"] = f["toc.ncx"].replace(b"A.xhtml", b"missing.xhtml")

    rewrite(src, broken, patch)
    out = tmp_path / "out.epub"
    with pytest.raises(ReviewRequired):
        qualify(broken, out)
    assert not out.exists()


@java
@pytest.mark.parametrize("file", ["styled.doc", "raw.doc"])
def test_checked_doc(tmp_path, file):
    book = extract(
        Path("tests/fixtures") / file, language="en", author="Lee", title="Harbour"
    )
    report = convert(book, "preserve", tmp_path / "doc.epub")
    assert report["sourceFormat"] == "doc" and report["checks"][0]["passed"]


def test_wrong_reference(tmp_path):
    book = rich(tmp_path)
    book.toc[0].target = "missing"
    with pytest.raises(ValueError, match="Missing reference"):
        Book.model_validate_json(book.model_dump_json())


def test_missing_image_entry(tmp_path):
    from backend.quality import archive, repair

    path = tmp_path / "original.epub"
    build(rich(tmp_path), "classic", path)
    data, opf, _ = archive(path)
    xml = ET.fromstring(data[opf])
    entry = xml.find(".//{*}item[@media-type='image/png']")
    entry.getparent().remove(entry)
    data[opf] = ET.tostring(xml)
    changes = repair(data, opf, path)
    assert len(changes) == 1 and changes[0].startswith("Register referenced image")
    assert not repair(data, opf, path)


def test_archive_boundary(tmp_path):
    from backend.quality import archive

    path = tmp_path / "unsafe.epub"
    with ZipFile(path, "x") as z:
        z.writestr("../bad.txt", "test")
    with pytest.raises(ValueError, match="unsafe"):
        archive(path)


def test_asset_roundtrip(tmp_path):
    b = rich(tmp_path)
    restored = Book.restore(b.model_dump_json(), b._files)
    build(restored, "modern", tmp_path / "roundtrip.epub")
    compare(b, tmp_path / "roundtrip.epub", "modern")
    with pytest.raises(ValueError, match="resource"):
        Book.restore(b.model_dump_json(), {})


def test_template_baselines():
    import json

    folder = Path("backend/templates")
    for template in ("classic", "modern", "elegant"):
        directory = folder / template
        assert (
            json.loads((directory / "config.json").read_text(encoding="utf-8-sig"))[
                "id"
            ]
            == template
        )
        with Image.open(directory / "preview.png") as image:
            assert image.width == 420


def test_bookmark_link(tmp_path):
    d = Document()
    p = d.add_heading("Anchor", 1)
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:name"), "target")
    start.set(qn("w:id"), "1")
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), "1")
    p._p.append(start)
    p._p.append(end)
    p = d.add_paragraph()
    link = OxmlElement("w:hyperlink")
    link.set(qn("w:anchor"), "target")
    link.append(p.add_run("Back")._r)
    p._p.append(link)
    d.save(tmp_path / "a.docx")
    b = extract(tmp_path / "a.docx", language="en", title="Book", author="Lee")
    assert b.sections[0].blocks[1].runs[0].target == "b1"


@java
def test_repair_disabled(tmp_path):
    src = tmp_path / "broken.epub"
    epub2(src)
    out = tmp_path / "result.epub"
    with pytest.raises(ReviewRequired) as err:
        qualify(src, out, auto=False)
    assert not err.value.report["repairs"] and not out.exists()
