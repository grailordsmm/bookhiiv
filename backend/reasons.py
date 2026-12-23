"""Author-facing reasons for a refusal. Only codes cross the worker boundary."""

import re

MESSAGES = {
    "word_damaged": "This Word file is damaged or incomplete. Open it in Word, save a new copy as DOCX and upload that copy.",
    "word_unsafe": "This Word file has an unusual internal structure, so we didn’t open it. Save a new copy as DOCX and upload that copy.",
    "word_too_large": "This Word file is too large to unpack safely. Compress its pictures in Word, save a new copy and upload it.",
    "word_embedded_document": "This Word file links another document into its text, which we can’t read. Copy that text into the manuscript, save and upload again.",
    "word_image": "A picture in this Word file is damaged or too large. Replace it with a JPG or PNG under 40 megapixels and upload again.",
    "word_empty": "We couldn’t find any text in this Word file. If the pages are pictures, export them as a PDF and upload that instead.",
    "word_structure": "Part of this Word file couldn’t be read reliably. Save a new copy as DOCX and upload that copy.",
    "doc_notes": "This DOC file has footnotes or endnotes, which we can only read from DOCX. Open it in Word, choose Save As, pick DOCX and upload that copy.",
    "doc_damaged": "We couldn’t read this older DOC file. Open it in Word, choose Save As, pick DOCX and upload that copy.",
    "doc_setup": "DOC conversion isn’t set up on this installation. Save the file as DOCX and upload that copy.",
    "pdf_damaged": "This PDF is damaged or incomplete. Export a new PDF from the original document and upload that copy.",
    "pdf_locked": "This PDF is password protected. Save an unlocked copy and upload that instead.",
    "pdf_pages": "PDFs can have up to 1,000 pages. Split this one into parts and upload them separately.",
    "pdf_page_size": "A page in this PDF is empty, damaged or far larger than a book page. Export it at a normal page size and upload again.",
    "pdf_complex": "Most pages of this PDF can’t be read as flowing text because of their layout or artwork.",
    "pdf_no_text": "We couldn’t find readable text in this PDF.",
    "pdf_ocr_language": "This PDF has scanned pages, and text recognition isn’t installed for the language you chose.",
    "pdf_ocr_failed": "Text recognition didn’t finish on a scanned page of this PDF.",
    "pdf_too_long": "This PDF has more text or pictures than we can convert in one go. Split it into parts and upload them separately.",
    "fixed_too_large": "The page images are too large for one EPUB, even at the lowest quality. Split the PDF into parts, or choose a format with flowing text if it is offered.",
    "epub_damaged": "This EPUB is damaged or incomplete. Export a new copy and upload that instead.",
    "epub_protected": "This EPUB is copy protected or signed, so we can’t change it. Upload an unprotected copy.",
    "epub_too_large": "This EPUB is too large to check. Compress its pictures and upload a smaller copy.",
    "epub_version": "Only EPUB 2 and EPUB 3 files are supported.",
    "output_too_large": "The finished eBook is over 50 MB. Compress the pictures in your manuscript and upload it again.",
    "content_check": "The finished book didn’t match your manuscript, so we stopped instead of giving you an incomplete file.",
    "unreadable": "We couldn’t read part of this file. Save or export a new copy and upload it.",
}


class Refusal(ValueError):
    """A known reason to stop. The detail is for local logs and the CLI only."""

    def __init__(self, code, detail=None):
        if code not in MESSAGES:
            raise KeyError(code)
        self.code = code
        super().__init__(detail or MESSAGES[code])


def message(code):
    """Resolve an untrusted worker code without repeating any worker text."""
    if not isinstance(code, str) or not re.fullmatch(r"[a-z_]{1,40}", code):
        code = "unreadable"
    return MESSAGES.get(code, MESSAGES["unreadable"])


def code_for(exc, fmt):
    if isinstance(exc, Refusal):
        return exc.code
    return {
        "doc": "doc_damaged",
        "docx": "word_structure",
        "pdf": "pdf_damaged",
        "epub": "epub_damaged",
    }.get(fmt, "unreadable")
