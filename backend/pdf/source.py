"""Read-only Docling source and bounded page rendering."""

import re
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from math import ceil, isfinite
from pathlib import Path

from docling_parse.pdf_parser import (
    ContentConfig,
    DecodeConfig,
    DoclingThreadedPdfParser,
    RenderConfig,
    ThreadedPdfParserConfig,
)
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ..model import Metadata, Page, Source
from ..reasons import Refusal


class Document:
    """Preflight metadata and geometry before scheduling any Docling raster work."""

    def __init__(self, raw):
        self.raw = raw
        self.reader = PdfReader(BytesIO(raw))
        self.results = None
        self.current = None
        self.parser = None

    def __len__(self):
        return len(self.reader.pages)

    def get_metadata_dict(self):
        info = self.reader.metadata
        return {"Title": info.title, "Author": info.author} if info else {}

    def get_page_size(self, index):
        page = self.reader.pages[index]
        box = page.cropbox
        size = float(box.width), float(box.height)
        return size[::-1] if page.rotation % 180 else size

    def close(self):
        if self.parser:
            self.parser.cancel(self.key)
            if self.results:
                self.results.close()
            self.parser.unload(self.key)
            self.parser = self.results = self.current = None

    def page(self, index):
        if self.current and self.current.page_number == index + 1:
            return self.current
        if self.current and self.current.page_number > index + 1:
            self.close()
        if not self.parser:
            # The threaded parser rasterizes ahead of consumption. Limit that
            # preview even on 5000 pt pages. Final renders have a separate cap.
            preview = RenderConfig()
            preview.scale = 0.5
            config = ThreadedPdfParserConfig(
                threads=1,
                max_concurrent_results=1,
                render_config=preview,
                page_content_config=ContentConfig(include_bitmap_bytes=False),
            )
            parser = DoclingThreadedPdfParser(
                config, decode_config=DecodeConfig(do_char_normalization=False)
            )
            self.key = parser.load(BytesIO(self.raw))
            self.parser = parser
            if parser.page_count(self.key) != len(self):
                raise ValueError("Inconsistent PDF page inventory")
            self.results = parser.iterate_results()
        while not self.current or self.current.page_number < index + 1:
            self.current = next(self.results, None)
            if (
                self.current is None
                or not self.current.success
                or not self.current.has_image
            ):
                raise Refusal("pdf_damaged", "Docling could not decode PDF page")
        if self.current.page_number != index + 1:
            raise ValueError("Unexpected Docling page order")
        return self.current


@contextmanager
def open_pdf(path, *, language, title=None, author=None, publisher=None, isbn=None):
    path = Path(path)
    if path.stat().st_size > 50_000_000:
        raise ValueError("PDF exceeds 50 MB")
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise Refusal("pdf_damaged", "Expected a PDF file")
    try:
        pdf = Document(raw)
        try:
            if pdf.reader.is_encrypted:
                raise Refusal("pdf_locked", "Supply an unlocked PDF")
            if not 1 <= len(pdf) <= 1000:
                raise Refusal("pdf_pages", "Expected 1 to 1000 PDF pages")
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
                    raise Refusal("pdf_page_size", "Unsupported page geometry")
                pages.append(Page(number=i + 1, widthPt=w, heightPt=h))
            source = Source(
                id="src" + sha256(raw).hexdigest(), format="pdf", pages=pages
            )
            yield pdf, raw, source, meta
        finally:
            pdf.close()
    except (PyPdfError, RuntimeError) as exc:
        raise Refusal(
            "pdf_damaged", "Cannot read PDF. Supply an intact, unlocked file."
        ) from exc


def language_of(pdf):
    """Read the document language, if the PDF states one."""
    value = str(pdf.reader.root_object.get("/Lang") or "")
    found = re.fullmatch(r"([a-zA-Z]{2,3})(?:[-_][a-zA-Z0-9]{1,8})*", value)
    return found[1].lower() if found else None


def render(pdf, index, scale):
    w, h = pdf.get_page_size(index)
    if ceil(w * scale) * ceil(h * scale) > 24_000_000:
        raise Refusal("pdf_page_size", f"Page {index + 1} exceeds rendering budget")
    result = pdf.page(index)
    if abs(result.page_width - w) > 1 or abs(result.page_height - h) > 1:
        raise ValueError("Inconsistent PDF rendering geometry")
    return result.get_image(scale=scale)


def png(image):
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()
