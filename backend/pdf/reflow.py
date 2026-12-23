"""Build a reflowable book from text geometry and selective local OCR."""

import itertools
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from hashlib import sha256
from io import BytesIO
from statistics import median

from PIL import ImageDraw

from ..model import Asset, Block, Book, Bounds, Cell, Node, Run, Section, Style
from ..reasons import Refusal
from ..word_simplify import clean_url
from .fonts import collect_fonts, family_name
from .graphics import TooComplex, find_art, find_grids, mark_words, sort_shapes
from .hyphens import Joiner
from .imprint import structure_imprint
from .layout import (
    FOLIO,
    Line,
    Word,
    continuation,
    flows,
    heading,
    lines,
    margin_key,
    native,
    opening_lines,
    reading_order,
    runs,
)
from .ocr import recognize
from .source import open_pdf, png, render

# One page that cannot flow becomes a picture. The other pages keep their text.
PAGE_ISSUES = {"pdf_complex", "pdf_ocr_language", "pdf_ocr_failed"}
PROSE = {"prose", "compact", "indented"}


def complex_page(n, reason):
    return Refusal("pdf_complex", f"{reason} on page {n}. Use fixed layout.")


def artwork(image, n, box, assets, files, *, photo=False):
    data, kind = png(image), "png"
    if photo and len(data) > 300_000:
        compact = BytesIO()
        image.convert("RGB").save(compact, "JPEG", quality=88)
        if len(compact.getvalue()) < len(data) / 2:
            data, kind = compact.getvalue(), "jpg"
    key = sha256(data).hexdigest() + "." + kind
    files[key] = data
    if sum(map(len, files.values())) > 40_000_000:
        raise Refusal("pdf_too_long", "Extracted image budget exceeded")
    asset = Asset(
        id=f"img{len(assets) + 1}",
        key=key,
        sourceRef=f"page{n}#image{len(assets) + 1}",
        mediaType="image/png" if kind == "png" else "image/jpeg",
        width=image.width,
        height=image.height,
    )
    assets.append(asset)
    return Line(n, [Word("", *box, 12)], asset=asset.id)


def lines_for_imprint(content):
    rows = []
    for line in sorted(content, key=lambda l: (l.bottom, l.left)):
        if (
            rows
            and not line.figure
            and not rows[-1].figure
            and abs(line.bottom - rows[-1].bottom) < 1
            and rows[-1].right < line.left
        ):
            rows[-1].words.extend(line.words)
        else:
            rows.append(line)
    return rows


def ruled_header(page, shapes, geometry, content):
    """Join folio and running title only above one isolated top rule."""
    if len(shapes) != 1 or page.bitmap_resources:
        return False
    rule = shapes[0]
    if len(rule.points) != 2 or rule.line_width > 1:
        return False
    a, b = rule.points
    y = geometry.heightPt - a.y
    if (
        a.y != b.y
        or abs(a.x - b.x) < 0.5 * geometry.widthPt
        or not 0 < y < 0.09 * geometry.heightPt
    ):
        return False
    header = [l for l in content if l.bottom <= y + 2]
    if (
        not header
        or len(header) == len(content)
        or any(l.top < y + 2 for l in content if l not in header)
    ):
        return False
    if max(l.top for l in header) - min(l.top for l in header) > 3:
        return False
    cells = sorted((w for l in header for w in l.words), key=lambda w: w.left)
    if not (cells[0].text.isdecimal() or cells[-1].text.isdecimal()):
        return False
    content[:] = [Line(geometry.number, cells)] + [
        l for l in content if l not in header
    ]
    return True


def illustrated_opener(content, geometry, page):
    if not 1 <= len(content) <= 4 or len(page.bitmap_resources) != 1:
        return False
    bounds = (
        page.bitmap_resources[0]
        .rect.to_bounding_box()
        .to_top_left_origin(page_height=geometry.heightPt)
    )
    return (
        bounds.width > geometry.widthPt * 0.45
        and bounds.height > geometry.heightPt * 0.25
        and all(
            l.bottom < bounds.t
            and l.size >= 16
            and abs(l.left + l.right - geometry.widthPt) < geometry.widthPt * 0.12
            for l in content
        )
    )


