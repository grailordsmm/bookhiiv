"""Independent source inventories for the local Phase 8 profiles."""

import json
import os
from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from PIL import Image, ImageChops
from reportlab.lib.utils import ImageReader

from backend.model import Book
from backend.pdf import reflow
from backend.pdf.fixed import build_fixed, verify_fixed
from backend.pdf.layout import Word
from backend.pdf.source import open_pdf, render
from examples.pdf_samples import canvas, generate, raster


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pdf")
    generate(folder)
    return folder


def read(path, **kwargs):
    return reflow.extract_pdf(path, language="en", **kwargs)


def texts(book):
    return ["".join(r.text for r in b.runs) for b in book.blocks()]


def forbid(*args, **kwargs):
    pytest.fail("Unexpected OCR")


def test_native(corpus, monkeypatch):
    monkeypatch.setattr(reflow, "recognize", forbid)
    source = corpus / "novel.pdf"
    raw = source.read_bytes()
    intact, report = read(source)
    assert len(report["runningMatter"]) == 6
    assert texts(intact).count("THE SOUNDING LINE") == 3
    book, report = read(source, remove_running=True)
    assert [n.label for n in book.toc] == [
        "Chapter 1 - North",
        "Chapter 2 - South",
        "Chapter 3 - West",
    ]
    assert texts(book).count("The bell rang twice.") == 3
    assert (
        texts(book).count(
            "At first light the keeper opened the door and listened to the sea."
        )
        == 3
    )
    assert all(
        b.runs[0].marks == ["italic"]
        for b in book.blocks()
        if b.runs[0].text == "Listen."
    )
    assert len(texts(book)) == 12 and report["ocrPages"] == []
    assert all(b.bounds.page in {1, 2, 3} for b in book.blocks())
    assert Book.restore(book.model_dump_json(), {}).model_dump() == book.model_dump()
    assert source.read_bytes() == raw


def test_column_order(corpus):
    book, report = read(corpus / "columns.pdf")
    assert report["columns"] == [1]
    assert texts(book) == [
        "Left passage one. Left passage two. Left passage three.",
        "Right passage one. Right passage two. Right passage three.",
    ]


def test_ambiguous(corpus):
    path = corpus / "uncertain.pdf"
    c = canvas(path)
    c.drawString(20, 400, "left")
    c.drawString(270, 400, "right")
    c.save()
    with pytest.raises(ValueError, match="fixed layout"):
        read(path)


def test_mixed(corpus):
    book, report = read(corpus / "mixed.pdf")
    assert report["ocrPages"] == [2, 3] and report["ocrRegions"] == 2
    assert report["ocrWords"] == 12
    assert texts(book) == [
        "First page has real text.",
        "The tide is rising.",
        "A boat comes home.",
        "Native heading above a scanned region.",
        "The lamp burns bright.",
        "End of the log.",
    ]


def test_scan(corpus):
    book, report = read(corpus / "scanned.pdf")
    assert report["nativeWords"] == 0 and report["ocrRegions"] == 1
    assert texts(book) == ["The tide is rising.", "A boat comes home."]
    assert any(w.code == "ocr_review" for w in book.warnings)


def test_uncertain_ocr(corpus, monkeypatch):
    monkeypatch.setattr(
        reflow,
        "recognize",
        lambda *args: [Word("Unsure", 15, 25, 40, 35, 10, confidence=41)],
    )
    book, report = read(corpus / "scanned.pdf")
    assert report["uncertainWords"] == [
        {"page": 1, "xPt": 15, "yPt": 25, "confidence": 41}
    ]
    assert texts(book) == ["Unsure"]


def test_existing_layer(corpus, monkeypatch):
    monkeypatch.setattr(reflow, "recognize", forbid)
    path = corpus / "layer.pdf"
    c = canvas(path)
    c.drawImage(raster(["Existing text is here."]), 0, 0, 420, 560)
    c.setFont("Helvetica", 17)
    t = c.beginText(25, 510)
    t.setTextRenderMode(3)
    t.textLine("Existing text is here.")
    c.drawText(t)
    c.save()
    book, report = read(path)
    assert texts(book) == ["Existing text is here."] and report["ocrPages"] == []


