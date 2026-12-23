"""Word features beyond plain text convert to simpler forms, with a notice."""

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import parse_xml
from PIL import Image

from backend.epub import build, compare
from backend.reasons import Refusal
from backend.word import extract

NS = " ".join(
    f'xmlns:{k}="{v}"'
    for k, v in {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
        "v": "urn:schemas-microsoft-com:vml",
    }.items()
)


def element(xml):
    head, rest = (
        xml.split(">", 1)
        if not xml.split(">", 1)[0].endswith("/")
        else (
            xml[:-2],
            None,
        )
    )
    return parse_xml(f"{head} {NS}/>" if rest is None else f"{head} {NS}>{rest}")


def convert(tmp_path, *paragraphs):
    doc = Document()
    doc.add_paragraph("Before.")
    body = doc.element.body
    for xml in paragraphs:
        body.insert(len(body) - 1, element(xml))
    doc.add_paragraph("After.")
    path = tmp_path / "book.docx"
    doc.save(path)
    return checked(path, tmp_path)


def checked(path, tmp_path):
    book = extract(path, title="Tide", author="Lee", language="en")
    for template in ("preserve", "classic"):
        out = tmp_path / f"{template}.epub"
        build(book, template, out)
        compare(book, out)
    text = " ".join("".join(r.text or " " for r in b.runs) for b in book.blocks())
    return book, text, {w.code for w in book.warnings}


@pytest.mark.parametrize(
    "xml,kept,lost,code",
    [
        (
            '<w:p><w:r><w:t xml:space="preserve">One </w:t></w:r><w:ins w:id="1" w:author="A"><w:r><w:t>new</w:t></w:r></w:ins><w:del w:id="2" w:author="A"><w:r><w:delText>old</w:delText></w:r></w:del></w:p>',
            "One new",
            "old",
            "changed_revisions",
        ),
        (
            '<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>Remark</w:t></w:r><w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p>',
            "Remark",
            None,
            "changed_comments",
        ),
        (
            "<w:p><m:oMath><m:r><m:t>a+b</m:t></m:r></m:oMath></w:p>",
            "a+b",
            None,
            "changed_equation",
        ),
        (
            "<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>secret</w:t></w:r><w:r><w:t>shown</w:t></w:r></w:p>",
            "shown",
            "secret",
            "changed_hidden_text",
        ),
        (
            "<w:p><w:r><w:pict><v:rect><v:textbox><w:txbxContent><w:p><w:r><w:t>Boxed words</w:t></w:r></w:p></w:txbxContent></v:textbox></v:rect></w:pict></w:r></w:p>",
            "Boxed words",
            None,
            "changed_text_box",
        ),
    ],
)
def test_text_is_kept_and_change_is_reported(tmp_path, xml, kept, lost, code):
    _, text, codes = convert(tmp_path, xml)
    assert text.startswith("Before.") and text.endswith("After.")
    assert kept in text
    assert lost is None or lost not in text
    assert code in codes


def test_strikethrough_and_content_control(tmp_path):
    book, text, _ = convert(
        tmp_path,
        "<w:p><w:r><w:rPr><w:strike/></w:rPr><w:t>gone</w:t></w:r></w:p>",
        "<w:sdt><w:sdtContent><w:p><w:r><w:t>Inside</w:t></w:r></w:p></w:sdtContent></w:sdt>",
    )
    assert "Inside" in text
    assert any("strike" in r.marks for b in book.blocks() for r in b.runs)


def test_picture_beside_text_and_merged_table(tmp_path):
    raw = BytesIO()
    Image.new("RGB", (40, 30), "teal").save(raw, "PNG")
    doc = Document()
    doc.add_paragraph("A view. ").add_run().add_picture(raw)
    table = doc.add_table(2, 2)
    table.cell(0, 0).merge(table.cell(1, 0)).text = "Port"
    table.cell(0, 1).text = "North"
    table.cell(1, 1).text = "South"
    path = tmp_path / "book.docx"
    doc.save(path)
    book, text, _ = checked(path, tmp_path)
    assert "A view." in text and len(book.assets) == 1
    cells = [
        c for b in book.blocks() if b.type == "table" for row in b.rows for c in row
    ]
    assert cells[0].rowSpan == 2


@pytest.mark.parametrize("name", ["paginated", "raw", "styled"])
def test_doc_files(tmp_path, name):
    if not Path(".tools/poi").exists():
        pytest.skip("POI required")
    _, text, _ = checked(Path(f"tests/fixtures/{name}.doc"), tmp_path)
    assert len(text.split()) > 5


def test_empty_file_says_why(tmp_path):
    path = tmp_path / "book.docx"
    Document().save(path)
    with pytest.raises(Refusal) as caught:
        extract(path, language="en")
    assert caught.value.code == "word_empty"
