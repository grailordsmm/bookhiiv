"""Word boxes in top-left PDF points, line grouping and conservative reading order."""

import itertools
import re
from dataclasses import dataclass
from statistics import median

from ..model import Run
from ..reasons import Refusal
from ..word_chapters import NUMBER


@dataclass
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    size: float
    font: str = ""
    confidence: float | None = None
    raised: bool = False
    href: str | None = None
    marks: tuple = ()
    # Printed directly after the previous word, across a line break.
    glued: bool = False


@dataclass
class Line:
    page: int
    words: list[Word]
    column: int = 0
    asset: str | None = None
    # Rows of (word lines, row span, column span) from a ruled table.
    table: list | None = None
    index: int = 0
    running: bool = False
    isolated: bool = False

    @property
    def left(self):
        return min(w.left for w in self.words)

    @property
    def right(self):
        return max(w.right for w in self.words)

    @property
    def top(self):
        return min(w.top for w in self.words)

    @property
    def bottom(self):
        return max(w.bottom for w in self.words)

    @property
    def size(self):
        return median(w.size for w in self.words)

    @property
    def text(self):
        return "".join(
            ("" if w.glued or not i else " ") + w.text for i, w in enumerate(self.words)
        )

    @property
    def figure(self):
        return self.asset is not None or self.table is not None

    @property
    def ocr(self):
        return self.words[0].confidence is not None


def native(page, fonts, height, number):
    words = []
    for cell in page.word_cells:
        rect = cell.rect
        if (
            cell.text_direction.value != "left_to_right"
            or abs(rect.r_y1 - rect.r_y0) > 0.1
            or rect.r_x1 <= rect.r_x0
            or "\ufffd" in cell.text
            or "(cid:" in cell.text
        ):
            raise Refusal(
                "pdf_complex",
                f"Review page {number} encoding or direction. Use fixed layout.",
            )
        box = rect.to_bounding_box().to_top_left_origin(page_height=height)
        font = fonts.get(cell.font_key)
        name = (
            str(font.get_object().get("/BaseFont", cell.font_name))
            if font
            else cell.font_name
        )
        words.append(
            Word(cell.text, box.l, box.t, box.r, box.b, box.height, name.lstrip("/"))
        )
    return words


ENDING = re.compile(r"[.!?…:][\"'”’»)\]*]*$")
MARKER = re.compile(r"(?:\d{1,3}[.)]|[a-zA-Z][.)]|[•●▪■◦○–—*-])")


def lines(words, number):
    rows = []
    # Raised ordinals sit above the baseline. Anchor them to the adjacent
    # number before grouping rows, without changing their physical bounds.
    baseline = {}
    by_edge = sorted(words, key=lambda w: w.right)
    for word in words:
        if word.confidence is None and word.text.lower() in {"st", "nd", "rd", "th"}:
            for base in by_edge:
                if base.right > word.left + 1:
                    break
                if (
                    base.text[-1:].isdigit()
                    and word.left - base.right < 1.5
                    and word.size < base.size * 0.8
                    and abs(word.top - base.top) < base.size * 0.25
                    and word.bottom < base.bottom
                ):
                    word.raised = True
                    baseline[id(word)] = base.bottom
                    break

    def bottom(w):
        return baseline.get(id(w), w.bottom)

    for word in sorted(words, key=lambda w: (bottom(w), w.left)):
        if not rows or abs(bottom(rows[-1][0]) - bottom(word)) > max(
            2, word.size * 0.32
        ):
            rows.append([])
        rows[-1].append(word)
    result = []
    for row in rows:
        group = []
        for word in sorted(row, key=lambda w: w.left):
            gap = max(18, 1.7 * word.size)
            if len(group) == 1 and MARKER.fullmatch(group[0].text):
                gap *= 2
            if group and word.left - group[-1].right > gap:
                result.append(Line(number, group))
                group = []
            group.append(word)
        result.append(Line(number, group))
    return result


def reading_order(content, width, rules=()):
    ordered = sorted(content, key=lambda l: (l.top, l.left))
    pairs = []
    for a, b in itertools.pairwise(ordered):
        if min(a.bottom, b.bottom) - max(a.top, b.top) > 0.4 * min(a.size, b.size):
            left, right = sorted((a, b), key=lambda l: l.left)
            if left.right >= right.left or left.figure or right.figure:
                raise Refusal(
                    "pdf_complex",
                    f"Overlapping elements on page {a.page}. Use fixed layout.",
                )
            pairs.append((left, right))
    if not pairs:
        return ordered
    # Require a continuous gutter and multiple aligned rows, not a guessed split.
    x1 = max(a.right for a, _ in pairs)
    x2 = min(b.left for _, b in pairs)
    if (
        len(pairs) < 3
        or x2 - x1 < width * 0.04
        or x2 < width * 0.32
        or x1 > width * 0.68
    ):
        raise Refusal(
            "pdf_complex",
            f"Uncertain reading order on page {ordered[0].page}. Use fixed layout.",
        )
    gutter = (x1 + x2) / 2
    top = min(a.top for a, _ in pairs)
    bottom = max(b.bottom for _, b in pairs)
    if any(
        rule.left < x1 - 2 and rule.right > x2 + 2 and top < rule.top < bottom
        for rule in rules
    ):
        # Rules between rows mean a table, not two columns of prose.
        raise Refusal(
            "pdf_complex", f"Open table on page {ordered[0].page}. Use fixed layout."
        )
    for line in ordered:
        if line.bottom <= top:
            line.column = 0
        elif line.top >= bottom:
            line.column = 3
        elif line.right <= gutter:
            line.column = 1
        elif line.left >= gutter:
            line.column = 2
        else:
            raise Refusal(
                "pdf_complex",
                f"Ambiguous column boundary on page {line.page}. Use fixed layout.",
            )
    return sorted(ordered, key=lambda l: (l.column, l.top, l.left))


