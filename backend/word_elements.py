"""Additional Word roles based on source structure and neighboring text."""

import re
from collections import Counter

SPECIAL = {
    "half title": "half-title",
    "half-title": "half-title",
    "isbn": "isbn",
    "part number": "part-number",
    "section heading": "section-title",
    "subheading": "subheading",
    "opening paragraph": "opening-paragraph",
    "dialogue": "dialogue",
    "block quotation": "quote",
    "image caption": "caption",
    "scene break": "scene-break",
    "toc heading": "contents-title",
    "footnote text": "footnotes",
    "endnote text": "endnotes",
}
NAMED = {
    "acknowledgements": "acknowledgments",
    "about the author": "about-the-author",
    "other books": "other-books",
    "also by the author": "other-books",
    "author contact": "author-contact",
    "contact the author": "author-contact",
    "endnotes": "endnotes",
    "author’s note": "author-note",
    "author's note": "author-note",
}
CONTENTS = {"contents", "table of contents"}
ENTRY = re.compile(r"(?:\t|\.{2,}|…+| {2,})\s*(?:\d+|[ivxlcdm]+)$", re.IGNORECASE)
PRESS = re.compile(
    r"^(?:published by\s+.+|.{1,60}\s+(?:press|publishing|publishers|books))$",
    re.IGNORECASE,
)


def opening_roles(
    blocks,
    text,
    names,
    visible,
    regions,
    roles,
    starts,
    meta,
    english,
    title_page,
    display,
):
    groups = list(regions.values())
    if len(groups) > 1 and len(groups[0]) == 1:
        first, second = groups[0][0], groups[1]
        if (
            len(second) <= 5
            and text[first]
            and text[first].casefold() == text[second[0]].casefold()
            and all(blocks[j].type == "paragraph" for j in (first, second[0]))
        ):
            roles[first] = "half-title"
            roles[second[0]] = "book-title"
            starts[second[0]] = "front"
            title_page(
                meta,
                [j for j in second if j == second[0] or not PRESS.fullmatch(text[j])],
                text,
                roles,
                True,
                display,
                english,
            )
    toc = False
    repeated = Counter(text[i].casefold() for i in visible)
    for offset, i in enumerate(visible):
        value = text[i]
        key = value.casefold()
        b = blocks[i]
        if b.type not in ("paragraph", "heading"):
            toc = False
            continue
        if names[i] in SPECIAL:
            roles[i] = SPECIAL[names[i]]
        if names[i] == "toc heading" or (english and key in CONTENTS):
            roles[i] = "contents-title"
            toc = True
            starts.pop(i, None)
            continue
        if (
            (b.wordPosition and b.wordPosition.contentsEntry)
            or re.fullmatch(r"toc\s*\d+", names[i])
            or (
                toc
                and (
                    ENTRY.search(value)
                    or any(r.target for r in b.runs)
                    or (
                        repeated[key] > 1
                        and len(value) < 100
                        and not value.endswith((".", "!", "?"))
                        and not (b.wordPosition and b.wordPosition.boundary)
                    )
                )
            )
        ):
            roles[i] = "toc-entry"
            starts.pop(i, None)
            continue
        toc = False
        if not english:
            continue
        if offset < 40 and re.match(r"^isbn(?:[- ]?1[03])?[:\s]+[\d-]", key):
            roles[i] = "isbn"
        elif (
            offset < 12
            and PRESS.fullmatch(value)
            and key != "other books"
            and not b.level
            and (
                key.startswith("published by ")
                or any(
                    roles.get(j) in ("book-title", "author-name", "copyright")
                    for j in visible[:offset]
                )
            )
        ):
            roles[i] = "publisher"
        elif key in NAMED or re.fullmatch(r"also by [\w .’-]{2,60}", key):
            starts[i] = "front" if key in ("author’s note", "author's note") else "back"
            roles[i] = NAMED.get(key, "other-books")