def test_illustration(corpus, monkeypatch):
    monkeypatch.setattr(reflow, "recognize", forbid)
    path = corpus / "small.pdf"
    c = canvas(path)
    c.drawString(30, 400, "A small diagram.")
    c.drawImage(ImageReader(Image.new("RGB", (100, 100), "navy")), 40, 240, 100, 100)
    c.save()
    book, report = read(path)
    assert len(book.assets) == 1 and report["ocrRegions"] == 0
    assert book.sections[0].blocks[1].type == "image"


def test_missing_model(corpus, monkeypatch, tmp_path):
    monkeypatch.setenv("BOOKHIIV_TESSDATA", str(tmp_path))
    with pytest.raises(ValueError, match="language data"):
        read(corpus / "scanned.pdf")


def test_ocr_runtime_failure(corpus, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("Cannot initialize Tesseract")

    monkeypatch.setattr("backend.pdf.reflow.recognize", unavailable)
    with pytest.raises(ValueError, match="OCR failed on page 1"):
        read(corpus / "scanned.pdf")


def test_input_limits(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not PDF")
    with pytest.raises(ValueError, match="Expected"):
        read(path)
    path.write_bytes(b"%PDF-1.7\nbad")
    with pytest.raises(ValueError, match="unlocked"):
        read(path)


@pytest.mark.parametrize("name", ["illustrated", "mixed"])
def test_fixed_geometry(corpus, name, tmp_path, monkeypatch):
    monkeypatch.setattr(reflow, "recognize", forbid)
    dest = tmp_path / "layout.epub"
    with open_pdf(corpus / (name + ".pdf"), language="en") as (pdf, _, src, meta):
        frames = build_fixed(pdf, meta, dest)
        verify_fixed(dest, frames)
        assert len(frames) == len(src.pages)
        with ZipFile(dest) as z:
            for i, frame in enumerate(frames):
                original = render(pdf, i, 2)
                packaged = Image.open(BytesIO(z.read(f"EPUB/images/page-{i + 1}.png")))
                assert packaged.size == (frame.width, frame.height) == original.size
                assert ImageChops.difference(original, packaged).getbbox() is None
                assert ET.fromstring(z.read(f"EPUB/page-{i + 1}.xhtml")).find(
                    ".//{*}img"
                ).get("width") == str(original.width)


@pytest.mark.skipif(not os.getenv("EPUBCHECK_JAR"), reason="Java integration")
@pytest.mark.parametrize(
    ("layout", "name"),
    [("fixed", "illustrated"), ("reflowable", "mixed"), ("reflowable", "novel")],
)
def test_pdf_cli(layout, name, tmp_path, corpus, capsys, monkeypatch):
    from backend.__main__ import main

    dest = tmp_path / "converted.epub"
    args = [
        "bookhiiv",
        str(corpus / (name + ".pdf")),
        str(dest),
        "--language",
        "en",
        "--layout",
        layout,
    ]
    if layout == "reflowable":
        args += ["--design", "classic"]
    monkeypatch.setattr("sys.argv", args)
    main()
    result = json.loads(capsys.readouterr().out)
    assert result.get("analysis", result)["pdfEngine"] == "docling-parse"
    assert result["layout"] == layout and result["epubcheck"] == "passed"
    assert result["checks"][-1]["messages"] == []
    assert dest.exists()


def test_partial_layer(corpus):
    path = corpus / "partial.pdf"
    c = canvas(path)
    c.drawImage(
        raster(["Existing text is here.", "Another sentence remains."]), 0, 0, 420, 560
    )
    c.setFont("Helvetica", 17)
    t = c.beginText(25, 510)
    t.setTextRenderMode(3)
    t.textLine("Existing text is here.")
    c.drawText(t)
    c.save()
    book, stats = read(path)
    assert texts(book) == ["Existing text is here.", "Another sentence remains."]
    assert stats["ocrPages"] == [1] and stats["ocrWords"] == 3


def test_layout_review_preserves_inventory(corpus, monkeypatch):
    monkeypatch.setenv("BOOKHIIV_DOCLING_ARTIFACTS", "local")
    monkeypatch.setattr("backend.pdf.review.check_order", lambda *_: "disagreement")
    book, stats = read(corpus / "columns.pdf")
    assert stats["layoutReview"] == [{"page": 1, "status": "disagreement"}]
    assert any(w.code == "layout_review" for w in book.warnings)
    assert texts(book)[0] == "Left passage one. Left passage two. Left passage three."


def test_locked_pdf_rejected(corpus, tmp_path):
    from pypdf import PdfWriter

    locked = tmp_path / "locked.pdf"
    writer = PdfWriter(clone_from=corpus / "novel.pdf")
    writer.encrypt("test")
    writer.write(locked)
    with pytest.raises(ValueError, match="unlocked"):
        read(locked)


def test_print_openers_and_repeated_folios(tmp_path):
    path = tmp_path / "print.pdf"
    c = canvas(path)
    c.drawImage(ImageReader(Image.new("RGB", (50, 80), "navy")), 0, 0, 420, 560)
    c.showPage()
    c.showPage()
    for i in range(6):
        c.setFont("Helvetica", 9)
        c.drawString(42, 530, f"{i + 1} | Writer" if i % 2 else f"Title | {i + 1}")
        c.setFont("Helvetica-Oblique", 13)
        c.drawCentredString(210, 450, f"Chapter {i + 1}")
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(210, 416, "The Crossing")
        c.setFont("Helvetica", 13)
        c.drawString(40, 350, "The river was quiet.")
        c.line(40, 300, 200, 300)
        c.showPage()
    c.save()
    original, stats = read(path)
    assert len(stats["runningMatter"]) == 6
    assert "Title | 1" in texts(original)
    book, stats = read(path, remove_running=True)
    assert stats["blankPages"] == [2]
    assert book.metadata.coverAssetId == book.assets[0].id
    assert book.assets[-1].decorative
    assert [node.label for node in book.toc] == ["Cover"] + [
        f"Chapter {i + 1} The Crossing" for i in range(6)
    ]
    assert texts(book).count("The river was quiet.") == 6
    assert not any("|" in text for text in texts(book))


def test_raised_ordinal(tmp_path):
    path = tmp_path / "ordinal.pdf"
    c = canvas(path)
    c.setFont("Helvetica", 14)
    c.drawString(35, 320, "The 21")
    end = 35 + c.stringWidth("The 21", "Helvetica", 14)
    c.setFont("Helvetica", 8)
    c.drawString(end, 325, "st")
    c.setFont("Helvetica", 14)
    c.drawString(end + 10, 320, "century")
    c.save()
    book, _ = read(path)
    assert texts(book) == ["The 21st century"]
    assert any(
        r.text == "st" and "superscript" in r.marks
        for b in book.blocks()
        for r in b.runs
    )


def test_fixed_lowers_quality_until_it_fits(corpus, tmp_path, monkeypatch):
    from backend.pdf import fixed as module
    from backend.reasons import Refusal

    calls = []

    def build(pdf, meta, dest, *, dpi, quality):
        calls.append((dpi, quality))
        if dpi > 108:
            dest.touch()
            raise Refusal("fixed_too_large")
        return build_fixed(pdf, meta, dest, dpi=dpi, quality=quality)

    monkeypatch.setattr(module, "build_fixed", build)
    monkeypatch.setattr(
        module, "qualify", lambda src, out, *, verify, **_: verify(src) or {"gates": {}}
    )
    options = {"title": "Tide", "author": "Lee", "language": "en"}
    result = module.fixed(corpus / "illustrated.pdf", tmp_path / "a.epub", **options)
    assert (result["dpi"], result["imageQuality"]) == (108, 85)
    assert any("compressed" in w for w in result["warnings"])
    monkeypatch.setattr(module, "LIMIT", 10)
    monkeypatch.setattr(module, "build_fixed", build_fixed)
    with pytest.raises(Refusal) as caught:
        module.fixed(corpus / "illustrated.pdf", tmp_path / "b.epub", **options)
    assert caught.value.code == "fixed_too_large"


def test_reduced_fixed_resolution(corpus, tmp_path):
    dest = tmp_path / "small.epub"
    with open_pdf(corpus / "novel.pdf", language="en") as (pdf, _, src, meta):
        frames = build_fixed(pdf, meta, dest, dpi=108)
        assert len(frames) == len(src.pages)
        assert (frames[0].width, frames[0].height) == (630, 840)
        verify_fixed(dest, frames)
        with pytest.raises(ValueError, match="resolution"):
            build_fixed(pdf, meta, tmp_path / "invalid.epub", dpi=0)


def test_justified_print_paragraph_break():
    from backend.pdf.layout import Line, continuation

    a = Line(1, [Word("Heading", 40, 100, 116, 113, 13, "Helvetica-Bold")])
    b = Line(1, [Word("Opening", 40, 115, 90, 128, 13)])
    assert continuation(a, b)
    assert not continuation(a, b, 324)
    a.words[0].right = 364
    assert continuation(a, b, 324)


def test_title_art_and_imprint(tmp_path):
    path = tmp_path / "front.pdf"
    c = canvas(path)
    for x in range(110, 300, 10):
        c.rect(x, 430, 4, 24, stroke=0, fill=1)
    c.drawCentredString(210, 350, "A subtitle")
    c.showPage()
    c.drawString(40, 250, "Copyright 2026")
    c.drawString(40, 220, "Edition")
    c.drawString(240, 220, "Digital")
    c.save()
    book, _ = read(path)
    assert [n.label for n in book.toc] == ["Title page", "Copyright"]
    assert len(book.assets) == 1
    assert texts(book) == ["", "A subtitle", "Copyright 2026", "Edition Digital"]
    assert any(w.code == "title_art" for w in book.warnings)


def test_read_only_spine_audit(corpus, tmp_path):
    from backend.epub import build
    from examples.audit_outputs import compare_spines

    book, _ = read(corpus / "novel.pdf", remove_running=True)
    original = tmp_path / "original.epub"
    candidate = tmp_path / "candidate.epub"
    build(book, "classic", original)
    before = original.read_bytes()
    book.sections[-1].blocks[-1].runs[0].text = "Changed passage"
    build(book, "modern", candidate)
    rows = compare_spines(original, candidate)
    assert [row["normalizedMatch"] for row in rows] == [True, True, False]
    assert "Changed passage" not in json.dumps(rows)
    assert original.read_bytes() == before


def test_illustrated_opener_and_ruled_folios(tmp_path, monkeypatch):
    from backend.epub import build, compare

    monkeypatch.setattr(reflow, "recognize", forbid)
    source = tmp_path / "illustrated.pdf"
    c = canvas(source)
    c.setFont("Helvetica", 24)
    c.drawCentredString(210, 480, "A STORY")
    c.drawImage(ImageReader(Image.new("RGB", (300, 260), "navy")), 60, 160, 300, 260)
    c.showPage()
    for n in range(2, 5):
        c.drawString(35, 530, str(n))
        c.drawCentredString(210, 530, "Running title")
        c.line(35, 525, 385, 525)
        c.drawString(35, 485, "An ordinary paragraph.")
        c.showPage()
    c.save()
    intact, _ = read(source)
    assert sum("Running title" in t for t in texts(intact)) == 3
    book, report = read(source, remove_running=True)
    assert texts(book) == ["A STORY", ""] + ["An ordinary paragraph."] * 3
    assert len(book.assets) == 1 and not report["ocrPages"]
    path = tmp_path / "story.epub"
    build(book, "preserve", path)
    compare(book, path, "preserve")
    with ZipFile(path) as z:
        body = ET.fromstring(z.read("EPUB/chapter-1.xhtml")).find("{*}body")
        assert body[0].get("class") == "chapter-title"
        assert all("id" not in el.attrib for el in body)
        assert len({el.get("class") for el in body[2:]}) == 1
        assert b"overflow-wrap: anywhere" in z.read("EPUB/style.css")


def test_quote_restoration_requires_matching_context():
    words = [Word("It's", 0, 0, 20, 10, 10), Word("late.", 25, 0, 40, 10, 10)]
    reflow.restore_quotes(words, "It\u2019s early.")
    assert words[0].text == "It's"
    reflow.restore_quotes(words, "It\u2019s late.")
    assert words[0].text == "It\u2019s"


def test_publication_rows_and_edition_cells(tmp_path):
    from backend.epub import EP, build, compare

    path = tmp_path / "edition.pdf"
    c = canvas(path)
    for y, line in [
        (480, "The Lighthouse"),
        (466, "Copyright 2026 by A Writer"),
        (440, "Website: www. example.org"),
        (426, "Email: press@example.org"),
        (390, "ISBN-13: 978-0-306-40615-7 [Print]"),
        (376, "978-0-306-40616-4 [Digital]"),
        (340, "Rev. date: May 2026"),
    ]:
        c.drawString(35, y, line)
    c.save()
    book, _ = read(path)
    target = tmp_path / "editions.epub"
    build(book, "preserve", target)
    compare(book, target, "preserve")
    with ZipFile(target) as z:
        body = ET.fromstring(z.read("EPUB/copyright.xhtml")).find("{*}body")
        assert body.get(f"{{{EP}}}type") == "copyright-page"
        assert len(body.findall(".//{*}br")) == 2
        assert "www.example.org" in "".join(body.itertext())
        rows = body.findall("./{*}table/{*}tr")
        assert [["".join(c.itertext()).strip() for c in row] for row in rows] == [
            ["ISBN-13:", "978-0-306-40615-7", "[Print]"],
            ["", "978-0-306-40616-4", "[Digital]"],
        ]
        assert body[-1].get("class") == "revision"
        opf = ET.fromstring(z.read("EPUB/content.opf"))
        assert opf.get("version") == "3.0"
        assert opf.find(".//{*}identifier").get("id") == opf.get("unique-identifier")
        assert opf.find(".//{*}meta[@property='dcterms:modified']") is not None


def test_preserve_first_line_inset(tmp_path):
    from backend.epub import css

    path = tmp_path / "inset.pdf"
    c = canvas(path)
    c.drawString(
        52, 480, "The first line starts well inside the left margin of this page"
    )
    c.drawString(35, 466, "and the continuation returns to the normal left edge.")
    c.save()
    book, _ = read(path)
    assert book.sections[0].blocks[0].style == "indented"
    assert "text-indent:1.5em" in css(book, "preserve")


def test_preserve_title_lines_and_closing_rule(tmp_path):
    path = tmp_path / "typography.pdf"
    c = canvas(path)
    for x in range(110, 300, 10):
        c.rect(x, 430, 4, 24, stroke=0, fill=1)
    c.drawCentredString(210, 390, "The first line")
    c.drawCentredString(210, 375, "and the second")
    c.drawCentredString(210, 215, "The Writer")
    c.showPage()
    c.setFont("Helvetica", 22)
    c.drawCentredString(210, 460, "Chapter 1")
    c.setFont("Helvetica", 12)
    c.drawString(35, 345, "The last paragraph before a closing ornament.")
    c.line(120, 315, 300, 315)
    c.save()
    book, _ = read(path)
    assert texts(book)[1:3] == ["The first line and the second", "The Writer"]
    assert [b.style for b in book.sections[-1].blocks[-2:]] == ["compact", "ornament"]
