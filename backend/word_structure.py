"""Local Word preset analysis. Work only on top-level blocks in reading order."""

import re
from collections import Counter

from .model import Node, Section
from .numbers import ENGLISH
from .word_chapters import BACK, FRONT, title_page_author
from .word_elements import NAMED, PRESS, SPECIAL, body_roles, opening_roles
from .word_layout import typography
from .word_review import review

WORD_ROLES = {
    "title": "book-title",
    "book title": "book-title",
    "subtitle": "subtitle",
    "author": "author-name",
    "author name": "author-name",
    "author-name": "author-name",
    "byline": "author-name",
    "publisher": "publisher",
    "copyright": "copyright",
    "dedication": "dedication",
    "epigraph": "epigraph",
    "part title": "part-title",
    "chapter number": "chapter-number",
    "chapter title": "chapter-title",
    "chapter subtitle": "chapter-subtitle",
    "section title": "section-title",
}
NUMBER = r"(?:[1-9]\d{0,2}|(?=[ivxlc]+$)l?x{0,3}(?:ix|iv|v?i{0,3})|" + ENGLISH + ")"
MARKER = re.compile(r"(?:chapter\s+)?" + NUMBER, re.IGNORECASE)
PART = re.compile(r"part\s+" + NUMBER + r"(?:\s*[:—-]\s*.+)?", re.IGNORECASE)
LEGAL = re.compile(
    r"^(?:©|\(c\)\s*\d{4}|copyright(?:\s+©|\s+\d{4}|$)|all rights reserved\b|isbn(?:-1[03])?[\s:]+[\d-]|first published\b|published by\b|no part of this (?:book|publication)\b)",
    re.IGNORECASE,
)


def short(value):
    return bool(
        value
        and len(value) <= 90
        and len(value.split()) <= 12
        and "\n" not in value
        and value[-1] not in ".,;:!?"
    )


def title_like(value):
    words = value.split()
    return (
        short(value)
        and value[0].isupper()
        and all(
            w[0].isupper()
            or w.lower()
            in {
                "a",
                "the",
                "of",
                "on",
                "for",
                "to",
                "in",
                "and",
                "at",
                "by",
                "from",
                "with",
                "an",
                "or",
            }
            or w.isdigit()
            for w in words
        )
    )


def _title_page(meta, opening, text, roles, boundary, display, english):
    first = opening[0]
    title = text[first]
    if meta.title and title.casefold() == meta.title.casefold():
        roles[first] = "book-title"
    if roles.get(first) not in (None, "book-title"):
        return
    if first not in roles and (
        not short(title)
        or MARKER.fullmatch(title)
        or PART.fullmatch(title)
        or title.casefold() in FRONT | BACK
    ):
        return

    looks_like_title = first in roles or title_like(title) or display(first)
    for pos, i in enumerate(opening[1:4], 1):
        value = text[i]
        if roles.get(i) in ("copyright", "dedication", "publisher"):
            break
        following = roles.get(opening[pos + 1]) if pos + 1 < len(opening) else None
        byline = (
            english
            and short(value)
            and re.fullmatch(r"by\s+.{2,80}", value, re.IGNORECASE)
        )
        name = (
            not roles.get(i)
            and title_like(value)
            and 2 <= len(value.split()) <= 5
            and not value.casefold().startswith(("the ", "a ", "an "))
        )
        adjacent = following in ("copyright", "dedication", "publisher") or (
            pos + 1 == len(opening) and boundary
        )
        if (
            byline
            or roles.get(i) == "author-name"
            or (name and adjacent and looks_like_title)
        ):
            roles[first] = "book-title"
            roles[i] = "author-name"
            if not meta.author or meta.author.lower() == "python-docx":
                meta.author = re.sub(r"^by\s+", "", value, flags=re.IGNORECASE)
            if pos == 2 and short(text[opening[1]]) and opening[1] not in roles:
                roles[opening[1]] = "subtitle"
            break
    if looks_like_title and (
        (len(opening) == 1 and boundary)
        or any(roles.get(i) in ("copyright", "dedication") for i in opening[1:5])
    ):
        roles[first] = "book-title"
    if roles.get(first) == "book-title":
        meta.title = meta.title or title


def element_counts(book):
    return dict(Counter(b.wordRole for b in book.blocks() if b.wordRole))


