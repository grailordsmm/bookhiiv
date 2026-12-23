"""Decide file names, IDs, classes and spans for clean generated XHTML."""

import re
from dataclasses import dataclass, replace
from itertools import groupby

from .numbers import ENGLISH, TEENS, TENS, UNITS
from .word_structure import WORD_ROLES

SANS = {"Montserrat", "HelveticaLT", "Oswald", "Helvetica", "Arial"}
PDF_FAMILIES = {
    "HelveticaLT": '"Helvetica LT Std Cond Blk", "HelveticaLT", sans-serif',
    "Oswald": '"Oswald Light", "Oswald", sans-serif',
    "Montserrat": '"Montserrat (TT)", "Montserrat", sans-serif',
}
INHERITED = ("font-family", "font-size", "color", "text-transform")
# File names for sections that open with a recognized element or label.
FILES = {
    "book-title": "title-page",
    "title-page": "title-page",
    "cover": "cover",
    "contents-title": "contents",
    "table-of-contents": "contents",
    "contents": "contents",
    "acknowledgements": "acknowledgments",
    **{
        name: name
        for name in (
            "half-title",
            "copyright",
            "dedication",
            "epigraph",
            "foreword",
            "preface",
            "introduction",
            "prologue",
            "epilogue",
            "afterword",
            "acknowledgments",
            "about-the-author",
            "other-books",
            "appendix",
            "glossary",
            "references",
            "bibliography",
            "endnotes",
            "index",
            "author-contact",
            "author-note",
        )
    },
}
ROMAN = r"(?=[ivxlc])(?:c?(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3}))"
NUMBERED = re.compile(
    rf"(?:(?P<word>chapter\s+)|)(?P<n>\d{{1,3}}|{ENGLISH}|{ROMAN})"
    r"(?=$|\s*[:.—–-]|(?(word)\s|(?!)))",
    re.IGNORECASE,
)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").casefold()).strip("-")


