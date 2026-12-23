"""Text repair and page graphics in reflowable PDF conversion."""

import pytest
from reportlab.lib.utils import ImageReader

from backend.pdf import reflow
from backend.pdf.hyphens import Joiner
from backend.pdf.reflow import assemble, extract_pdf, read_pages, same_words
from backend.pdf.source import open_pdf
from backend.reasons import Refusal
from examples.pdf_samples import canvas, raster


def prose(c, lines, top=480):
    c.setFont("Helvetica", 12)
    for i, line in enumerate(lines):
        c.drawString(35, top - 15 * i, line)


def read(path, **options):
    return extract_pdf(path, language="en", **options)


def texts(book):
    return ["".join(r.text or "\n" for r in b.runs) for b in book.blocks()]


def test_hyphens_and_page_breaks(tmp_path):
    path = tmp_path / "flow.pdf"
    c = canvas(path)
    prose(
        c,
        [
            "It was an extra-",
            "ordinary, well-",
            "known harbour in the Anglo-",
            "Saxon town, and Mr Harring-",
            "bourne walked along the wall as far as the very old light",
        ],
    )
    c.showPage()
    prose(c, ["and stopped there.", "", "“Listen,” she said."])
    c.showPage()
    prose(c, ["A new paragraph starts here."])
    c.save()
    book, stats = read(path)
    assert texts(book) == [
        (
            "It was an extraordinary, well-known harbour in the Anglo-Saxon town, and "
            "Mr Harringbourne walked along the wall as far as the very old light and "
            "stopped there."
        ),
        "“Listen,” she said.",
        "A new paragraph starts here.",
    ]
    assert (stats["hyphens"], stats["joinedPages"]) == (2, 1)


def test_hyphen_across_pages(tmp_path):
    path = tmp_path / "split.pdf"
    c = canvas(path)
    prose(c, ["The old photo-"])
    c.showPage()
    prose(c, ["graphs were gone."])
    c.save()
    book, _ = read(path)
    assert texts(book) == ["The old photographs were gone."]


@pytest.mark.parametrize(
    "left,right,choice",
    [
        ("extra-", "ordinary", "join"),
        ("colour\u00ad", "ful", "join"),
        ("neigh-", "bours", "join"),
        ("EXTRA-", "ORDINARY", "join"),
        ("well-", "known", "keep"),
        ("old-", "fashioned", "keep"),
        ("mother-in-", "law", "keep"),
        ("1990-", "1995", "keep"),
        ("Anglo-", "Saxon", "keep"),
        ("co-", "op", "keep"),
        ("wait", "here", None),
        ("-", "here", None),
    ],
)
def test_hyphen_choice(left, right, choice):
    assert Joiner("en-GB", ["co-op"]).decide(left, right) == choice


def test_word_check_allows_only_counted_hyphens():
    assert same_words("extra-ordinary", "extraordinary", 1)
    assert not same_words("extra-ordinary", "extraordinary", 0)
    assert not same_words("extra-ordinary", "extra-ordinar", 1)
    assert not same_words("a-b", "ab", 2)


def test_changing_headers_share_a_place(tmp_path):
    path = tmp_path / "headers.pdf"
    c = canvas(path)
    for i in range(8):
        c.setFont("Helvetica", 9)
        c.drawString(35, 535, f"{i + 1}   THE HARBOUR" if i % 2 else f"PART {i // 3}")
        c.drawCentredString(210, 20, f"– {i + 1} –")
        prose(c, [f"Sentence number {i + 1} stands here.", "It ends."])
        c.showPage()
    c.save()
    with open_pdf(path, language="en", title="T", author="A") as (pdf, _, src, meta):
        reading = read_pages(pdf, src, meta)
    kept, _ = assemble(reading, False)
    trimmed, stats = assemble(reading, True)
    assert stats["running"] == {
        "pages": 8,
        "example": stats["running"]["example"],
        "numbers": True,
    }
    assert "THE HARBOUR" in " ".join(texts(kept))
    assert texts(trimmed) == [
        f"Sentence number {i + 1} stands here. It ends." for i in range(8)
    ]
    # Shared ids let a chapter choice survive switching header removal.
    assert {b.id for b in trimmed.blocks()} - {
        b.id.replace("section-", "b") for b in kept.blocks()
    } <= {b.id for b in trimmed.blocks() if b.id.startswith("section-")}


def test_links_marks_and_decoration(tmp_path):
    path = tmp_path / "marks.pdf"
    c = canvas(path)
    width = c.stringWidth
    prose(c, ["Visit our site today.", "This is firm.", "This is wrong."])
    start = 35 + width("Visit our ", "Helvetica", 12)
    c.linkURL(
        "https://example.org/a?b=1",
        (start, 477, start + width("site", "Helvetica", 12), 490),
        relative=0,
    )
    c.line(start, 478, start + width("site", "Helvetica", 12), 478)
    start = 35 + width("This is ", "Helvetica", 12)
    c.line(start, 463.5, start + width("firm.", "Helvetica", 12), 463.5)
    c.line(start, 453.5, start + width("wrong.", "Helvetica", 12), 453.5)
    c.setFillGray(0.9)
    c.rect(30, 380, 300, 40, fill=1)
    c.setFillGray(0)
    prose(c, ["A shaded note."], top=395)
    c.line(35, 350, 385, 350)
    prose(c, ["After the rule."], top=320)
    c.save()
    book, stats = read(path)
    runs = [r for b in book.blocks() for r in b.runs]
    assert [(r.text, r.href) for r in runs if r.href] == [
        ("site", "https://example.org/a?b=1")
    ]
    assert [(r.text.strip(), r.marks) for r in runs if r.marks] == [
        ("firm.", ["underline"]),
        ("wrong.", ["strike"]),
    ]
    assert texts(book)[-2:] == ["A shaded note.", "After the rule."]
    assert not book.assets and not stats["imagePages"]
    assert "rules_omitted" in {w.code for w in book.warnings}