def prepare(book, *, overrides=None, rows=None):
    """Return a presentation copy and reviewable role assignments, never edited text."""
    if book.source.format not in ("doc", "docx") or any(
        s.sections for s in book.sections
    ):
        return book, []
    derived = book.model_copy(deep=True)
    blocks = [b for section in derived.sections for b in section.blocks]
    text = ["".join(r.text or "\n" for r in b.runs).strip() for b in blocks]
    visible = [i for i, b in enumerate(blocks) if text[i] or b.type != "paragraph"]
    if not visible:
        return book, []
    styles = [book.styles.get(b.style) for b in blocks]
    names = [s.sourceName.strip().casefold() if s else "" for s in styles]
    roles = {}
    starts = {}
    labels = {}
    english = (book.metadata.language or "en").split("-")[0].lower() == "en"

    positions = [b.wordPosition for b in blocks]
    profile = typography(book)
    large = 1.2 * (profile.get("sizePt") or 12.5)
    regions = {}
    for i in visible:
        if positions[i]:
            regions.setdefault(positions[i].region, []).append(i)

    def separated(i):
        return bool(positions[i] and positions[i].boundary)

    def plain(i):
        b = blocks[i]
        return b.type == "paragraph" and not any(
            r.href or r.target or r.noteId or r.br for r in b.runs
        )

    def display(i):
        s = styles[i]
        pos = positions[i]
        layout = book.source.wordLayout
        centered_page = (
            pos
            and layout
            and 1 <= pos.section <= len(layout.sections)
            and layout.sections[pos.section - 1].vertical == "center"
            and len(regions.get(pos.region, [])) <= 3
        )
        return bool(
            centered_page
            or (pos and pos.blanksBefore >= 2 and title_like(text[i]))
            or (
                s
                and (
                    s.alignment == "center"
                    or (s.sizePt or 0) >= large
                    or any(
                        r.style and (book.styles[r.style].sizePt or 0) >= large
                        for r in blocks[i].runs
                    )
                    or (s.beforePt or 0) >= 12
                )
            )
            or (blocks[i].runs and all("bold" in r.marks for r in blocks[i].runs))
        )

    for i in visible:
        if blocks[i].level == 1:
            starts[i] = "chapter"
        elif plain(i) and names[i] in WORD_ROLES:
            roles[i] = WORD_ROLES[names[i]]
            if roles[i] in ("part-title", "chapter-title"):
                starts[i] = "part" if roles[i] == "part-title" else "chapter"

    meta = derived.metadata
    first = visible[0]
    opening = []
    # Legal boilerplate can contain full sentences before the next front page.
    legal_region = None
    for i in visible[:24]:
        if i in starts or blocks[i].level:
            break
        if plain(i):
            value = text[i]
            if english and separated(i) and LEGAL.match(value):
                group = regions[positions[i].region]
                if (
                    len(group) <= 12
                    and group[-1] != visible[-1]
                    and all(
                        plain(j)
                        and not MARKER.fullmatch(text[j])
                        and text[j].casefold() not in FRONT | BACK
                        and not text[j].startswith(("For ", "To ", "Dedicated to "))
                        for j in group
                    )
                ):
                    legal_region = positions[i].region
            if legal_region and positions[i] and positions[i].region == legal_region:
                roles.setdefault(i, "copyright")
            if i not in roles and (
                MARKER.fullmatch(value)
                or (english and value.casefold() in FRONT | BACK)
                or (
                    len(value.split()) >= 5
                    and value.endswith((".", "!", "?"))
                    and not LEGAL.match(value)
                    and not value.startswith(
                        (
                            "For ",
                            "To ",
                            "In memory of ",
                            "Dedicated to ",
                            "In loving memory of ",
                        )
                    )
                )
            ):
                break
            opening.append(i)
    for i in opening:
        value = text[i]
        if i in roles:
            continue
        if english and LEGAL.match(value):
            roles[i] = "copyright"
        elif (
            english
            and len(value) <= 180
            and not value.lower().startswith(
                ("for my part", "to my surprise", "to my knowledge", "to my mind")
            )
            and re.match(
                r"^(?:(?:For|To) (?:my |our |the memory of |[A-Z])|Dedicated to |In (?:loving )?memory of )",
                value,
            )
            and (i != first or not title_like(value) or value.startswith("For "))
        ):
            roles[i] = "dedication"
        elif meta.author and value.casefold() == meta.author.casefold():
            roles[i] = "author-name"

    if opening:
        last = visible.index(opening[-1])
        after = visible[last + 1] if last + 1 < len(visible) else None
        boundary = after is not None and (
            after in starts or MARKER.fullmatch(text[after])
        )
        title_region = next(iter(regions.values()), [])
        if (
            english
            and len(title_region) in (3, 4)
            and PRESS.fullmatch(text[title_region[-1]])
            and text[title_region[-1]].casefold() != "other books"
        ):
            roles[title_region[-1]] = "publisher"
            title_region = title_region[:-1]
        if (
            len(regions) > 1
            and len(title_region) <= 3
            and all(i in opening and short(text[i]) for i in title_region)
        ):
            _title_page(meta, title_region, text, roles, True, display, english)
        else:
            _title_page(meta, opening, text, roles, boundary, display, english)

    byline = title_page_author(book)
    if byline and len(visible) > 1:
        roles[visible[1]] = "author-name"

    # A short credited quotation in the opening is distinct from narrative dialogue.
    for pos, i in enumerate(opening[:-1]):
        credit = opening[pos + 1]
        if (
            i not in roles
            and credit not in roles
            and not separated(credit)
            and text[i].startswith(("“", '"'))
            and text[credit].startswith(("—", "–"))
            and len(text[credit]) < 90
        ):
            roles[i] = roles[credit] = "epigraph"
    opening_roles(
        blocks,
        text,
        names,
        visible,
        regions,
        roles,
        starts,
        meta,
        english,
        _title_page,
        display,
    )
    markers = [
        i for i in visible if plain(i) and i not in roles and MARKER.fullmatch(text[i])
    ]
    freq = Counter(text[i].casefold() for i in visible)
    candidates = []
    for pos, i in enumerate(visible):
        value = text[i]
        key = value.casefold()
        nxt = visible[pos + 1] if pos + 1 < len(visible) else None
        if roles.get(i) in ("contents-title", "toc-entry"):
            continue
        if i not in starts and (
            not plain(i) or (i in roles and roles[i] != "chapter-number")
        ):
            continue
        if english and key in FRONT | BACK:
            starts[i] = "front" if key in FRONT else "back"
        elif english and PART.fullmatch(value):
            starts[i] = "part"
        elif (
            nxt is not None
            and english
            and MARKER.fullmatch(value)
            and (
                i in starts
                or roles.get(i) == "chapter-number"
                or (
                    freq[key] == 1
                    and (
                        len(markers) >= 2
                        or display(i)
                        or title_like(text[nxt])
                        or value.isupper()
                        and len(value) > 1
                    )
                )
            )
        ):
            starts[i] = "chapter"
            if (
                (plain(nxt) or blocks[nxt].level == 1)
                and not separated(nxt)
                and (nxt not in roles or roles[nxt] == "chapter-title")
                and not MARKER.fullmatch(text[nxt])
                and not re.match(r"^chapter\s", text[nxt], re.IGNORECASE)
                and text[nxt].casefold() not in FRONT | BACK
                and (
                    (blocks[nxt].level == 1 and short(text[nxt]))
                    or title_like(text[nxt])
                    or roles.get(nxt) == "chapter-title"
                    or (short(text[nxt]) and display(nxt))
                )
            ):
                roles[i] = "chapter-number"
                roles[nxt] = "chapter-title"
                starts.pop(nxt, None)
                labels[i] = value + " — " + text[nxt]
        elif (
            i not in starts
            and nxt is not None
            and (
                title_like(value)
                or (
                    (display(i) or separated(i)) and short(value) and value[0].isupper()
                )
            )
            and freq[key] == 1
            and plain(nxt)
            and not separated(nxt)
            and len(text[nxt].split()) >= (3 if separated(i) else 5)
            and text[nxt].endswith((".", "!", "?"))
            and (
                display(i)
                or separated(i)
                or value.isupper()
                or i == first
                or not text[i - 1]
                or text[i - 1].endswith((".", "!", "?"))
                or roles.get(i - 1)
                in ("author-name", "copyright", "dedication", "book-title")
            )
        ):
            candidates.append(i)
    for i in candidates:
        if (
            len(candidates) >= 2 or separated(i) or display(i) or text[i].isupper()
        ) and i not in roles:
            starts[i] = "chapter"

    # Do not interpret ordinary chapter prose as front matter.
    boundary = min(
        (i for i in starts if roles.get(i) != "book-title"), default=len(blocks)
    )
    for i in list(roles):
        if (
            i >= boundary
            and roles[i] in ("copyright", "dedication", "author-name", "epigraph")
            and names[i] not in WORD_ROLES
        ):
            del roles[i]
    # Keep verified standalone front matter separate without promoting every page.
    front_labels = {
        "contents-title": "Contents",
        "copyright": "Copyright",
        "dedication": "Dedication",
        "epigraph": "Epigraph",
    }
    for group in regions.values():
        i = group[0]
        if i >= boundary or not separated(i):
            continue
        if (
            english
            and plain(i)
            and len(group) <= 3
            and i not in roles
            and re.match(r"^(?:For|To) [A-Z]", text[i])
            and len(text[i]) < 100
        ):
            roles[i] = "dedication"
        if roles.get(i) in front_labels:
            starts[i] = "front"
            labels[i] = front_labels[roles[i]]
    if roles.get(first) == "half-title":
        starts[first] = "front"
        labels[first] = "Half title"
    for i, role in roles.items():
        if role in ("book-title", "contents-title") and (
            i in starts or role == "contents-title"
        ):
            starts[i] = "front"
            labels[i] = text[i]
    body_roles(
        blocks, text, styles, visible, roles, starts, labels, english, short, separated
    )
    for i, b in enumerate(blocks):
        if i in starts:
            role = starts[i]
            if i not in labels:
                b.type, b.level = "heading", 1
                key = text[i].casefold()
                if role in ("front", "back") and key in FRONT | BACK:
                    roles[i] = NAMED.get(key, key.replace(" ", "-"))
                elif roles.get(i) not in ("other-books", "part-number"):
                    roles[i] = "part-title" if role == "part" else "chapter-title"
            elif roles.get(i) in ("chapter-number", "part-number"):
                b.type, b.level = "paragraph", None
        elif roles.get(i) == "toc-entry":
            b.type, b.level = "paragraph", None
        elif roles.get(i) in ("chapter-title", "part-title"):
            b.type, b.level = "heading", 1
    review(
        blocks,
        text,
        roles,
        names,
        {**WORD_ROLES, **SPECIAL},
        starts,
        labels,
        overrides or {},
        rows,
    )
    return _assemble(book, derived, blocks, text, roles, starts, labels)


