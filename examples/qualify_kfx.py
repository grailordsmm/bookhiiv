"""Regenerate the local KFX qualification corpus and compare both outputs."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from backend.epub import convert
from backend.kfx import add_kfx
from backend.pdf.fixed import fixed
from backend.pdf.reflow import extract_pdf
from backend.word import extract

from .pdf_samples import generate


def prose(path):
    book = Document()
    for title, line in [
        ("Chapter 1", "Mara watched the tide."),
        ("Chapter 2", "The light came on at dusk."),
    ]:
        book.add_heading(title, level=1)
        book.add_paragraph(line)
        book.add_paragraph("Hold fast.").runs[0].italic = True
    book.save(path)
    return extract(
        path,
        language="en",
        title="The Lantern",
        author="Lee Park",
        publisher="Harbour Press",
    )


def main():
    folder = Path("out/kfx/qualification")
    folder.mkdir(parents=True, exist_ok=True)
    reports = {}
    with TemporaryDirectory(dir=folder) as work:
        stage = Path(work)
        generate(stage)
        word = prose(stage / "lantern.docx")
        pdf, _ = extract_pdf(stage / "novel.pdf", language="en", remove_running=True)
        for name, book in [("lantern", word), ("novel", pdf), ("illustrated", None)]:
            epub = stage / (name + ".epub")
            kfx = stage / (name + ".kfx")
            result = (
                convert(book, "classic", epub)
                if book
                else fixed(stage / "illustrated.pdf", epub, language="en")
            )
            add_kfx(epub, kfx, result)
            info = result["outputs"]["kfx"]
            print(name, info)
            assert result["sha256"] == sha256(epub.read_bytes()).hexdigest()
            assert result["checks"][-1]["passed"]
            if book:
                assert info["status"] == "ready"
                assert (info["chapters"], info["blocks"]) == (
                    (2, 6) if name == "lantern" else (3, 12)
                )
                (folder / kfx.name).write_bytes(kfx.read_bytes())
            else:
                assert not kfx.exists() and info["reason"] == "unsupported-profile"
            (folder / epub.name).write_bytes(epub.read_bytes())
            reports[name] = result
    (folder / "reports.json").write_text(json.dumps(reports, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
