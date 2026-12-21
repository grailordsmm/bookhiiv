"""Build a reflowable book from text geometry and selective local OCR."""

from collections import defaultdict
from hashlib import sha256
from io import BytesIO
from statistics import median

import pdfplumber
from pdfminer.pdfdocument import PDFEncryptionError
from pdfminer.pdfparser import PDFSyntaxError
from PIL import ImageDraw

from ..model import Asset, Block, Book, Bounds, Node, Section, Style
from .layout import (
    Line,
    Word,
    continuation,
    heading,
    lines,
    margin_key,
    native,
    reading_order,
    runs,
)
from .ocr import recognize
from .source import open_pdf, png, render


def regions(page, pdf, words, language, assets, files, stats, warn):
    n = page.page_number
    raster = None
    objects = []
    seen = set()
    for img in page.images:
        x, y, right, bottom = box = (
            max(0, img["x0"]),
            max(0, img["top"]),
            min(page.width, img["x1"]),
            min(page.height, img["bottom"]),
        )
        if box in seen or right <= x or bottom <= y:
            continue
        seen.add(box)
        if len(seen) > 60:
            raise ValueError(f"Too many image regions on page {n}. Use fixed layout.")
        fraction = (right - x) * (bottom - y) / (page.width * page.height)
        overlap = [
            w
            for w in words
            if x <= (w.left + w.right) / 2 <= right
            and y <= (w.top + w.bottom) / 2 <= bottom
        ]
        if raster is None:
            raster = render(pdf, n - 1, 3)
        crop = raster.crop(tuple(round(v * 3) for v in box))
        if overlap:
            # Mask existing text before looking for additional scanned lines.
            # A dense background cannot safely be treated as a paper scan.
            if fraction < 0.70:
                raise ValueError(f"Overlaid artwork on page {n}. Use fixed layout.")
            draw = ImageDraw.Draw(crop)
            for w in overlap:
                draw.rectangle(
                    (
                        (w.left - x - 2) * 3,
                        (w.top - y - 3) * 3,
                        (w.right - x + 2) * 3,
                        (w.bottom - y + 3) * 3,
                    ),
                    fill="white",
                )
            histogram = crop.convert("L").histogram()
            ink = sum(histogram[:160]) / sum(histogram)
            if ink > 0.16:
                raise ValueError(
                    f"Complex image and text overlay on page {n}. Use fixed layout."
                )
            warn(
                "text_layer",
                n,
                "Retained existing text and masked its positions before scan analysis.",
            )
            if ink < 0.0001:
                continue
        if min(crop.size) < 1:
            raise ValueError("Review subpixel graphic in fixed layout")
        if fraction >= 0.12 or not words:
            try:
                found = recognize(crop, (x, y), 3, language)
            except (ImportError, RuntimeError) as exc:
                raise ValueError(
                    f"OCR failed on page {n}. Check Tesseract and its language data or use fixed layout."
                ) from exc
            stats["ocrRegions"] += 1
            if n not in stats["ocrPages"]:
                stats["ocrPages"].append(n)
            if found:
                stats["ocrWords"] += len(found)
                uncertain = [w for w in found if w.confidence < 80]
                for w in uncertain:
                    stats["uncertainWords"].append(
                        {
                            "page": n,
                            "xPt": round(w.left, 2),
                            "yPt": round(w.top, 2),
                            "confidence": round(w.confidence, 1),
                        }
                    )
                warn(
                    "ocr_review",
                    n,
                    f"Review {len(found)} recognized words, including {len(uncertain)} below confidence 80. Image design is not reproduced in reflow.",
                )
                objects.extend(lines(found, n))
                continue
        if overlap:
            raise ValueError(
                f"Review unmatched scan content on page {n}. Use fixed layout."
            )
        data = png(crop)
        key = sha256(data).hexdigest() + ".png"
        files[key] = data
        if sum(map(len, files.values())) > 40_000_000:
            raise ValueError("Extracted image budget exceeded")
        asset = Asset(
            id=f"img{len(assets) + 1}",
            key=key,
            sourceRef=f"page{n}#image{len(seen)}",
            mediaType="image/png",
            width=crop.width,
            height=crop.height,
        )
        assets.append(asset)
        objects.append(Line(n, [Word("", x, y, right, bottom, 12)], asset=asset.id))
        warn(
            "image_review",
            n,
            "Retained an image without recognized text. Review alternative text.",
        )
    return objects


def extract_pdf(path, *, remove_running=False, **kwargs):
    with open_pdf(path, **kwargs) as (pdf, raw, source, meta):
        try:
            with pdfplumber.open(BytesIO(raw)) as doc:
                return analyze(doc, pdf, source, meta, remove_running)
        except (PDFSyntaxError, PDFEncryptionError) as exc:
            raise ValueError("Supply an intact unlocked PDF") from exc


