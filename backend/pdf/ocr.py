"""Tesseract is loaded only for selected raster regions."""

import os
import re
from pathlib import Path

from ..reasons import Refusal
from .layout import Word


def recognize(image, origin, scale, language):
    from tesserocr import PSM, PyTessBaseAPI

    folder = Path(
        os.getenv(
            "BOOKHIIV_TESSDATA",
            Path(__file__).resolve().parents[2] / ".tools" / "tessdata",
        )
    )
    lang = {
        "en": "eng",
        "es": "spa",
        "fr": "fra",
        "de": "deu",
        "nl": "nld",
        "it": "ita",
        "pt": "por",
    }.get(language.split("-")[0].lower(), language.lower())
    if (
        not re.fullmatch("[a-z]{3}", lang)
        or not (folder / (lang + ".traineddata")).is_file()
    ):
        raise Refusal(
            "pdf_ocr_language",
            "Install OCR language data for this manuscript or use fixed layout.",
        )
    x, y = origin
    words = []
    with PyTessBaseAPI(path=str(folder), lang=lang, psm=PSM.AUTO) as api:
        api.SetImage(image)
        if not api.Recognize(timeout=30000):
            raise Refusal(
                "pdf_ocr_failed", "OCR timed out. Review the page or use fixed layout."
            )
        for row in api.GetTSVText(0).splitlines():
            parts = row.split("\t", 11)
            if len(parts) != 12 or parts[0] != "5" or not parts[-1].strip():
                continue
            left, top, w, h = (int(n) / scale for n in parts[6:10])
            words.append(
                Word(
                    parts[-1],
                    x + left,
                    y + top,
                    x + left + w,
                    y + top + h,
                    h,
                    confidence=float(parts[10]),
                )
            )
    return words
