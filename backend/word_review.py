"""Local, qualitative Word evidence and revision-scoped role corrections."""

import itertools
import re
from collections import Counter

FRONT_HEADS = ["foreword", "preface", "introduction", "prologue", "author-note"]
BACK_HEADS = [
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
]
OPTIONS = [
    "body-paragraph",
    "opening-paragraph",
    "chapter-number",
    "chapter-title",
    "chapter-subtitle",
    "section-title",
    "subheading",
    "part-number",
    "part-title",
    "half-title",
    "book-title",
    "subtitle",
    "author-name",
    "publisher",
    "copyright",
    "isbn",
    "dedication",
    "epigraph",
    "contents-title",
    "toc-entry",
    *FRONT_HEADS,
    "quote",
    "dialogue",
    "scene-break",
    "verse",
    "caption",
    "footnotes",
    *BACK_HEADS,
]
FRONT_PAGES = {
    "half-title": "Half title",
    "copyright": "Copyright",
    "dedication": "Dedication",
    "epigraph": "Epigraph",
}
PAIRS = {"chapter-number": "chapter-title", "part-number": "part-title"}


def evidence(block, value, role, name, explicit):
    pos = block.wordPosition
    if block.type in ("list", "table", "note", "image"):
        return "high", "Native Word object."
    if pos and pos.contentsEntry and role == "toc-entry":
        return "high", "Saved Word contents field."
    if (
        role == explicit
        or (
            name.startswith("heading ")
            and role in ("chapter-title", "section-title", "subheading")
        )
        or block.type in ("quote", "verse", "caption")
    ):
        return "high", "Explicit Word style."
    if role in ("body-paragraph", "opening-paragraph"):
        if len(value.split()) <= 8 and not value.endswith((".", "!", "?", "”", '"')):
            return "low", "Short standalone text may be a heading."
        return "medium", "Paragraph position in the surrounding text."
    if role in ("copyright", "isbn") and re.match(
        r"^(©|copyright|isbn|all rights reserved)", value, re.IGNORECASE
    ):
        return "high", "Legal or identifier wording."
    if role == "scene-break" and block.type == "sceneBreak":
        return "high", "Recognized scene divider."
    if role in FRONT_HEADS + BACK_HEADS + ["contents-title"] and value.lower() in (
        role.replace("-", " "),
        "contents",
        "table of contents",
        "acknowledgements",
        "contact the author",
    ):
        return "high", "Recognized section name."
    if role in (
        "chapter-title",
        "part-title",
        "chapter-number",
        "part-number",
    ) and re.match(r"^(?:chapter|part)\s+\w+", value, re.IGNORECASE):
        return "high", "Explicit chapter or part marker."
    if role == "book-title" or role == "half-title":
        return "medium", "Title-page position and surrounding lines."
    if role in (
        "subtitle",
        "author-name",
        "publisher",
        "chapter-subtitle",
        "dialogue",
        "subheading",
        "section-title",
        "quote",
    ):
        return "low", "Inferred from wording or formatting without an explicit style."
    if pos and pos.boundary:
        return "medium", "Starts after a stored page boundary."
    if role in ("chapter-title", "part-title"):
        return "low", "Possible title inferred from neighboring lines."
    return "medium", "Recognized text pattern or position."


def review(blocks, text, roles, names, explicit, starts, labels, overrides, rows):
    linked_captions = {b.captionId for b in blocks if b.captionId}
    edits = {}
    visible = []
    for i, b in enumerate(blocks):
        if i not in roles:
            continue
        role = roles[i]
        confidence, reason = evidence(
            b, text[i], role, names[i], explicit.get(names[i])
        )
        editable = (
            bool(text[i])
            and b.type
            in ("paragraph", "heading", "quote", "caption", "verse", "sceneBreak")
            and b.id not in linked_captions
            and not b.assetId
            and role in OPTIONS
        )
        row = {
            "id": b.id,
            "role": role,
            "confidence": confidence,
            "reason": reason,
            "editable": editable,
        }
        if rows is not None:
            pos = b.wordPosition
            rows.append(
                {
                    **row,
                    "excerpt": " ".join(text[i].split())[:120],
                    "region": pos.region if pos else None,
                }
            )
        if b.id in overrides:
            if not editable or overrides[b.id] not in OPTIONS:
                raise ValueError("Unsupported Word role correction")
            edits[i] = overrides[b.id]
        visible.append(i)
    if len(edits) != len(overrides):
        raise ValueError("Unknown Word correction target")
    if not edits:
        return
    # Dissolve a combined navigation label when one member changes.
    for i, j in itertools.pairwise(visible):
        if (
            i in labels
            and roles[i] in PAIRS
            and PAIRS[roles[i]] == roles[j]
            and (i in edits or j in edits)
        ):
            labels.pop(i)
            starts.pop(i, None)
            if i not in edits:
                edits[i] = roles[i]
            if j not in edits:
                edits[j] = roles[j]
    for i, role in edits.items():
        b = blocks[i]
        roles[i] = role
        starts.pop(i, None)
        labels.pop(i, None)
        b.type, b.level = "paragraph", None
        if (
            role in FRONT_HEADS
            or role in BACK_HEADS
            or role in ("chapter-title", "part-title")
        ):
            starts[i] = (
                "front"
                if role in FRONT_HEADS
                else "back"
                if role in BACK_HEADS
                else "chapter"
                if role == "chapter-title"
                else "part"
            )
            b.type, b.level = "heading", 1
        elif role in PAIRS:
            starts[i] = role.split("-")[0]
            labels[i] = text[i]
        elif role in ("book-title", "contents-title") or (
            role in FRONT_PAGES
            and (i == 0 or (b.wordPosition and b.wordPosition.boundary))
        ):
            starts[i] = "front"
            labels[i] = FRONT_PAGES.get(role, text[i])
        elif role in ("section-title", "subheading"):
            b.type, b.level = "heading", 2 if role == "section-title" else 3
        elif role in ("quote", "verse", "caption", "scene-break"):
            b.type = "sceneBreak" if role == "scene-break" else role
    for i, j in itertools.pairwise(visible):
        if i not in edits and j not in edits:
            continue
        if (
            PAIRS.get(roles[i]) == roles[j]
            and not any(
                blocks[k].type != "paragraph" or text[k] for k in range(i + 1, j)
            )
            and not (blocks[j].wordPosition and blocks[j].wordPosition.boundary)
        ):
            starts.pop(j, None)
            labels[i] = text[i] + " — " + text[j]
            starts[i] = roles[i].split("-")[0]
            blocks[i].type, blocks[i].level = "paragraph", None
            blocks[j].type, blocks[j].level = "heading", 1
        if j not in edits and roles[j] in ("body-paragraph", "opening-paragraph"):
            roles[j] = (
                "opening-paragraph"
                if i in starts
                or roles[i]
                in (
                    "chapter-title",
                    "chapter-subtitle",
                    "section-title",
                    "subheading",
                    "scene-break",
                )
                else "body-paragraph"
            )


def confidence_counts(rows):
    return dict(Counter(r["confidence"] for r in rows))