def body_roles(
    blocks, text, styles, visible, roles, starts, labels, english, short, separated
):
    opening = False
    references = {
        ref
        for i in visible
        for ref in re.findall(r"\[(\d{1,3})\]", text[i])
        if not text[i].startswith("[" + ref + "]")
    }
    in_endnotes = False
    for pos, i in enumerate(visible):
        b = blocks[i]
        s = styles[i]
        value = text[i]
        prev = visible[pos - 1] if pos else None
        nxt = visible[pos + 1] if pos + 1 < len(visible) else None
        if i in starts:
            in_endnotes = roles.get(i) == "endnotes"
        if starts.get(i) == "part" and re.fullmatch(
            r"part\s+[\w]+", value, re.IGNORECASE
        ):
            roles[i] = "part-number"
            if (
                nxt is not None
                and not separated(nxt)
                and short(text[nxt])
                and blocks[nxt].type == "paragraph"
                and roles.get(nxt) in (None, "part-title")
                and not re.match(r"^(chapter|part)\b", text[nxt], re.IGNORECASE)
            ):
                roles[nxt] = "part-title"
                starts.pop(nxt, None)
                labels[i] = value + " — " + text[nxt]
        if roles.get(i) == "chapter-number":
            opening = True
            continue
        if b.level and b.level > 1 and i not in roles:
            roles[i] = "section-title" if b.level == 2 else "subheading"
        if b.type in (
            "quote",
            "verse",
            "caption",
            "sceneBreak",
            "list",
            "table",
            "note",
        ):
            roles[i] = {
                "sceneBreak": "scene-break",
                "note": "endnotes" if "endnotes.xml" in b.sourceRef else "footnotes",
            }.get(b.type, b.type)
        if b.type == "paragraph" and i not in roles and not b.level:
            marks = [r.marks for r in b.runs if r.text and r.text.strip()]
            italic = bool(marks) and all("italic" in m for m in marks)
            bold = bool(marks) and all("bold" in m for m in marks)
            centered = s and s.alignment == "center"
            lines = [line.strip() for line in value.splitlines() if line.strip()]
            adjacent = [
                text[j]
                for j in (prev, nxt)
                if j is not None and blocks[j].type == "paragraph"
            ]
            note = re.match(r"^\[(\d{1,3})\]\s+\S", value)
            bullet = r"^(?:[•▪◦]|\d{1,3}[.)])\s+\S"
            if note and note[1] in references:
                roles[i] = "endnotes" if in_endnotes else "footnotes"
            elif re.match(bullet, value) and any(re.match(bullet, v) for v in adjacent):
                roles[i] = "list"
            elif value.count("\t") >= 2 and any(
                v.count("\t") == value.count("\t") for v in adjacent
            ):
                roles[i] = "table"
            elif (
                english
                and pos >= len(visible) * 0.7
                and re.match(
                    r"^(?:contact (?:the author|me)|email)\b", value, re.IGNORECASE
                )
                and re.search(r"\S+@\S+\.\S+", value)
            ):
                roles[i] = "author-contact"
            elif (
                english
                and re.match(
                    r"^(?:fig(?:ure)?\.?|plate|illustration)\s+\d+\b",
                    value,
                    re.IGNORECASE,
                )
                or (
                    prev is not None
                    and blocks[prev].type == "image"
                    and len(value) < 150
                    and (italic or centered)
                )
            ):
                roles[i] = "caption"
            elif len(lines) >= 3 and all(len(line.split()) <= 10 for line in lines):
                roles[i] = "verse"
            elif re.fullmatch(r"(?:[*#•⁂❦◆~]\s*){3,}|[⁂❦◆]", value):
                roles[i] = "scene-break"
            elif (
                prev is not None
                and (
                    roles.get(prev) == "chapter-title" or starts.get(prev) == "chapter"
                )
                and short(value)
                and (italic or centered)
                and not separated(i)
            ):
                roles[i] = "chapter-subtitle"
            elif (
                short(value)
                and bold
                and not separated(i)
                and prev is not None
                and not opening
                and s
                and s.alignment != "center"
            ):
                roles[i] = (
                    "section-title"
                    if (s.beforePt or 0) >= 12 or value.isupper()
                    else "subheading"
                )
            elif (
                s
                and ((s.leftIndentPt or 0) >= 24 or (s.indentPt or 0) >= 24)
                and len(value.split()) >= 8
                and (
                    (s.leftIndentPt or 0) >= 24
                    or italic
                    or value.startswith(("“", '"'))
                )
            ):
                roles[i] = "quote"
            elif re.match(r'^(?:[“"].+[”"]|—\s*\w)', value):
                roles[i] = "dialogue"
            if i in roles:
                starts.pop(i, None)
        if i in starts or roles.get(i) in (
            "chapter-title",
            "chapter-subtitle",
            "section-title",
            "subheading",
            "scene-break",
        ):
            opening = True
        elif b.type == "paragraph" and value and i not in roles and i not in starts:
            roles[i] = "opening-paragraph" if opening else "body-paragraph"
            opening = False
        elif roles.get(i) == "dialogue":
            opening = False
