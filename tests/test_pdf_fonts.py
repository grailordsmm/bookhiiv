"""Synthetic, locally authored outlines for Preserve font qualification."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend.epub import build, compare
from backend.model import Book
from backend.pdf.fonts import SkipFont, recover
from backend.pdf.reflow import extract_pdf
from examples.pdf_samples import canvas


def program(cff, flags=8):
    fb = FontBuilder(1000, isTTF=not cff)
    glyphs = {}
    for name in [".notdef", "A", "B", "space"]:
        pen = T2CharStringPen(600, None) if cff else TTGlyphPen(None)
        if name != "space":
            pen.moveTo((20, 0))
            pen.lineTo((200, 600))
            pen.lineTo((450, 0))
            pen.closePath()
        glyphs[name] = pen.getCharString() if cff else pen.glyph()
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({65: "A", 66: "B", 32: "space"})
    if cff:
        fb.setupCFF("Sample", {"PostScript": f"/FSType {flags} def"}, glyphs, {})
    else:
        fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g: (600, 20) for g in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable(
        {"familyName": "Sample", "styleName": "Regular", "psName": "Sample"}
    )
    fb.setupOS2(fsType=flags)
    fb.setupPost()
    buf = BytesIO()
    fb.save(buf)
    stream = DecodedStreamObject()
    if cff:
        stream[NameObject("/Subtype")] = NameObject("/Type1C")
        stream.set_data(TTFont(buf).getTableData("CFF "))
    else:
        stream.set_data(buf.getvalue())
    return stream


@pytest.mark.parametrize("cff", [True, False])
def test_embedded_font_roundtrip(tmp_path, cff):
    path = tmp_path / "text.pdf"
    c = canvas(path)
    c.drawString(35, 420, "AB AB")
    c.save()
    writer = PdfWriter(clone_from=PdfReader(path))
    f = writer.pages[0]["/Resources"]["/Font"]["/F1"]
    desc = DictionaryObject()
    desc[NameObject("/FontFile3" if cff else "/FontFile2")] = writer._add_object(
        program(cff)
    )
    f[NameObject("/FontDescriptor")] = writer._add_object(desc)
    source = tmp_path / "embedded.pdf"
    writer.write(source)
    b, _ = extract_pdf(source, language="en")
    assert len(b.fonts) == 1
    face = b.fonts[0]
    assert face.key and face.key.endswith(".otf" if cff else ".ttf")
    with pytest.raises(ValueError, match="Missing or changed"):
        Book.restore(b.model_dump_json(), {})
    restored = Book.restore(b.model_dump_json(), b._files)
    for mode in ("classic", "modern", "elegant", "preserve"):
        dest = tmp_path / (mode + ".epub")
        build(restored, mode, dest)
        compare(restored, dest, mode)
        with ZipFile(dest) as z:
            keys = [n for n in z.namelist() if n.startswith("EPUB/fonts/")]
            assert len(keys) == (mode == "preserve")
            assert (b"@font-face" in z.read("EPUB/style.css")) == (mode == "preserve")
            if mode == "preserve":
                font = TTFont(BytesIO(z.read(keys[0])))
                assert font["OS/2"].fsType == 8
                assert set(font.getBestCmap()) >= {65, 66}
    restored._files[face.key] = b"bad"
    with pytest.raises(ValueError, match="Font mismatch"):
        compare(restored, dest, "preserve")


@pytest.mark.parametrize("cff", [True, False])
def test_rejected_font_programs(cff):
    face = ("Sample", 400, False)
    for flags in (2, 4, 6, 256, 512):
        with pytest.raises(SkipFont, match="permission"):
            recover(program(cff, flags), face, {"A"})
    with pytest.raises(SkipFont, match="coverage"):
        recover(program(cff, 0), face, {"C"})


def test_chapter_label_uses_its_own_family(tmp_path):
    from backend.pdf.fonts import required_faces

    source = tmp_path / "part.pdf"
    c = canvas(source)
    c.setFont("Times-Italic", 20)
    c.drawCentredString(210, 430, "Part I")
    c.setFont("Helvetica-Bold", 24)
    c.drawCentredString(210, 395, "The Start")
    c.save()
    b, _ = extract_pdf(source, language="en")
    faces = required_faces(b)
    assert faces["Times", 400, True] == set("PartI")
    assert faces["Helvetica", 700, False] == set("THESTART")
    assert all(f.reason and not f.key for f in b.fonts)
