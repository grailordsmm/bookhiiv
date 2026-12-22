"""Conservative Word structure for direct exports. Keep source styles and runs."""

import re

FRONT = {
    "contents",
    "table of contents",
    "foreword",
    "preface",
    "introduction",
    "prologue",
    "author’s note",
    "author's note",
}
BACK = {
    "other books",
    "author contact",
    "contact the author",
    "endnotes",
    "epilogue",
    "afterword",
    "acknowledgments",
    "acknowledgements",
    "about the author",
    "bibliography",
    "references",
    "appendix",
    "glossary",
    "index",
}

NUMBER = re.compile(
    r"chapter\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)",
    re.IGNORECASE,
)


def line(block):
    return "".join(r.text or "\n" for r in block.runs).strip()


def combine_headings(book):
    sections, nav = [], []
    for section, node in zip(book.sections, book.toc, strict=True):
        first = section.blocks[0]
        if sections and section.role == "chapter" and not first.wordPosition.boundary:
            previous = sections[-1]
            marker = previous.blocks[0]
            if (
                previous.role == "chapter"
                and NUMBER.fullmatch(line(marker))
                and all(
                    b.type == "paragraph" and not line(b) for b in previous.blocks[1:]
                )
                and not re.match(r"^chapter\s", node.label, re.IGNORECASE)
                and node.label.casefold() not in FRONT | BACK
                and len(node.label) <= 100
                and not first.wordPosition.contentsEntry
                and not marker.wordPosition.contentsEntry
            ):
                nav[-1].label += " — " + node.label
                nav[-1].children.extend(node.children)
                previous.blocks.extend(section.blocks)
                continue
        sections.append(section)
        nav.append(node)
    book.sections, book.toc = sections, nav


def paginated_chapters(book):
    return sum(
        s.role == "chapter" and bool(s.blocks[0].wordPosition.boundary)
        for s in book.sections
    )


def title_page_author(book):
    lines = []
    for b in book.sections[0].blocks:
        if not b.wordPosition or b.wordPosition.region != 1:
            break
        if line(b):
            lines.append(b)
    if len(lines) != 2 or not all(b.style and b.type == "paragraph" for b in lines):
        return None
    title, author = (book.styles[b.style] for b in lines)
    name = line(lines[1])
    if (
        title.sourceName.lower() in ("title", "book title")
        and author.sourceName.lower() == "subtitle"
        and author.alignment == "center"
        and any(b.wordPosition and b.wordPosition.region > 1 for b in book.blocks())
        and re.fullmatch(r"[A-Z][\w’'-]+(?: [A-Z][\w’'-]+){1,3}", name)
        and not set(name.lower().split()).intersection(
            {
                "the",
                "an",
                "my",
                "our",
                "of",
                "a",
                "story",
                "novel",
                "memoir",
                "guide",
                "journey",
                "volume",
                "book",
                "edition",
                "and",
                "in",
                "to",
                "for",
                "life",
            }
        )
    ):
        return name
    return None


def empty_contents(book):
    """Fill only a standalone, empty contents page before the first chapter."""
    targets = {s.blocks[0].id for s in book.sections if s.role == "chapter"}
    chapters = [node for node in book.toc if node.target in targets]
    if not chapters:
        return {}
    groups = {}
    for section in book.sections:
        if section.role != "front":
            break
        for block in section.blocks:
            if block.wordPosition and (line(block) or block.type != "paragraph"):
                groups.setdefault(block.wordPosition.region, []).append(block)
    for group in groups.values():
        if (
            len(group) == 1
            and group[0].wordPosition.boundary
            and line(group[0]).casefold() in ("contents", "table of contents")
        ):
            return {group[0].id: chapters}
    return {}