def printed_number(label):
    found = NUMBERED.match(label.strip())
    if not found:
        return None
    value = found["n"].casefold()
    if value.isdigit():
        return int(value)
    if re.fullmatch(ROMAN, value):
        digits = [{"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}[c] for c in value]
        following = [*digits[1:], 0]
        return sum(-d if d < n else d for d, n in zip(digits, following, strict=True))
    total = 0
    for word in re.split(r"[\s‑-]+", value):
        if word in UNITS.split("|"):
            total += UNITS.split("|").index(word) + 1
        elif word in TEENS.split("|"):
            total += TEENS.split("|").index(word) + 10
        elif word in TENS.split("|"):
            total += (TENS.split("|").index(word) + 2) * 10
        elif word == "hundred":
            total = 100
    return total


def opening_role(book, block):
    """The detected role, or the one its Word style names."""
    if block.wordRole or not block.style:
        return block.wordRole
    return WORD_ROLES.get(book.styles[block.style].sourceName.strip().casefold())


def file_names(book, labels, reserved):
    """Name each section after what it is, such as chapter-3 or dedication."""
    sections = list(book.chapters())
    kinds = {}
    for s in sections:
        first = s.blocks[0] if s.blocks else None
        kinds[s.id] = (
            (first and (FILES.get(opening_role(book, first)) or FILES.get(first.id)))
            or FILES.get(slug(labels.get(s.id)))
            or ("book" if len(sections) == 1 and s.role != "chapter" else None)
            or {"front": "front-matter", "back": "back-matter"}.get(s.role, s.role)
        )
    chapters = [s.id for s in sections if kinds[s.id] == "chapter"]
    numbers = {k: printed_number(labels.get(k, "")) for k in chapters}
    found = [n for n in numbers.values() if n]
    if len(set(found)) != len(found) or 2 * len(found) < len(chapters):
        numbers = {k: i for i, k in enumerate(chapters, 1)}
    names, taken, parts = {}, set(reserved), 0
    for s in sections:
        kind = kinds[s.id]
        if kind == "part":
            parts += 1
            name = f"part-{parts}"
        elif kind == "chapter" and numbers[s.id]:
            name = f"chapter-{numbers[s.id]}"
        else:
            kind = name = "section" if kind == "chapter" else kind
        base, n = name, 1
        while name in taken:
            n += 1
            name = f"{base}-{n}"
        taken.add(name)
        names[s.id] = name
    return names


def text_runs(book, block):
    """Runs as they are marked up. Headings are bold without extra tags."""
    if book.source.format != "pdf" and block.level:
        words = [r for r in block.runs if r.text and r.text.strip()]
        if words and all("bold" in r.marks for r in words):
            return [
                r.model_copy(update={"marks": [m for m in r.marks if m != "bold"]})
                for r in block.runs
            ]
    return block.runs


@dataclass(frozen=True)
class Piece:
    """Text that shares every tag. A line break has no text."""

    text: str | None
    link: str | None = None
    note: str | None = None
    span: str | None = None
    marks: tuple[str, ...] = ()


def joined(pieces):
    """Merge neighbours that differ only in their text."""
    result = []
    for piece in pieces:
        if (
            result
            and piece.text is not None
            and result[-1].text is not None
            and replace(result[-1], text="") == replace(piece, text="")
        ):
            result[-1] = replace(piece, text=result[-1].text + piece.text)
        else:
            result.append(piece)
    return result


def trimmed(pieces):
    """Move spaces at the edge of bold or italic text outside its tags."""
    result = []
    for i, piece in enumerate(pieces):
        if not piece.text or not {"bold", "italic"} & {*piece.marks}:
            result.append(piece)
            continue
        before = pieces[i - 1].marks if i else ()
        after = pieces[i + 1].marks if i + 1 < len(pieces) else ()

        def space(text, *sides, piece=piece):
            marks = tuple(
                m
                for m in piece.marks
                if m not in ("bold", "italic") or all(m in side for side in sides)
            )
            return replace(piece, text=text, marks=marks)

        core = piece.text.strip()
        if not core:
            result.append(space(piece.text, before, after))
            continue
        lead = piece.text[: len(piece.text) - len(piece.text.lstrip())]
        tail = piece.text[len(piece.text.rstrip()) :]
        if lead:
            result.append(space(lead, before))
        result.append(replace(piece, text=core))
        if tail:
            result.append(space(tail, after))
    return joined(result)


def links_of(pieces):
    """Each link once, even when formatting splits its text."""
    groups = groupby(pieces, lambda p: (p.text is None, p.link))
    return [link for (_, link), _ in groups if link]


def font_family(book, name, embedded):
    if not name or not re.fullmatch(r"[\w -]+", name):
        return None
    if book.source.format == "pdf" and name in PDF_FAMILIES and name not in embedded:
        return PDF_FAMILIES[name]
    return f'"{name}", ' + ("sans-serif" if name in SANS else "serif")


def character_styles(book, style, embedded):
    return {
        "font-family": font_family(book, style.fontFamily, embedded),
        "font-size": style.sizePt,
        "color": style.color,
        "text-transform": "uppercase" if style.allCaps else None,
    }


def length(points, unit):
    value = round(points / 12, 3)
    return f"{value:g}{unit}" if value else "0"


def declarations(style, characters, title, scale=1):
    """CSS for one style. Scale keeps lengths when the font size is raised."""
    values = [
        (name, length(v * scale, "em"))
        for name, v in (
            ("text-indent", style.indentPt),
            ("margin-top", style.beforePt),
            ("margin-bottom", style.afterPt),
            ("margin-left", style.leftIndentPt),
            ("margin-right", style.rightIndentPt),
        )
        if v is not None
    ]
    # A justified heading stretches its words when it wraps on a phone.
    align = "left" if title and style.alignment == "justify" else style.alignment
    if align:
        values.append(("text-align", align))
    if style.lineHeight:
        values.append(("line-height", f"{style.lineHeight:g}"))
    return tuple(values) + inline(characters)


def inline(characters):
    return tuple(
        (name, length(v, "rem") if name == "font-size" else v)
        for name, v in characters.items()
        if v is not None
    )


class Markup:
    """One consistent plan for writing a book and for checking the result."""

    def __init__(self, book, mode, cover_page, reserved=()):
        self.book = book
        self.pdf = book.source.format == "pdf"
        blocks = {}
        for section in book.chapters():
            for root in section.blocks:
                for b in root.walk():
                    blocks[b.id] = section.id
        labels, targets = {}, set()
        pending = list(reversed(book.toc))
        while pending:
            node = pending.pop()
            labels.setdefault(blocks[node.target], node.label)
            targets.add(node.target)
            pending.extend(reversed(node.children))
        self.labels = labels
        self.files = file_names(
            book, labels, {"nav", *(["cover"] if cover_page else [])}
        )
        openers = {s.blocks[0].id for s in book.chapters() if s.blocks}
        notes, captions = set(), set()
        for b in book.blocks():
            if b.captionId and blocks[b.captionId] == blocks[b.id]:
                captions.add(b.captionId)
            for r in b.runs:
                if r.target:
                    targets.add(r.target)
                if r.noteId:
                    notes.add(r.noteId)
        self.ids, counts = {}, {}
        for b in book.blocks():
            if b.id in notes:
                kind = "note"
            elif b.id in captions:
                kind = "caption"
            elif b.id in targets - openers:
                kind = "heading" if b.level else "target"
            else:
                continue
            counts[kind] = counts.get(kind, 0) + 1
            self.ids[b.id] = f"{kind}-{counts[kind]}"
        self.links = {
            key: self.files[section]
            + ".xhtml"
            + (f"#{self.ids[key]}" if key in self.ids and key not in openers else "")
            for key, section in blocks.items()
        }
        for key in notes:
            self.links[key] = f"{self.files[blocks[key]]}.xhtml#{self.ids[key]}"
        # The first mention of a note is where its return link leads.
        self.returns = {}
        for b in book.blocks():
            for r in b.runs:
                if r.noteId and r.noteId not in self.returns:
                    self.returns[r.noteId] = (
                        f"{self.files[blocks[b.id]]}.xhtml#{self.reference(r.noteId)}"
                    )
        self.images = self.name_images()
        self.fonts = (
            self.name_fonts() if mode in (None, "preserve") and self.pdf else {}
        )
        self.classes, self.spans, self.rules = {}, {}, ""
        self.known = set()
        if mode:
            self.name_styles(mode, reserved)

    def reference(self, note):
        return self.ids[note].replace("note-", "noteref-")

    def name_images(self):
        names = {}
        cover = self.book.metadata.coverAssetId
        for a in sorted(self.book.assets, key=lambda a: a.id != cover):
            if a.key not in names:
                is_cover = a.id == cover
                number = len(names) + (0 if cover else 1)
                stem = "cover" if is_cover else f"image-{number}"
                names[a.key] = f"images/{stem}.{a.key.rsplit('.', 1)[1]}"
        return names

    def name_fonts(self):
        names = {}
        for f in self.book.fonts:
            if f.key and f.key not in names:
                weight = {300: "-light", 700: "-bold"}.get(f.weight, "")
                stem = (slug(f.family) or "font") + weight + "-italic" * f.italic
                path = f"fonts/{stem}.{f.key[-3:]}"
                n = 1
                while path in names.values():
                    n += 1
                    path = f"fonts/{stem}-{n}.{f.key[-3:]}"
                names[f.key] = path
        return names

    def name_styles(self, mode, reserved):
        styles = self.book.styles
        if mode != "preserve":
            self.rules = ""
            return
        embedded = {f.family for f in self.book.fonts if f.key in self.fonts}
        titles = {
            b.style
            for b in self.book.blocks()
            if b.level
            or (b.style and styles[b.style].sourceName.casefold() in WORD_ROLES)
        }
        rules = []
        if self.pdf:
            for key, s in styles.items():
                chars = character_styles(self.book, s, embedded)
                rules.append((key, declarations(s, chars, key in titles)))
        else:
            names, taken = {}, set(reserved) | {*WORD_ROLES.values()}

            def name(kind, values):
                if not values:
                    return None
                if (kind, values) not in names:
                    label, n = kind, 1
                    while label in taken:
                        n += 1
                        label = f"{kind}-v{n}"
                    taken.add(label)
                    names[kind, values] = label
                    rules.append((label, values))
                return names[kind, values]

            for b in self.book.blocks():
                own = dict.fromkeys(INHERITED)
                if b.style:
                    own = character_styles(self.book, styles[b.style], embedded)
                merged, scale = self.shared(b, own, embedded)
                if b.style:
                    s = styles[b.style]
                    values = declarations(s, merged, b.style in titles, scale)
                    kind = slug(s.sourceName)
                    kind = kind if kind[:1].isalpha() else "text"
                    self.classes[b.id] = name(kind, values)
                for i, r in enumerate(b.runs):
                    if r.style:
                        chars = character_styles(self.book, styles[r.style], embedded)
                        extra = {
                            k: v
                            for k, v in chars.items()
                            if b.type == "note" or v != merged[k]
                        }
                        self.spans[b.id, i] = name("character", inline(extra))
        self.rules = "".join(
            f"\n.{key} {{" + "; ".join(f"{k}: {v}" for k, v in values) + "}"
            for key, values in rules
            if values
        )

    def shared(self, block, own, embedded):
        """Move formatting that every run repeats onto the paragraph itself."""
        words = [r for r in block.runs if r.text]
        # Notes scale their own text, so their runs keep explicit sizes.
        if not block.style or block.type == "note" or not words:
            return own, 1
        merged, scale = dict(own), 1
        for prop in INHERITED:
            values = set()
            for r in words:
                value = None
                if r.style:
                    style = self.book.styles[r.style]
                    value = character_styles(self.book, style, embedded)[prop]
                values.add(own[prop] if value is None else value)
            if len(values) != 1:
                continue
            value = values.pop()
            if value == own[prop]:
                continue
            if prop == "font-size":
                # A larger paragraph size would also widen smaller lines.
                size = own[prop] or (None if block.level else 12)
                if not size or value < size:
                    continue
                scale = size / value
            merged[prop] = value
        return merged, scale

    def block_class(self, block):
        """Classes the stylesheet uses. Anything else would only add noise."""
        role = block.wordRole or (
            "scene-break" if block.type == "sceneBreak" else block.type
        )
        names = []
        if block.style:
            source = self.book.styles[block.style].sourceName
            if not self.pdf and not block.wordRole and block.type == "paragraph":
                role = WORD_ROLES.get(source.strip().casefold(), role)
            if self.pdf:
                base = block.style.rsplit("-", 1)
                if len(base) == 2 and base[1].isdigit():
                    names.append(base[0])
                names.append(block.style)
            else:
                names.append(self.classes.get(block.id))
        names.append(role)
        if block.wordPosition and block.wordPosition.boundary:
            names.append("word-break")
        return " ".join(n for n in names if n in self.known) or None

    def span_class(self, block, i):
        run = block.runs[i]
        if not run.style:
            return None
        if self.pdf:
            names = [run.style]
            if run.style.startswith("section-label-"):
                names.insert(0, "section-label")
        else:
            names = [self.spans.get((block.id, i))]
        return " ".join(n for n in names if n in self.known) or None

    def pieces(self, block):
        """The block's text as it is tagged, in the fewest possible pieces."""
        result = []
        for i, r in enumerate(text_runs(self.book, block)):
            if r.br:
                result.append(Piece(None))
                continue
            target = r.target or r.noteId
            result.append(
                Piece(
                    r.text,
                    r.href or (self.links[target] if target else None),
                    r.noteId,
                    self.span_class(block, i),
                    tuple(r.marks),
                )
            )
        return trimmed(joined(result))