def print_art(page, shapes, geometry, pdf, words, assets, files, warn):
    n = geometry.number
    w, h = geometry.widthPt, geometry.heightPt
    points = [pt for shape in shapes for pt in shape.points]
    if not points or page.bitmap_resources:
        return None
    top = max(0, h - max(p.y for p in points) - 2)
    bottom = min(h, h - min(p.y for p in points) + 2)
    if (
        n <= 6
        and len(points) > 20
        and words
        and bottom < min(word.top for word in words)
    ):
        left = max(0, min(p.x for p in points) - 2)
        right = min(w, max(p.x for p in points) + 2)
        image = render(pdf, n - 1, 3).crop(
            (int(left * 3), int(top * 3), round(right * 3), round(bottom * 3))
        )
        warn(
            "title_art",
            n,
            "Retained outlined front matter as an image. Review alternative text.",
        )
        return [artwork(image, n, (left, top, right, bottom), assets, files)]
    if (
        len(points) == 2
        and points[0].y == points[1].y
        and shapes[0].line_width <= 1
        and words
        and top > max((word.bottom for word in words), default=h)
    ):
        image = render(pdf, n - 1, 2).crop(
            (0, int(top * 2), round(w * 2), round(bottom * 2))
        )
        rule = artwork(image, n, (0, top, w, bottom), assets, files)
        assets[-1].decorative = True
        return [rule]
    return None


def tables(grids, words, n):
    """Move words inside ruled cells into table lines."""
    result = []
    for grid in grids:
        rows = {}
        used = []
        for row, _, tall, wide, (left, top, right, bottom) in grid.cells:
            inside = [
                w
                for w in words
                if left <= (w.left + w.right) / 2 <= right
                and top <= (w.top + w.bottom) / 2 <= bottom
            ]
            used += inside
            rows.setdefault(row, []).append((lines(inside, n), tall, wide))
        if not used:
            continue
        taken = {id(w) for w in used}
        words = [w for w in words if id(w) not in taken]
        box = grid.left, grid.top, grid.right, grid.bottom
        result.append(Line(n, [Word("", *box, 12)], table=list(rows.values())))
    return result, words


def graphics(page, geometry, pdf, words, assets, files, warn):
    """Return figure lines, remaining words, kept shapes and separating rules."""
    n = geometry.number
    w, h = geometry.widthPt, geometry.heightPt
    shapes = mark_words(sort_shapes(page.shapes, w, h), words)
    pictures = []
    for img in page.bitmap_resources:
        b = img.rect.to_bounding_box().to_top_left_origin(page_height=h)
        pictures.append((b.l, b.t, b.r, b.b))
    grids, rest = find_grids(shapes)
    figures, words = tables(grids, words, n)
    if len(figures) != len(grids):
        rest += [s for s in shapes if s not in rest and not figures]
    found = [
        artwork(
            render(pdf, n - 1, 3).crop(tuple(round(v * 3) for v in box)),
            n,
            box,
            assets,
            files,
            photo=True,
        )
        for box in find_art(rest, words, pictures, w, h)
    ]
    if found:
        warn(
            "image_review",
            n,
            "A drawing was kept as a picture. Check that it reads well in the preview.",
        )
    return figures + found, words, [s for s in rest if s.kind == "rule"]