def test_ruled_table(tmp_path):
    from backend.epub import build, compare

    path = tmp_path / "table.pdf"
    c = canvas(path)
    prose(c, ["Before the table."])
    c.grid([35, 135, 235, 335], [300, 330, 360, 390])
    c.setStrokeGray(1)
    c.setStrokeGray(0)
    c.setFont("Helvetica-Bold", 12)
    for x, value in zip((40, 140, 240), ("Port", "Depth", "Light"), strict=True):
        c.drawString(x, 370, value)
    c.setFont("Helvetica", 12)
    for y, row in ((340, ("North", "12", "Yes")), (310, ("South", "9", ""))):
        for x, value in zip((40, 140, 240), row, strict=True):
            c.drawString(x, y, value)
    prose(c, ["After the table."], top=270)
    c.save()
    book, _ = read(path)
    table = next(b for b in book.blocks() if b.type == "table")
    assert [
        ["".join(r.text for r in cell.blocks[0].runs) for cell in row]
        for row in table.rows
    ] == [["Port", "Depth", "Light"], ["North", "12", "Yes"], ["South", "9", ""]]
    assert [cell.header for cell in table.rows[0]] == [True] * 3
    assert not table.rows[1][0].header
    assert texts(book)[0] == "Before the table."
    assert texts(book)[-1] == "After the table."
    for mode in ("preserve", "classic"):
        build(book, mode, tmp_path / f"{mode}.epub")
        compare(book, tmp_path / f"{mode}.epub", mode)


def test_merged_cells(tmp_path):
    path = tmp_path / "merged.pdf"
    c = canvas(path)
    c.rect(35, 300, 200, 60)
    c.line(35, 330, 235, 330)
    c.line(135, 300, 135, 330)
    prose(c, ["Both columns"], top=340)
    prose(c, ["Left"], top=310)
    c.drawString(140, 310, "Right")
    c.save()
    table = next(b for b in read(path)[0].blocks() if b.type == "table")
    assert [[c.colSpan for c in row] for row in table.rows] == [[2], [1, 1]]


def test_one_complex_page_becomes_a_picture(tmp_path, monkeypatch):
    path = tmp_path / "complex.pdf"
    c = canvas(path)
    prose(c, ["The first page flows."])
    c.showPage()
    c.drawString(20, 400, "left")
    c.drawString(270, 400, "right")
    c.showPage()
    prose(c, ["The third page flows."])
    c.save()
    book, stats = read(path)
    assert stats["imagePages"] == [2]
    assert [b.type for b in book.blocks()] == ["paragraph", "image", "paragraph"]
    assert book.assets[0].alt == "Page 2 of the original, shown as a picture"
    assert "image_pages" in {w.code for w in book.warnings}


def test_mostly_complex_book_is_refused(tmp_path):
    path = tmp_path / "all.pdf"
    c = canvas(path)
    for _ in range(4):
        c.drawString(20, 400, "left")
        c.drawString(270, 400, "right")
        c.showPage()
    prose(c, ["One page flows."])
    c.save()
    with pytest.raises(Refusal) as stop:
        read(path)
    assert stop.value.code == "pdf_complex"


def test_drawing_kept_as_picture(tmp_path):
    path = tmp_path / "drawing.pdf"
    c = canvas(path)
    prose(c, ["Above the drawing."])
    c.circle(200, 300, 60, fill=1)
    prose(c, ["Below the drawing."], top=180)
    c.save()
    book, stats = read(path)
    assert [b.type for b in book.blocks()] == ["paragraph", "image", "paragraph"]
    assert not stats["imagePages"]


def test_text_over_drawing_keeps_the_page(tmp_path):
    path = tmp_path / "label.pdf"
    c = canvas(path)
    prose(c, ["A plain page."])
    c.showPage()
    c.circle(200, 300, 60)
    c.drawString(180, 300, "Label")
    c.save()
    assert read(path)[1]["imagePages"] == [2]


def test_numbered_steps_stay_apart(tmp_path):
    path = tmp_path / "steps.pdf"
    c = canvas(path)
    for i in range(3):
        c.drawString(35, 400 - 15 * i, f"{i + 1}.")
        c.drawString(62, 400 - 15 * i, f"Step {i + 1}")
    c.save()
    assert texts(read(path)[0]) == ["1. Step 1", "2. Step 2", "3. Step 3"]


def test_missing_language_data_affects_only_scans(tmp_path, monkeypatch):
    path = tmp_path / "scan.pdf"
    c = canvas(path)
    prose(c, ["The first page has text."])
    c.showPage()
    c.drawImage(ImageReader(raster(["A scanned line."])), 0, 0, 420, 560)
    c.save()

    def missing(*args):
        raise Refusal("pdf_ocr_language")

    monkeypatch.setattr(reflow, "recognize", missing)
    assert read(path)[1]["imagePages"] == [2]


def test_open_table_is_not_read_as_columns(tmp_path):
    path = tmp_path / "open.pdf"
    c = canvas(path)
    prose(c, ["A plain page."])
    c.showPage()
    for i in range(5):
        c.drawString(35, 400 - 20 * i, f"Port number {i}")
        c.drawString(260, 400 - 20 * i, f"Depth {i}")
    c.line(35, 393, 380, 393)
    c.save()
    assert read(path)[1]["imagePages"] == [2]