FOLIO = r"(?:\d{1,4}|[ivxlcdm]+)"


def margin_key(line, height):
    if line.figure or len(line.text) > 90:
        return None
    edge = (
        "top"
        if line.bottom <= height * 0.09
        else "bottom"
        if line.top >= height * 0.91
        else None
    )
    if not edge:
        return None
    value = line.text.strip().casefold()
    if not any(c.isalnum() for c in value):
        return None
    if "|" in value:
        parts = [v.strip() for v in value.split("|")]
        if len(parts) == 2 and any(re.fullmatch(FOLIO, v) for v in parts):
            value = "|".join("#folio" if re.fullmatch(FOLIO, v) else v for v in parts)
    if re.fullmatch(
        rf"[\s\[(–—-]*(?:(?:page|página|seite)\s*)?{FOLIO}(?:\s+of\s+\d+)?[\s\])–—.-]*",
        value,
    ):
        value = "#folio"
    elif not NUMBER.match(value):
        # A page number set next to the running title, on either side.
        value = re.sub(r"^\d{1,4}\s+(?=.*[^\W\d_]{2})", "#folio ", value)
        value = re.sub(r"(?<=[^\W\d_]{2})(.*?)\s+\d{1,4}$", r"\1 #folio", value)
    return edge, value


def heading(line, body_size):
    if len(line.text) > 100 or line.figure:
        return False
    if not line.ocr and line.size >= body_size * 1.35:
        return True
    match = NUMBER.match(line.text)
    return bool(match and re.fullmatch(r"(?:\s*[:—–-].*)?", line.text[match.end() :]))


def continuation(a, b, measure=None):
    if MARKER.fullmatch(b.words[0].text) and (
        MARKER.fullmatch(a.words[0].text) or ENDING.search(a.text)
    ):
        return False
    # In justified print prose a short line with room for the next word is
    # evidence of a paragraph end, even where the leading stays constant.
    if (
        measure
        and not a.column
        and not a.ocr
        and abs(a.left - b.left) < 2
        and measure - (a.right - a.left)
        > max(a.size, b.words[0].right - b.words[0].left + a.size * 0.35)
    ):
        return False
    return (
        a.column == b.column
        and a.ocr == b.ocr
        and a.page == b.page
        and abs(a.size - b.size) <= max(2, 0.18 * a.size)
        and b.top - a.bottom < 0.8 * max(a.size, b.size)
        and b.left - a.left < 0.9 * a.size
    )


def runs(group):
    spans = []
    for line in group:
        prev = None
        for word in line.words:
            marks = []
            if re.search("bold|black", word.font, re.IGNORECASE):
                marks.append("bold")
            if re.search("italic|oblique", word.font, re.IGNORECASE):
                marks.append("italic")
            marks.extend(m for m in ("underline", "strike") if m in word.marks)
            if word.raised:
                marks.append("superscript")
            space = (
                " "
                if spans
                and not word.raised
                and not word.glued
                and (prev is None or word.left - prev.right > word.size * 0.08)
                else ""
            )
            if spans and spans[-1].marks == marks and spans[-1].href == word.href:
                spans[-1].text += space + word.text
            else:
                if space and word.href:
                    # Keep the space out of the link that starts here.
                    if spans[-1].href:
                        spans.append(Run(text=space))
                    else:
                        spans[-1].text += space
                    space = ""
                spans.append(Run(text=space + word.text, marks=marks, href=word.href))
            prev = word
    return spans


def flows(a, b, edges, indent):
    """Whether b, atop a new page or column, continues the paragraph that a ends."""
    if (
        a.figure
        or b.figure
        or a.ocr != b.ocr
        or abs(a.size - b.size) > 0.6
        or not any(c.isalnum() for c in a.text)
        or ENDING.search(a.text)
    ):
        return False
    start = next((c for c in b.text if c.isalnum()), "")
    if start.islower():
        return True
    left, right = edges
    return bool(start) and a.right - left >= 0.85 * (right - left) and not indent


def opening_lines(body, width, height):
    """A centered display heading separated from the first body paragraph."""
    group = []
    for line in body[:5]:
        if (
            line.figure
            or line.ocr
            or abs(line.left + line.right - width) > width * 0.09
        ):
            break
        if not group and not height * 0.1 < line.top < height * 0.45:
            break
        if group and line.top - group[-1].bottom > 4 * line.size:
            break
        if not (
            re.fullmatch(
                rf"part\s+(?:\d+|[ivxlcdm]+)|{NUMBER.pattern}|introduction|prologue|epilogue",
                line.text,
                re.IGNORECASE,
            )
            or "bold" in line.words[0].font.lower()
        ):
            break
        group.append(line)
    if (
        group
        and len(group) < len(body)
        and body[len(group)].top - group[-1].bottom < group[-1].size
    ):
        return []
    return group
