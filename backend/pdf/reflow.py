"""Build a reflowable book from text geometry and selective local OCR."""

import itertools
import os
from collections import Counter, defaultdict
from hashlib import sha256
from statistics import median

from PIL import ImageDraw

from ..model import Asset, Block, Book, Bounds, Node, Section, Style
from .fonts import collect_fonts, family_name
from .imprint import structure_imprint
from .layout import (
    Line,
    Word,
    continuation,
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


def artwork(image, n, box, assets, files):
    data = png(image)
    key = sha256(data).hexdigest() + ".png"
    files[key] = data
    if sum(map(len, files.values())) > 40_000_000:
        raise ValueError("Extracted image budget exceeded")
    asset = Asset(
        id=f"img{len(assets) + 1}",
        key=key,
        sourceRef=f"page{n}#image{len(assets) + 1}",
        mediaType="image/png",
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
            and not line.asset
            and not rows[-1].asset
            and abs(line.bottom - rows[-1].bottom) < 1
            and rows[-1].right < line.left
        ):
            rows[-1].words.extend(line.words)
        else:
            rows.append(line)
    return rows


def ruled_header(page, geometry, content):
    """Join folio and running title only above one isolated top rule."""
    if len(page.shapes) != 1 or page.bitmap_resources:
        return False
    rule = page.shapes[0]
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


def print_art(page, geometry, pdf, words, assets, files, warn):
    n = geometry.number
    w, h = geometry.widthPt, geometry.heightPt
    points = [pt for shape in page.shapes for pt in shape.points]
    if not points or page.bitmap_resources:
        raise ValueError(f"Unsupported graphics on page {n}. Use fixed layout.")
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
        and page.shapes[0].line_width <= 1
        and words
        and top > max((word.bottom for word in words), default=h)
    ):
        image = render(pdf, n - 1, 2).crop(
            (0, int(top * 2), round(w * 2), round(bottom * 2))
        )
        rule = artwork(image, n, (0, top, w, bottom), assets, files)
        assets[-1].decorative = True
        return [rule]
    raise ValueError(f"Complex graphics on page {n}. Use fixed layout.")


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
            raise ValueError(f"Too many image regions on page {n}. Use fixed layout.")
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
        if not illustration and (fraction >= 0.12 or not words):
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
        objects.append(artwork(crop, n, box, assets, files))
        warn(
            "image_review",
            n,
            "Retained an image without recognized text. Review alternative text.",
        )
    return objects


def extract_pdf(path, *, remove_running=False, extract_fonts=True, **kwargs):
    with open_pdf(path, **kwargs) as (pdf, _, source, meta):
        book, stats = analyze(pdf, source, meta, remove_running)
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