def regions(
    page,
    geometry,
    pdf,
    words,
    language,
    assets,
    files,
    stats,
    warn,
    *,
    illustration=False,
):
    n = geometry.number
    raster = None
    objects = []
    seen = set()
    for img in page.bitmap_resources:
        bounds = img.rect.to_bounding_box().to_top_left_origin(
            page_height=geometry.heightPt
        )
        x, y, right, bottom = box = (
            max(0, bounds.l),
            max(0, bounds.t),
            min(geometry.widthPt, bounds.r),
            min(geometry.heightPt, bounds.b),
        )
        if box in seen or right <= x or bottom <= y:
            continue
        seen.add(box)
        if len(seen) > 60:
            raise complex_page(n, "Too many image regions")
        fraction = (right - x) * (bottom - y) / (geometry.widthPt * geometry.heightPt)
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
                raise complex_page(n, "Overlaid artwork")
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
                raise complex_page(n, "Complex image and text overlay")
            warn(
                "text_layer",
                n,
                "Retained existing text and masked its positions before scan analysis.",
            )
            if ink < 0.0001:
                continue
        if min(crop.size) < 1:
            raise complex_page(n, "Subpixel graphic")
        if not illustration and (fraction >= 0.12 or not words):
            try:
                found = recognize(crop, (x, y), 3, language)
            except (ImportError, RuntimeError) as exc:
                raise Refusal(
                    "pdf_ocr_failed",
                    f"OCR failed on page {n}. Check Tesseract and its language data or use fixed layout.",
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
            raise complex_page(n, "Review unmatched scan content")
        objects.append(artwork(crop, n, box, assets, files, photo=True))
        warn(
            "image_review",
            n,
            "Retained an image without recognized text. Review alternative text.",
        )
    return objects


def extract_pdf(path, *, remove_running=False, extract_fonts=True, **kwargs):
    with open_pdf(path, **kwargs) as (pdf, _, source, meta):
        book, stats = assemble(read_pages(pdf, source, meta), remove_running)
        if extract_fonts:
            collect_fonts(book, pdf.reader)
        return book, stats


def restore_quotes(words, original):
    """Restore only quote glyphs with unambiguous native PDF context."""
    fold = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")

    def contexts(text):
        plain = text.translate(fold)
        for i, c in enumerate(plain):
            if c in "'\"":
                yield (
                    i,
                    plain[max(0, i - 5) : i].casefold(),
                    plain[i : i + 6].casefold(),
                )

    source = "".join(original.split())
    variants = defaultdict(set)
    for i, left, right in contexts(source):
        variants[left, right].add(source[i])
    chars = [
        (word, j) for word in words for j, c in enumerate(word.text) if not c.isspace()
    ]
    text = "".join(word.text[j] for word, j in chars)
    for i, left, right in contexts(text):
        matches = variants.get((left, right))
        if matches and len(matches) == 1 and text[i] in "'\"":
            word, j = chars[i]
            word.text = word.text[:j] + next(iter(matches)) + word.text[j + 1 :]


@dataclass
class Reading:
    """Page content shared by every version of the book."""

    source: object
    meta: object
    pages: list = field(default_factory=list)
    rules: dict = field(default_factory=dict)
    assets: list = field(default_factory=list)
    files: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    front: dict = field(default_factory=dict)
    illustrated: set = field(default_factory=set)
    ruled: set = field(default_factory=set)
    reviews: dict = field(default_factory=dict)
    raw: bytes = b""
    joiner: object = None

    def warn(self, code, n, message):
        self.warnings.append(
            {"code": code, "sourceRef": f"page{n}", "message": message}
        )

    def mark(self):
        return (
            len(self.assets),
            set(self.files),
            len(self.warnings),
            {k: len(v) if isinstance(v, list) else v for k, v in self.stats.items()},
        )

    def rewind(self, mark, n):
        """Forget what a failed page added before it is kept as a picture."""
        assets, files, warnings, stats = mark
        del self.assets[assets:]
        self.files = {k: v for k, v in self.files.items() if k in files}
        del self.warnings[warnings:]
        for key, value in stats.items():
            if isinstance(self.stats[key], list):
                del self.stats[key][value:]
            else:
                self.stats[key] = value
        self.front.pop(n, None)
        self.illustrated.discard(n)
        self.ruled.discard(n)


def arrange(content, width, rules=()):
    """Order a page. Margin text goes first or last if it breaks the main text."""
    try:
        return reading_order(content, width, rules)
    except Refusal:
        margin = [l for l in content if l.isolated or l.running]
        if not margin:
            raise
        body = [l for l in content if not (l.isolated or l.running)]
        middle = min((l.top for l in body), default=0)
        margin.sort(key=lambda l: (l.top, l.left))
        return (
            [l for l in margin if l.top < middle]
            + reading_order(body, width, rules)
            + [l for l in margin if l.top >= middle]
        )


def read_page(pdf, reading, geometry):
    n = geometry.number
    stats, assets, files = reading.stats, reading.assets, reading.files
    meta, warn = reading.meta, reading.warn
    page = pdf.page(n - 1).get_page()
    crop = page.dimension.crop_bbox
    if (
        page.dimension.angle
        or crop.l
        or crop.b
        or abs(crop.width - geometry.widthPt) > 1
        or abs(crop.height - geometry.heightPt) > 1
    ):
        raise complex_page(n, "Rotation or unusual cropping")
    if page.widgets:
        raise complex_page(n, "Form fields")
    resources = pdf.reader.pages[n - 1].get("/Resources", {})
    if resources:
        resources = resources.get_object()
    fonts = resources.get("/Font")
    fonts = fonts.get_object() if fonts else {}
    words = native(page, fonts, geometry.heightPt, n)
    stats["nativeWords"] += len(words)
    if stats["nativeWords"] > 500000:
        raise Refusal("pdf_too_long", "PDF exceeds word budget")
    if not words and not page.shapes and not page.bitmap_resources:
        if render(pdf, n - 1, 2).convert("RGB").getextrema() != ((255, 255),) * 3:
            raise complex_page(n, "No recoverable content")
        warn("blank_page", n, "An empty page was left out.")
        stats["blankPages"].append(n)
        return []
    if any("'" in w.text or '"' in w.text for w in words):
        restore_quotes(words, pdf.reader.pages[n - 1].extract_text())
    for link in page.hyperlinks:
        address = clean_url(str(link.uri)) if link.uri else None
        if not address:
            stats["droppedLinks"] += 1
            continue
        box = link.rect.to_bounding_box().to_top_left_origin(
            page_height=geometry.heightPt
        )
        for w in words:
            if (
                box.l - 1 <= (w.left + w.right) / 2 <= box.r + 1
                and box.t - 1 <= (w.top + w.bottom) / 2 <= box.b + 1
            ):
                w.href = address
    content = lines(words, n)
    if illustrated_opener(content, geometry, page):
        reading.illustrated.add(n)
        warn(
            "chapter_art",
            n,
            "The picture below a chapter heading was kept. Check it in the preview.",
        )
    if page.shapes:
        shapes = [
            s.raw
            for s in mark_words(
                sort_shapes(page.shapes, geometry.widthPt, geometry.heightPt), words
            )
        ]
        if ruled_header(page, shapes, geometry, content):
            reading.ruled.add(n)
            stats["omittedRules"] += 1
        elif shapes:
            art = print_art(page, shapes, geometry, pdf, words, assets, files, warn)
            if art:
                if not assets[-1].decorative:
                    reading.front[n] = "Title page"
                content.extend(art)
            else:
                try:
                    figures, words, rules = graphics(
                        page, geometry, pdf, words, assets, files, warn
                    )
                except TooComplex as exc:
                    raise complex_page(n, str(exc)) from exc
                content = lines(words, n) + figures
                reading.rules[n] = rules
                stats["omittedRules"] += bool(rules or not figures)
    if n == 1 and not words and len(page.bitmap_resources) == 1 and len(pdf) > 1:
        box = page.bitmap_resources[0].rect.to_bounding_box()
        if box.width * box.height >= 0.95 * geometry.widthPt * geometry.heightPt:
            cover = render(pdf, 0, 2)
            if (
                sum(cover.convert("L").histogram()[:200])
                > cover.width * cover.height * 0.4
            ):
                content = [
                    artwork(
                        cover,
                        n,
                        (0, 0, geometry.widthPt, geometry.heightPt),
                        assets,
                        files,
                    )
                ]
                meta.coverAssetId = content[0].asset
                assets[-1].alt = meta.title
                reading.front[n] = "Cover"
                warn(
                    "cover_review",
                    n,
                    "The first page is a full-page picture, so it became the cover.",
                )
    if n not in reading.front:
        content += regions(
            page,
            geometry,
            pdf,
            words,
            meta.language,
            assets,
            files,
            stats,
            warn,
            illustration=n in reading.illustrated,
        )
    if not content:
        raise complex_page(n, "No recoverable content")
    if n <= 8 and any(
        line.text.casefold().startswith("copyright ") for line in content
    ):
        reading.front[n] = "Copyright"
        content = lines_for_imprint(content)
        warn(
            "imprint_review",
            n,
            "Check the copyright page. Its lines were grouped row by row.",
        )
    if sum(len(line.words) for line in content) > 10000:
        raise complex_page(n, "Too many words")
    for i, line in enumerate(sorted(content, key=lambda l: (l.top, l.left))):
        line.index = i + 1
        if margin_key(line, geometry.heightPt):
            top = line.bottom < geometry.heightPt / 2
            gaps = [
                other.top - line.bottom if top else line.top - other.bottom
                for other in content
                if (other.top > line.bottom - 1 if top else other.bottom < line.top + 1)
            ]
            line.isolated = not gaps or min(gaps) > 0.6 * line.size
    # Check the order now, while a failing page can still be rendered in turn.
    arrange([replace(l) for l in content], geometry.widthPt, reading.rules.get(n, ()))
    return content


def read_pages(pdf, source, meta):
    reading = Reading(source, meta, raw=pdf.raw)
    stats = reading.stats
    stats.update(
        pdfEngine="docling-parse",
        ocrPages=[],
        ocrRegions=0,
        ocrWords=0,
        uncertainWords=[],
        pages=len(pdf),
        nativeWords=0,
        blankPages=[],
        imagePages=[],
        droppedLinks=0,
        omittedRules=0,
    )
    failure = None
    for geometry in source.pages:
        n = geometry.number
        mark = reading.mark()
        try:
            content = read_page(pdf, reading, geometry)
        except Refusal as exc:
            if exc.code not in PAGE_ISSUES:
                raise
            failure = failure or exc
            reading.rewind(mark, n)
            if len(stats["imagePages"]) >= max(1, len(pdf) / 2):
                raise failure from None
            line = artwork(
                render(
                    pdf, n - 1, min(2, 2400 / max(geometry.widthPt, geometry.heightPt))
                ),
                n,
                (0, 0, geometry.widthPt, geometry.heightPt),
                reading.assets,
                reading.files,
                photo=True,
            )
            reading.assets[-1].alt = f"Page {n} of the original, shown as a picture"
            stats["imagePages"].append(n)
            content = [line]
        reading.pages.append(content)
    if failure and not (stats["nativeWords"] or stats["ocrWords"]):
        raise failure
    if not (stats["nativeWords"] or stats["ocrWords"]):
        raise Refusal("pdf_no_text", "No usable text recognized. Use fixed layout.")
    if stats["imagePages"]:
        names = ", ".join(map(str, stats["imagePages"][:12]))
        more = len(stats["imagePages"]) - 12
        reading.warn(
            "image_pages",
            stats["imagePages"][0],
            f"These pages have a layout we couldn’t turn into flowing text, so each is kept as a picture: {names}"
            + (f" and {more} more." if more > 0 else "."),
        )
    if stats["droppedLinks"]:
        reading.warn(
            "links_removed",
            1,
            "Links that only work inside the PDF were removed. Their text is still in the book.",
        )
    if stats["omittedRules"]:
        reading.warn(
            "rules_omitted",
            1,
            "Lines, frames and shaded backgrounds were left out. The text inside them was kept.",
        )
    find_running(reading)
    reading.joiner = Joiner(
        meta.language,
        (
            w.text
            for content in reading.pages
            for line in content
            for w in (
                line.words[:-1]
                if line.words[-1].text[-1:] in "-\u2010\u00ad"
                else line.words
            )
        ),
    )
    return reading


def find_running(reading):
    """Mark headers, footers and page numbers that repeat from page to page."""
    margins = defaultdict(set)
    lonely = defaultdict(set)
    rows = []
    for content, geometry in zip(reading.pages, reading.source.pages, strict=True):
        for line in content:
            key = margin_key(line, geometry.heightPt)
            if not key:
                continue
            rows.append((line, key))
            margins[key].add(line.page)
            if line.isolated:
                lonely[key].add(line.page)
    count = len(reading.pages)
    recurring = {
        key
        for key, pages in margins.items()
        if len(pages) >= max(2, count * 0.6)
        or ("#folio" in key[1] and len(pages) >= 3)
        or len(lonely[key]) >= 3
    }

    def band(line, key):
        return key[0], round(line.top / 2), round(line.size)

    bands = Counter(band(line, key) for line, key in rows if key in recurring)
    for line, key in rows:
        # A header that names the chapter changes, but keeps its place on the page.
        line.running = key in recurring or (
            line.isolated and bands[band(line, key)] >= max(4, count * 0.2)
        )
    if len(reading.ruled) >= 3:
        for content in reading.pages:
            if content and content[0].page in reading.ruled:
                content[0].running = True
    found = [line for content in reading.pages for line in content if line.running]
    names = Counter(
        line.text
        for line in found
        if not re.fullmatch(rf"\W*{FOLIO}\W*", line.text, re.IGNORECASE)
    )
    reading.stats["running"] = {
        "pages": len({line.page for line in found}),
        "example": names.most_common(1)[0][0] if names else None,
        "numbers": len(names) < len({line.text for line in found}),
    }


def join_words(group, joiner):
    """Drop print hyphens inside a paragraph. Return copies and the drop count."""
    group = [replace(line, words=list(line.words)) for line in group]
    dropped = 0
    for a, b in itertools.pairwise(group):
        dropped += close_up(a, b, joiner)
    return group, dropped


def close_up(a, b, joiner):
    choice = joiner.decide(a.words[-1].text, b.words[0].text)
    if not choice:
        return 0
    b.words[0] = replace(b.words[0], glued=True)
    if choice == "keep":
        return 0
    a.words[-1] = replace(a.words[-1], text=a.words[-1].text[:-1])
    return 1


def assemble(reading, remove_running=False):
    source = reading.source
    meta = reading.meta.model_copy(deep=True)
    assets = [a.model_copy() for a in reading.assets]
    files = dict(reading.files)
    warnings = [dict(w) for w in reading.warnings]
    stats = {k: list(v) if isinstance(v, list) else v for k, v in reading.stats.items()}
    stats.update(columns=[], runningMatter=[], hyphens=0, joinedPages=0)
    front_pages, illustrated = reading.front, reading.illustrated
    joiner = reading.joiner

    def warn(code, n, message):
        warnings.append({"code": code, "sourceRef": f"page{n}", "message": message})

    all_pages = [[replace(l) for l in content] for content in reading.pages]
    pages_found = stats["running"]["pages"]
    if pages_found:
        where = f"{pages_found} page" + ("s" if pages_found > 1 else "")
        warn(
            "running_matter",
            1,
            f"Page headers, footers or page numbers were removed from {where}."
            if remove_running
            else f"Page headers, footers or page numbers from {where} are still in the text.",
        )
    # Require a repeated, near-identical full measure across the document.
    widths = Counter(
        round(line.right - line.left)
        for content, geometry in zip(all_pages, source.pages, strict=True)
        for line in content
        if not line.ocr
        and not line.figure
        and line.right - line.left > geometry.widthPt * 0.6
    )
    measure = None
    if widths:
        width, count = widths.most_common(1)[0]
        if count >= max(24, widths.total() * 0.3):
            measure = width
            stats["justifiedWidthPt"] = width
    sections, toc, styles = [], [], {}
    # Retain print proportions in relative units, without a CSS class per block.
    sizes = [
        w.size
        for page in all_pages
        for line in page
        if not line.figure and not line.ocr
        for w in line.words
    ]
    body_size = median(sizes) if sizes else 12
    steps = [
        (b.top - a.top) / body_size
        for page in all_pages
        for a, b in itertools.pairwise(page)
        if not a.figure
        and not b.figure
        and len(a.words) >= 5
        and abs(a.size - body_size) < 0.5
        and abs(b.size - body_size) < 0.5
        and body_size < b.top - a.top < body_size * 1.8
    ]
    # Font boxes include extra space above and below the em square.
    leading = (
        min(1.7, max(1.25, round(median(steps) * 1.17, 1)))
        if len(steps) >= 12
        else None
    )
    decorative = {a.id for a in assets if a.decorative}
    anchors = set()
    label_styles = {}
    style_keys = {}
    inventory = []
    previous = None
    for content, geometry in zip(all_pages, source.pages, strict=True):
        if not content:
            continue
        body = []
        for line in content:
            if line.running:
                stats["runningMatter"].append(
                    {
                        "page": line.page,
                        "edge": "top"
                        if line.bottom < geometry.heightPt / 2
                        else "bottom",
                        "yPt": round(line.top, 1),
                        "removed": remove_running,
                    }
                )
                if remove_running:
                    continue
            body.append(line)
        if not body:
            continue
        ordered = arrange(
            body, geometry.widthPt, reading.rules.get(geometry.number, ())
        )
        for line in ordered:
            if line.table:
                inventory.extend(
                    w.text
                    for row in line.table
                    for cell, _, _ in row
                    for inner in cell
                    for w in inner.words
                )
            elif not line.asset:
                inventory.extend(w.text for w in line.words)
        if any(line.column for line in ordered):
            stats["columns"].append(geometry.number)
            warn(
                "columns",
                geometry.number,
                f"Page {geometry.number} has two columns. Check that the text reads in the right order.",
            )
            if folder := os.getenv("BOOKHIIV_DOCLING_ARTIFACTS"):
                from .review import check_order

                number = geometry.number
                if number not in reading.reviews:
                    try:
                        reading.reviews[number] = check_order(
                            reading.raw, number, ordered, folder
                        )
                    except (ImportError, OSError, RuntimeError, ValueError):
                        reading.reviews[number] = "unavailable"
                status = reading.reviews[number]
                stats.setdefault("layoutReview", []).append(
                    {"page": geometry.number, "status": status}
                )
                if status != "match":
                    warn(
                        "layout_review",
                        geometry.number,
                        f"Docling layout review: {status}. Check retained column order against the original.",
                    )
        size = median(
            [
                w.size
                for line in ordered
                for w in line.words
                if not line.figure and not line.ocr
            ]
            or [12]
        )
        opener = (
            opening_lines(ordered, geometry.widthPt, geometry.heightPt)
            if geometry.number not in front_pages
            else []
        )
        if geometry.number in illustrated:
            opener = ordered[:-1]
        divider = False
        if (
            len(ordered) <= 3
            and not opener
            and geometry.number not in front_pages
            and all(
                not l.figure
                and l.text.isupper()
                and abs(l.left + l.right - geometry.widthPt) < geometry.widthPt * 0.1
                for l in ordered
            )
            and ordered[0].top > geometry.heightPt * 0.2
            and ordered[0].size >= 18
        ):
            opener = ordered
            divider = (
                bool(sections)
                and geometry.number + 2 in illustrated
                and not all_pages[geometry.number]
            )
        groups = [(True, opener)] if opener else []
        for line in ordered[len(opener) :]:
            level = (
                heading(line, size)
                and geometry.number not in front_pages
                and not line.running
            )
            if (
                groups
                and (
                    geometry.number not in front_pages
                    or (
                        front_pages[geometry.number] == "Copyright"
                        and groups[-1][1][-1].right - groups[-1][1][-1].left
                        > geometry.widthPt * 0.65
                    )
                )
                and not level
                and not groups[-1][0]
                and not line.figure
                and not line.running
                and not groups[-1][1][-1].figure
                and not groups[-1][1][-1].running
                and continuation(
                    groups[-1][1][-1],
                    line,
                    measure
                    if measure and geometry.widthPt * 0.6 < measure < geometry.widthPt
                    else None,
                )
            ):
                groups[-1][1].append(line)
            else:
                groups.append((level, [line]))
        # Reflow consecutive lines of the same subtitle together. Keep the
        # final byline and the title artwork separate.
        if front_pages.get(geometry.number) == "Title page" and len(groups) > 3:
            subtitle = ordered[1:-1]
            if ordered[0].asset and all(
                not l.figure
                and abs(l.size - subtitle[0].size) < 0.5
                and l.words[0].font == subtitle[0].words[0].font
                for l in subtitle
            ):
                groups = [groups[0], (False, subtitle), groups[-1]]
        start_index = len(sections)
        body_left = min(
            (
                l.left
                for l in ordered
                if not l.figure
                and not l.running
                and not l.column
                and l.right - l.left > geometry.widthPt * 0.5
            ),
            default=None,
        )
        for group_index, (level, group) in enumerate(groups):
            group, dropped = join_words(group, joiner)
            stats["hyphens"] += dropped
            first = group[0]
            ident = f"{first.page}-{first.index}"
            ref = f"page{first.page}#block{first.index}"
            left = min(l.left for l in group)
            top = min(l.top for l in group)
            bounds = Bounds(
                page=first.page,
                xPt=left,
                yPt=top,
                widthPt=max(l.right for l in group) - left,
                heightPt=max(l.bottom for l in group) - top,
            )
            front_type = front_pages.get(first.page)
            if front_type == "Cover":
                role = "cover"
            elif front_type == "Title page":
                role = (
                    "title-art"
                    if first.asset
                    else "author-name"
                    if group[-1].index == ordered[-1].index
                    else "subtitle"
                )
            elif front_type == "Copyright":
                role = "imprint"
            elif first.table:
                role = "ruled-table"
            elif first.asset:
                role = "ornament" if first.asset in decorative else "illustration"
            elif first.running:
                role = "margin"
            elif divider:
                role = "division"
            elif level:
                role = "chapter-title" if first.page in illustrated else "section-title"
            else:
                role = "prose" if not first.ocr else "scan"
            if role == "prose" and body_left is not None and not first.column:
                inset = first.left - body_left
                if (
                    0.85 * body_size <= inset <= 2 * body_size
                    and len(group) > 1
                    and abs(group[1].left - body_left) < 2
                ):
                    role = "indented"
                elif group_index + 1 < len(groups):
                    following = groups[group_index + 1][1][0]
                    if following.asset in decorative or (
                        not following.figure
                        and not groups[group_index + 1][0]
                        and 0 <= following.top - group[-1].bottom < 0.4 * body_size
                    ):
                        role = "compact"
            split_label = (
                level
                and len(group) > 1
                and (
                    divider
                    or first.text.lower().startswith(("part ", "chapter "))
                    or first.text.lower() == "introduction"
                )
            )
            if split_label and first.text.lower().startswith("part "):
                role = "part-title"
            title_line = group[1] if split_label else first
            family = family_name(title_line.words[0].font) or None
            point_size = (
                round(first.size / body_size * 12, 1) if not first.figure else None
            )
            prose = role in PROSE
            last = group[-1]
            column = [
                l
                for l in ordered
                if l.column == last.column and not l.figure and not l.running
            ]
            edges = (
                (min(l.left for l in column), max(l.right for l in column))
                if column
                else (0, geometry.widthPt)
            )
            if previous and prose and not level:
                block, tail, tail_edges = previous
                moved = tail.page != first.page or tail.column != first.column
                if moved and flows(
                    tail,
                    first,
                    tail_edges,
                    len(group) > 1
                    and first.left - group[1].left > 0.5 * first.size
                    or first.left - edges[0] > 0.5 * first.size,
                ):
                    stats["joinedPages"] += tail.page != first.page
                    drops = close_up(tail, first, joiner)
                    if drops:
                        block.runs[-1].text = block.runs[-1].text[:-1]
                        stats["hyphens"] += drops
                    spans = runs(group)
                    if not first.words[0].glued:
                        if block.runs[-1].href:
                            block.runs.append(Run(text=" "))
                        else:
                            block.runs[-1].text += " "
                    head = spans[0]
                    if (block.runs[-1].marks, block.runs[-1].href) == (
                        head.marks,
                        head.href,
                    ):
                        block.runs[-1].text += head.text
                        spans = spans[1:]
                    block.runs.extend(spans)
                    previous = block, last, edges
                    continue
            if (prose or role in ("scan", "margin")) and abs(point_size - 12) < 0.6:
                point_size = (
                    max(11.5, min(12, round(body_size / 1.17 * 2) / 2))
                    if prose and measure
                    else 12
                )
            spec = Style(
                sourceName=role,
                fontFamily=family,
                sizePt=point_size,
                lineHeight=leading if prose else None,
                alignment="justify" if prose and measure else None,
            )
            signature = (role, family, point_size)
            if signature not in style_keys:
                index = sum(k[0] == role for k in style_keys) + 1
                name = role if index == 1 else f"{role}-{index}"
                style_keys[signature] = name
                styles[name] = spec
            style = style_keys[signature]
            spans = [] if first.figure else runs(group)
            if (
                front_pages.get(first.page) == "Title page"
                and len(first.words) > 4
                and all(len(w.text) == 1 and w.text.isupper() for w in first.words)
            ):
                gaps = [b.left - a.right for a, b in zip(first.words, first.words[1:])]
                if max(gaps) > 1.6 * median(gaps) and len(spans) == 1:
                    spans[0].text = "".join(
                        (" " if i and gaps[i - 1] > 1.6 * median(gaps) else "")
                        + word.text
                        for i, word in enumerate(first.words)
                    )
                    warn(
                        "tracking",
                        first.page,
                        "Review inferred word spaces in the letter-spaced title.",
                    )
            if split_label:
                label_family = family_name(first.words[0].font) or None
                if label_family not in label_styles:
                    key = (
                        "section-label"
                        if not label_styles
                        else f"section-label-{len(label_styles) + 1}"
                    )
                    label_styles[label_family] = key
                    styles[key] = Style(
                        sourceName="PDF section label", fontFamily=label_family
                    )
                spans = runs(group[:1])
                for span in spans:
                    span.style = label_styles[label_family]
                spans[-1].text += " "
                spans += runs(group[1:])
            front = (
                front_pages.get(first.page) if first.index == ordered[0].index else None
            )
            starts_section = bool((level and not divider) or not sections or front)
            anchor = {
                "Title page": "title-page",
                "Cover": "cover",
                "Copyright": "copyright",
            }.get(front, f"section-{ident}")
            if starts_section:
                if anchor in anchors:
                    anchor = f"section-{ident}"
                anchors.add(anchor)
            block = Block(
                id=anchor if starts_section else f"b{ident}",
                type="table"
                if first.table
                else "image"
                if first.asset
                else "heading"
                if level
                else "paragraph",
                level=2 if divider else 1 if level else None,
                style=style,
                assetId=first.asset,
                sourceRef=ref,
                bounds=bounds,
                runs=spans,
                rows=cells(first, ident, joiner, stats) if first.table else [],
            )
            previous = (
                (block, last, edges)
                if prose and geometry.number not in front_pages
                else None
            )
            if starts_section:
                if level:
                    warn(
                        "inferred_heading",
                        first.page,
                        f"“{first.text}” was read as a chapter heading.",
                    )
                sections.append(
                    Section(
                        id=f"c{len(sections) + 1}",
                        role=(
                            "part"
                            if first.text.lower().startswith("part ")
                            else "chapter"
                        )
                        if level
                        else "front",
                        sourceRef=ref,
                        blocks=[],
                    )
                )
                toc.append(
                    Node(
                        label=" ".join(l.text for l in group)
                        if level
                        else front or meta.title,
                        target=block.id,
                    )
                )
            sections[-1].blocks.append(block)
        if (
            front_pages.get(geometry.number) == "Copyright"
            and len(sections) > start_index
        ):
            sections[-1].blocks = structure_imprint(sections[-1].blocks, styles)
    if not sections:
        raise Refusal("pdf_no_text", "Only running matter was found.")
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
    expected = "".join("".join(inventory).split())
    actual = "".join(
        "".join(r.text or "" for b in book.blocks() for r in b.runs).split()
    )
    if not same_words(expected, actual, stats["hyphens"]):
        raise Refusal("content_check", "PDF word inventory mismatch. Review original.")
    stats["retainedWords"] = len(inventory)
    stats["reviewRequired"] = bool(warnings)
    return book, stats


def same_words(expected, actual, hyphens):
    """Allow exactly the counted line-end hyphens to be missing, and nothing else."""
    if len(expected) - len(actual) != hyphens:
        return False
    if not hyphens:
        return expected == actual
    i = 0
    for char in expected:
        if i < len(actual) and actual[i] == char:
            i += 1
        elif char not in "-\u2010\u00ad":
            return False
    return i == len(actual)


def cells(line, ident, joiner, stats):
    rows = []
    for r, row in enumerate(line.table):
        bold = all(
            re.search("bold|black", w.font, re.IGNORECASE)
            for content, _, _ in row
            for inner in content
            for w in inner.words
        ) and any(content for content, _, _ in row)
        result = []
        for c, (content, tall, wide) in enumerate(row):
            content, dropped = join_words(content, joiner)
            stats["hyphens"] += dropped
            inner = Block(
                id=f"cell{ident}-{r}-{c}",
                type="paragraph",
                sourceRef=f"page{line.page}#block{line.index}",
                runs=runs(content),
            )
            result.append(
                Cell(blocks=[inner], rowSpan=tall, colSpan=wide, header=bold and not r)
            )
        rows.append(result)
    return rows
