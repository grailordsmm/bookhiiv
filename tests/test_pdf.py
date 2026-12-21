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
                packaged = Image.open(BytesIO(z.read(f"EPUB/page{i + 1}.png")))
                assert packaged.size == (frame.width, frame.height) == original.size
                assert ImageChops.difference(original, packaged).getbbox() is None
                assert ET.fromstring(z.read(f"EPUB/page{i + 1}.xhtml")).find(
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