def analyze(pdf, source, meta, remove_running):
    assets, files, warnings = [], {}, []
    stats = {
        "pdfEngine": "docling-parse",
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
    front_pages = {}
    illustrated = set()
    ruled = set()
    for geometry in source.pages:
        n = geometry.number
        page = pdf.page(n - 1).get_page()
        crop = page.dimension.crop_bbox
        if (
            page.dimension.angle
            or crop.l
            or crop.b
            or abs(crop.width - geometry.widthPt) > 1
            or abs(crop.height - geometry.heightPt) > 1
        ):
            raise ValueError(
                f"Page {n} has rotation or unusual cropping. Use fixed layout."
            )
        if page.hyperlinks or page.widgets:
            raise ValueError(
                f"Page {n} contains links or complex graphics. Use fixed layout for appearance or review the original."
            )
        resources = pdf.reader.pages[n - 1].get("/Resources", {})
        if resources:
            resources = resources.get_object()
        fonts = resources.get("/Font")
        fonts = fonts.get_object() if fonts else {}
        words = native(page, fonts, geometry.heightPt, n)
        stats["nativeWords"] += len(words)
        if stats["nativeWords"] > 500000:
            raise ValueError("PDF exceeds word budget")
        if not words and not page.shapes and not page.bitmap_resources:
            if render(pdf, n - 1, 2).convert("RGB").getextrema() != ((255, 255),) * 3:
                raise ValueError(
                    f"No recoverable content on page {n}. Use fixed layout."
                )
            warn("blank_page", n, "Verified blank print page omitted from reflow.")
            stats.setdefault("blankPages", []).append(n)
            all_pages.append([])
            continue
        if any("'" in w.text or '"' in w.text for w in words):
            restore_quotes(words, pdf.reader.pages[n - 1].extract_text())
        content = lines(words, n)
        if illustrated_opener(content, geometry, page):
            illustrated.add(n)
            warn(
                "chapter_art",
                n,
                "Preserved the illustration below a display heading. Review image text and alternative text.",
            )
        if ruled_header(page, geometry, content):
            ruled.add(n)
            warn(
                "header_rule",
                n,
                "Omitted a thin rule under the running header in reflow.",
            )
        elif page.shapes:
            art = print_art(page, geometry, pdf, words, assets, files, warn)
            if art:
                if not assets[-1].decorative:
                    front_pages[n] = "Title page"
                content.extend(art)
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
                    front_pages[n] = "Cover"
                    warn(
                        "cover_review",
                        n,
                        "Full-page artwork retained as cover. Verify cover and alternative text.",
                    )
        if n not in front_pages:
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
                illustration=n in illustrated,
            )
        if not content:
            raise ValueError(f"No recoverable content on page {n}. Use fixed layout.")
        if n <= 8 and any(
            line.text.casefold().startswith("copyright ") for line in content
        ):
            front_pages[n] = "Copyright"
            content = lines_for_imprint(content)
            warn(
                "imprint_review",
                n,
                "Review front matter and publication identifiers grouped by row.",
            )
        if sum(len(line.words) for line in content) > 10000:
            raise ValueError("Page word limit exceeded")
        for line in content:
            key = margin_key(line, geometry.heightPt)
            if key:
                margins[key].add(n)
        all_pages.append(content)

    recurring = {
        key
        for key, pages in margins.items()
        if len(pages) >= max(2, len(pdf) * 0.6)
        or ("#folio" in key[1] and len(pages) >= 3)
    }
    # Require a repeated, near-identical full measure across the document.
    widths = Counter(
        round(line.right - line.left)
        for content, geometry in zip(all_pages, source.pages, strict=True)
        for line in content
        if not line.ocr
        and not line.asset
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
        if not line.asset and not line.ocr
        for w in line.words
    ]
    body_size = median(sizes) if sizes else 12
    steps = [
        (b.top - a.top) / body_size
        for page in all_pages
        for a, b in itertools.pairwise(page)
        if not a.asset
        and not b.asset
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
    total = 0
    for content, geometry in zip(all_pages, source.pages, strict=True):
        if not content:
            continue
        body = []
        for line in content:
            key = margin_key(line, geometry.heightPt)
            if key in recurring or (
                line is content[0] and line.page in ruled and len(ruled) >= 3
            ):
                stats["runningMatter"].append(
                    {
                        "page": line.page,
                        "edge": key[0] if key else "top",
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
            if folder := os.getenv("BOOKHIIV_DOCLING_ARTIFACTS"):
                from .review import check_order

                try:
                    status = check_order(pdf.raw, geometry.number, ordered, folder)
                except (ImportError, OSError, RuntimeError, ValueError):
                    status = "unavailable"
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
                if not line.asset and not line.ocr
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
                not l.asset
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
            level = heading(line, size) and geometry.number not in front_pages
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
                and not line.asset
                and not groups[-1][1][-1].asset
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
                not l.asset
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
                if not l.asset
                and not l.column
                and l.right - l.left > geometry.widthPt * 0.5
            ),
            default=None,
        )
        for group_index, (level, group) in enumerate(groups):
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
            front_type = front_pages.get(first.page)
            if front_type == "Cover":
                role = "cover"
            elif front_type == "Title page":
                role = (
                    "title-art"
                    if first.asset
                    else "byline"
                    if group[-1] is ordered[-1]
                    else "subtitle"
                )
            elif front_type == "Copyright":
                role = "imprint"
            elif first.asset:
                role = "ornament" if first.asset in decorative else "illustration"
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
                        not following.asset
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
                round(first.size / body_size * 12, 1) if not first.asset else None
            )
            prose = role in ("prose", "compact", "indented")
            if (prose or role == "scan") and abs(point_size - 12) < 0.6:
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
            spans = [] if first.asset else runs(group)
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
            front = front_pages.get(first.page) if first is ordered[0] else None
            starts_section = bool((level and not divider) or not sections or front)
            anchor = {
                "Title page": "title-page",
                "Cover": "cover",
                "Copyright": "copyright",
            }.get(front, f"section-{len(sections) + 1}")
            if starts_section:
                if anchor in anchors:
                    anchor = f"section-{len(sections) + 1}"
                anchors.add(anchor)
            block = Block(
                id=anchor if starts_section else f"b{total}",
                type="image" if first.asset else "heading" if level else "paragraph",
                level=2 if divider else 1 if level else None,
                style=style,
                assetId=first.asset,
                sourceRef=ref,
                bounds=bounds,
                runs=spans,
            )
            if starts_section:
                if level:
                    warn(
                        "inferred_heading",
                        first.page,
                        f"Review heading {block.id} inferred from page text and typography.",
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
    actual = "".join(r.text or "" for b in book.blocks() for r in b.runs)
    if "".join(expected.split()) != "".join(actual.split()):
        raise ValueError("PDF word inventory mismatch. Review original.")
    stats["retainedWords"] = len(inventory)
    stats["reviewRequired"] = bool(warnings)
    return book, stats