def analyze(doc, pdf, source, meta, remove_running):
    assets, files, warnings = [], {}, []
    stats = {
        "ocrPages": [],
        "ocrRegions": 0,
        "ocrWords": 0,
        "uncertainWords": [],
        "pages": len(pdf),
        "columns": [],
        "runningMatter": [],
        "nativeWords": 0,
    }

    def warn(code, n, message):
        warnings.append({"code": code, "sourceRef": f"page{n}", "message": message})

    margins = defaultdict(set)
    all_pages = []
    if len(doc.pages) != len(pdf):
        raise ValueError("Inconsistent PDF page inventory")
    for page, geometry in zip(doc.pages, source.pages, strict=True):
        n = page.page_number
        if (
            page.rotation
            or abs(page.width - geometry.widthPt) > 1
            or abs(page.height - geometry.heightPt) > 1
        ):
            raise ValueError(
                f"Page {n} has rotation or unusual cropping. Use fixed layout."
            )
        if page.hyperlinks or page.curves or page.lines or page.rects:
            raise ValueError(
                f"Page {n} contains links or complex graphics. Use fixed layout for appearance or review the original."
            )
        words = native(page)
        stats["nativeWords"] += len(words)
        if stats["nativeWords"] > 500000:
            raise ValueError("PDF exceeds word budget")
        content = lines(words, n) + regions(
            page, pdf, words, meta.language, assets, files, stats, warn
        )
        if not content:
            raise ValueError(f"No recoverable content on page {n}. Use fixed layout.")
        if sum(len(line.words) for line in content) > 10000:
            raise ValueError("Page word limit exceeded")
        for line in content:
            key = margin_key(line, page.height)
            if key:
                margins[key].add(n)
        all_pages.append(content)
        page.close()
    recurring = {
        key for key, pages in margins.items() if len(pages) >= max(2, len(pdf) * 0.6)
    }
    sections, toc, styles = [], [], {}
    inventory = []
    total = 0
    for content, geometry in zip(all_pages, source.pages, strict=True):
        body = []
        for line in content:
            key = margin_key(line, geometry.heightPt)
            if key in recurring:
                stats["runningMatter"].append(
                    {
                        "page": line.page,
                        "edge": key[0],
                        "yPt": round(line.top, 1),
                        "removed": remove_running,
                    }
                )
                warn(
                    "running_matter",
                    line.page,
                    "Removed recurring margin by request"
                    if remove_running
                    else "Retained possible running margin for review",
                )
                if remove_running:
                    continue
            body.append(line)
        if not body:
            raise ValueError("Margin removal would empty a page. Review original.")
        ordered = reading_order(body, geometry.widthPt)
        inventory.extend(
            w.text for line in ordered if not line.asset for w in line.words
        )
        if any(line.column for line in ordered):
            stats["columns"].append(geometry.number)
            warn("columns", geometry.number, "Review left-to-right column order")
        size = median(
            [
                w.size
                for line in ordered
                for w in line.words
                if not line.asset and not line.ocr
            ]
            or [12]
        )
        groups = []
        for line in ordered:
            level = heading(line, size)
            if (
                groups
                and not level
                and not groups[-1][0]
                and not line.asset
                and not groups[-1][1][-1].asset
                and continuation(groups[-1][1][-1], line)
            ):
                groups[-1][1].append(line)
            else:
                groups.append((level, [line]))
        for level, group in groups:
            total += 1
            first = group[0]
            ref = f"page{first.page}#block{total}"
            left = min(l.left for l in group)
            top = min(l.top for l in group)
            bounds = Bounds(
                page=first.page,
                xPt=left,
                yPt=top,
                widthPt=max(l.right for l in group) - left,
                heightPt=max(l.bottom for l in group) - top,
            )
            style = f"s{total}"
            styles[style] = Style(
                sourceName="OCR" if first.ocr else "PDF",
                sizePt=first.size,
                fontFamily=first.words[0].font.split("+")[-1] or None,
            )
            block = Block(
                id=f"b{total}",
                type="image" if first.asset else "heading" if level else "paragraph",
                level=1 if level else None,
                style=style,
                assetId=first.asset,
                sourceRef=ref,
                bounds=bounds,
                runs=[] if first.asset else runs(group),
            )
            if level or not sections:
                if level:
                    warn(
                        "inferred_heading",
                        first.page,
                        f"Review heading {block.id} inferred from page text and typography.",
                    )
                sections.append(
                    Section(
                        id=f"c{len(sections) + 1}",
                        role="chapter" if level else "front",
                        sourceRef=ref,
                        blocks=[],
                    )
                )
                toc.append(
                    Node(label=first.text if level else meta.title, target=block.id)
                )
            sections[-1].blocks.append(block)
    if not (stats["nativeWords"] or stats["ocrWords"]):
        raise ValueError("No usable text recognized. Use fixed layout.")
    book = Book(
        source=source,
        metadata=meta,
        styles=styles,
        sections=sections,
        assets=assets,
        toc=toc,
        warnings=warnings,
    )
    book._files = files
    expected = "".join(inventory)
    actual = "".join(r.text for b in book.blocks() for r in b.runs)
    if "".join(expected.split()) != "".join(actual.split()):
        raise ValueError("PDF word inventory mismatch. Review original.")
    stats["retainedWords"] = len(inventory)
    stats["reviewRequired"] = bool(warnings)
    return book, stats