def _assemble(book, derived, blocks, text, roles, starts, labels):
    """Keep each original block once and rebuild navigation at inferred boundaries."""
    meta = derived.metadata
    derived.sections = []
    derived.toc = []
    stack = []
    decisions = []
    for i, b in enumerate(blocks):
        if i in roles:
            b.wordRole = roles[i]
        # Summarize ordinary prose separately to bound the analysis response.
        if b.wordRole and b.wordRole not in ("body-paragraph", "opening-paragraph"):
            decision = {"id": b.id, "role": b.wordRole, "sourceRef": b.sourceRef}
            if b.wordPosition:
                decision["position"] = b.wordPosition.model_dump(exclude_none=True)
            decisions.append(decision)
        if i == 0 or i in starts:
            section = Section(
                id=f"c{len(derived.sections) + 1}",
                role=starts.get(i, "front"),
                sourceRef=b.sourceRef,
                blocks=[],
            )
            derived.sections.append(section)
            label = (
                labels.get(i, text[i]) if i in starts else meta.title or "Front matter"
            )
            node = Node(label=label, target=b.id)
            derived.toc.append(node)
            stack = [(1, node)]
        elif b.level and b.level > 1:
            while len(stack) > 1 and stack[-1][0] >= b.level:
                stack.pop()
            node = Node(label=text[i], target=b.id)
            stack[-1][1].children.append(node)
            stack.append((b.level, node))
        section.blocks.append(b)
    if [(b.id, b.runs) for b in derived.blocks()] != [
        (b.id, b.runs) for b in book.blocks()
    ]:
        raise ValueError("Word structure changed manuscript content")
    derived.references()
    return derived, decisions
