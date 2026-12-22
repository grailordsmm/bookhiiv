"""Word boxes in top-left PDF points, line grouping and conservative reading order."""

import itertools
import re
from dataclasses import dataclass
from statistics import median

from ..model import Run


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


@dataclass
class Line:
    page: int
    words: list[Word]
    column: int = 0
    asset: str | None = None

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
        return " ".join(w.text for w in self.words)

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
            raise ValueError(
                f"Review page {number} encoding or direction. Use fixed layout."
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
            if group and word.left - group[-1].right > max(18, 1.7 * word.size):
                result.append(Line(number, group))
                group = []
            group.append(word)
        result.append(Line(number, group))
    return result


def reading_order(content, width):
    ordered = sorted(content, key=lambda l: (l.top, l.left))
    pairs = []
    for a, b in itertools.pairwise(ordered):
        if min(a.bottom, b.bottom) - max(a.top, b.top) > 0.4 * min(a.size, b.size):
            left, right = sorted((a, b), key=lambda l: l.left)
            if left.right >= right.left or left.asset or right.asset:
                raise ValueError(
                    f"Overlapping elements on page {a.page}. Use fixed layout."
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
        raise ValueError(
            f"Uncertain reading order on page {ordered[0].page}. Use fixed layout."
        )
    gutter = (x1 + x2) / 2
    top = min(a.top for a, _ in pairs)
    bottom = max(b.bottom for _, b in pairs)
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
            raise ValueError(
                f"Ambiguous column boundary on page {line.page}. Use fixed layout."
            )
    return sorted(ordered, key=lambda l: (l.column, l.top, l.left))


def margin_key(line, height):
    if line.asset or len(line.text) > 90:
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
    folio = r"(?:\d+|[ivxlcdm]+)"
    if "|" in value:
        parts = [v.strip() for v in value.split("|")]
        if len(parts) == 2 and any(re.fullmatch(folio, v) for v in parts):
            value = "|".join("#folio" if re.fullmatch(folio, v) else v for v in parts)
    if re.fullmatch(r"(?:page\s*)?" + folio, value):
        value = "#folio"
    return edge, value


def heading(line, body_size):
    if len(line.text) > 100 or line.asset:
        return False
    return (not line.ocr and line.size >= body_size * 1.35) or bool(
        re.fullmatch(
            r"chapter\s+(?:[0-9]+|[ivxlcdm]+|[a-z]+)(?:\s*[:—-].*)?",
            line.text,
            re.IGNORECASE,
        )
    )


def continuation(a, b, measure=None):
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
            if word.raised:
                marks.append("superscript")
            space = (
                " "
                if spans
                and not word.raised
                and (prev is None or word.left - prev.right > word.size * 0.08)
                else ""
            )
            if spans and spans[-1].marks == marks:
                spans[-1].text += space + word.text
            else:
                spans.append(Run(text=space + word.text, marks=marks))
            prev = word
    return spans


def opening_lines(body, width, height):
    """A centered display heading separated from the first body paragraph."""
    group = []
    for line in body[:5]:
        if line.asset or line.ocr or abs(line.left + line.right - width) > width * 0.09:
            break
        if not group and not height * 0.1 < line.top < height * 0.45:
            break
        if group and line.top - group[-1].bottom > 4 * line.size:
            break
        if not (
            re.fullmatch(
                r"(?:part|chapter)\s+(?:\d+|[ivxlcdm]+)|introduction|prologue|epilogue",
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
