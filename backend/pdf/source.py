"""Read-only PDFium source and bounded page rendering."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from math import ceil, isfinite
from pathlib import Path

import pypdfium2 as pdfium

from ..model import Metadata, Page, Source


@contextmanager
def open_pdf(path, *, language, title=None, author=None, publisher=None, isbn=None):
    path = Path(path)
    if path.stat().st_size > 50_000_000:
        raise ValueError("PDF exceeds 50 MB")
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF file")
    try:
        with pdfium.PdfDocument(raw) as pdf:
            if pdfium.raw.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
                raise ValueError("Supply an unlocked PDF")
            if not 1 <= len(pdf) <= 1000:
                raise ValueError("Expected 1 to 1000 PDF pages")
            info = pdf.get_metadata_dict()
            meta = Metadata(
                title=title or info.get("Title") or None,
                author=author or info.get("Author") or None,
                language=language,
                publisher=publisher,
                isbn=isbn,
            )
            if not all(
                s
                and s.strip()
                and s.lower() not in ("anonymous", "untitled", "unspecified")
                for s in (meta.title, meta.author, meta.language)
            ):
                raise ValueError("Supply PDF title, author and language")
            pages = []
            for i in range(len(pdf)):
                w, h = pdf.get_page_size(i)
                if not all(isfinite(v) and 0 < v <= 5000 for v in (w, h)):
                    raise ValueError("Unsupported page geometry")
                pages.append(Page(number=i + 1, widthPt=w, heightPt=h))
            source = Source(
                id="src" + sha256(raw).hexdigest(), format="pdf", pages=pages
            )
            yield pdf, raw, source, meta
    except pdfium.PdfiumError as exc:
        raise ValueError("Cannot read PDF. Supply an intact, unlocked file.") from exc


def render(pdf, index, scale):
    w, h = pdf.get_page_size(index)
    if ceil(w * scale) * ceil(h * scale) > 24_000_000:
        raise ValueError(f"Page {index + 1} exceeds rendering budget")
    page = pdf[index]
    try:
        bitmap = page.render(scale=scale)
        try:
            return bitmap.to_pil().copy()
        finally:
            bitmap.close()
    finally:
        page.close()


def png(image):
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()
