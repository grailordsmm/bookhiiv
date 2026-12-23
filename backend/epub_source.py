"""Read a reflowable EPUB as Book JSON so a template can restyle it."""

import re
from dataclasses import dataclass, replace
from hashlib import sha256
from html import unescape
from io import BytesIO
from typing import get_args
from urllib.parse import unquote, urlsplit

from lxml import etree as ET
from PIL import Image

from .markup import FILES, slug
from .model import (
    Asset,
    Block,
    Book,
    Cell,
    Metadata,
    Node,
    Run,
    Section,
    Source,
    WarningItem,
)
from .quality import image_type, resolve, xml

OPS = "{http://www.idpf.org/2007/ops}type"
HREF = "{http://www.w3.org/1999/xlink}href"
SPACE = " \t\r\n\f"
SIZE_LIMIT = 40_000_000

MARKS = {
    "strong": "bold",
    "b": "bold",
    "em": "italic",
    "i": "italic",
    "cite": "italic",
    "dfn": "italic",
    "var": "italic",
    "u": "underline",
    "ins": "underline",
    "s": "strike",
    "strike": "strike",
    "del": "strike",
    "sup": "superscript",
    "sub": "subscript",
}
ORDER = (
    "bold",
    "italic",
    "underline",
    "strike",
    "superscript",
    "subscript",
    "smallCaps",
)
PLAIN = {
    "a",
    "span",
    "small",
    "big",
    "font",
    "tt",
    "code",
    "kbd",
    "samp",
    "abbr",
    "acronym",
    "time",
    "bdi",
    "bdo",
    "mark",
    "label",
    "data",
    "wbr",
    "br",
    "img",
    "svg",
}
INLINE = PLAIN | MARKS.keys()
# Elements that start a block of their own.
BLOCKS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "pre",
    "ul",
    "ol",
    "table",
    "hr",
    "figure",
    "figcaption",
    "caption",
    "blockquote",
    "div",
    "section",
    "article",
    "main",
    "header",
    "footer",
    "nav",
    "aside",
    "address",
    "center",
    "hgroup",
    "dl",
    "dt",
    "dd",
    "details",
    "summary",
}
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif"}
IGNORED = {"style", "link", "meta", "title", "template"}
NUMBERS = {
    "lower-latin": "lower-alpha",
    "upper-latin": "upper-alpha",
    **{v: v for v in ("lower-alpha", "upper-alpha", "lower-roman", "upper-roman")},
}
LISTS = {"a": "lower-alpha", "A": "upper-alpha", "i": "lower-roman", "I": "upper-roman"}
TYPES = {"verse": "verse", "caption": "caption", "scene-break": "sceneBreak"}
# Class names BookHiiv writes. The rest describe a block type, not a role.
ROLES = set(get_args(get_args(Block.model_fields["wordRole"].annotation)[0])) - {
    "list",
    "table",
    "quote",
    "footnotes",
    *TYPES,
}
FRONT = {
    "book-title",
    "half-title",
    "subtitle",
    "author-name",
    "publisher",
    "copyright",
    "isbn",
    "dedication",
    "epigraph",
    "contents-title",
}
BACK = {
    "appendix",
    "glossary",
    "references",
    "bibliography",
    "endnotes",
    "index",
    "about-the-author",
    "other-books",
    "acknowledgments",
    "afterword",
    "author-contact",
}
NOTES = {"footnote", "endnote", "rearnote", "note"}
UNSUPPORTED = {
    "audio": "audio or video",
    "video": "audio or video",
    "math": "mathematical formulas",
    "script": "interactive features",
    "form": "interactive features",
    "input": "interactive features",
    "button": "interactive features",
    "select": "interactive features",
    "textarea": "interactive features",
    "canvas": "interactive features",
    "iframe": "embedded documents",
    "object": "embedded documents",
    "embed": "embedded documents",
    "ruby": "pronunciation guides",
    "svg": "vector drawings",
}


class Unsupported(ValueError):
    """The book holds something a template would lose. `what` is author-facing."""

    def __init__(self, what):
        self.what = what
        super().__init__("A template cannot carry over " + what)


def name_of(el):
    if not isinstance(el.tag, str):
        return None
    return ET.QName(el).localname


def types(el):
    return set((el.get(OPS) or "").split())


def classes(el):
    return (el.get("class") or "").split()


def entity(node):
    """Text of an entity reference such as &nbsp;. Comments have none."""
    if node.tag is not ET.Entity:
        return ""
    value = unescape(node.text)
    if value == node.text:
        raise Unsupported("undefined characters")
    return value


# Only these properties carry meaning that a template should keep.
KEPT = {
    "font-style",
    "font-weight",
    "font-variant",
    "text-decoration",
    "vertical-align",
    "white-space",
    "display",
    "list-style-type",
}


def declared(text):
    pairs = (d.split(":", 1) for d in text.split(";") if ":" in d)
    values = {k.strip().lower(): v.strip().lower() for k, v in pairs}
    for long, short in (
        ("font-variant-caps", "font-variant"),
        ("text-decoration-line", "text-decoration"),
    ):
        if long in values:
            values[short] = values[long]
    if "list-style" in values:
        values.setdefault("list-style-type", values["list-style"])
    if "font" in values:
        words = values["font"].split()
        for prop, found in (
            ("font-style", {"italic", "oblique"}),
            ("font-weight", {"bold", "bolder", "600", "700", "800", "900"}),
            ("font-variant", {"small-caps"}),
        ):
            value = next((w for w in words if w in found), None)
            if value:
                values.setdefault(prop, value)
    return {
        k: v.replace("!important", "").strip() for k, v in values.items() if k in KEPT
    }


def stylesheet(text):
    """Plain rules in order. Media queries, pseudo classes and imports are skipped."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"@(?:import|charset|namespace)[^;{]*;", "", text)
    rules, i = [], 0
    while (start := text.find("{", i)) >= 0:
        depth, end = 1, start + 1
        while depth and end < len(text):
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        prelude, body = text[i:start].strip(), text[start + 1 : end - 1]
        i = end
        if prelude.startswith("@"):
            continue
        values = declared(body)
        if not values:
            continue
        for selector in prelude.split(","):
            steps = re.findall(r">|[^\s>]+", selector)
            parts = [s if s == ">" else compound(s) for s in steps]
            if parts and None not in parts and parts[-1] != ">":
                known = [p for p in parts if p != ">"]
                weight = (
                    sum(p[1] is not None for p in known),
                    sum(len(p[2]) for p in known),
                    sum(p[0] is not None for p in known),
                )
                rules.append((weight, parts, values))
    return rules


def compound(text):
    found = re.fullmatch(r"([A-Za-z][\w-]*|\*)?((?:[.#][\w-]+)*)", text)
    if not found:
        return None
    tag = found[1] if found[1] != "*" else None
    ids = re.findall(r"#([\w-]+)", found[2])
    return (
        tag and tag.lower(),
        ids[0] if ids else None,
        set(re.findall(r"\.([\w-]+)", found[2])),
    )


def fits(el, part):
    tag, ident, wanted = part
    return (
        (not tag or name_of(el) == tag)
        and (not ident or el.get("id") == ident)
        and wanted <= set(classes(el))
    )


def selected(el, parts):
    if not fits(el, parts[-1]):
        return False
    rest = parts[:-1]
    if not rest:
        return True
    if rest[-1] == ">":
        parent = el.getparent()
        return parent is not None and selected(parent, rest[:-1])
    return any(selected(parent, rest) for parent in el.iterancestors())


class Styles:
    def __init__(self, rules):
        order = sorted(range(len(rules)), key=lambda i: (rules[i][0], i))
        self.rules = [rules[i][1:] for i in order]
        self.likely = {}

    def of(self, el):
        key = (el.tag, el.get("id"), el.get("class"))
        if key not in self.likely:
            self.likely[key] = [r for r in self.rules if fits(el, r[0][-1])]
        result = {}
        for parts, values in self.likely[key]:
            if len(parts) == 1 or selected(el, parts):
                result.update(values)
        if el.get("style"):
            result.update(declared(el.get("style")))
        return result


def restyle(marks, values):
    """Apply the emphasis an element's CSS sets."""
    marks = set(marks)

    def put(mark, on):
        (marks.add if on else marks.discard)(mark)

    values = {k: v for k, v in values.items() if v != "inherit"}
    if value := values.get("font-style"):
        put("italic", value.startswith(("italic", "oblique")))
    if value := values.get("font-weight"):
        bold = value in ("bold", "bolder") or value.isdigit() and int(value) >= 600
        put("bold", bold)
    if value := values.get("font-variant"):
        put("smallCaps", "small-caps" in value)
    if value := values.get("text-decoration"):
        # A child cannot remove a line that its parent draws.
        if "underline" in value:
            marks.add("underline")
        if "line-through" in value:
            marks.add("strike")
    return marks


@dataclass(frozen=True)
class State:
    """What an element passes on to the text inside it."""

    marks: frozenset = frozenset()
    pre: bool = False
    kind: str = "paragraph"
    role: str | None = None

    def inside(self, values, *marks):
        space = values.get("white-space")
        return replace(
            self,
            marks=frozenset(restyle(self.marks | {*marks}, values)),
            pre=space.startswith("pre") if space else self.pre,
        )


@dataclass
class Piece:
    """Text, a line break (no text) or a picture found inside a text element."""

    text: str | None = None
    marks: frozenset = frozenset()
    link: tuple | None = None
    pre: bool = False
    asset: str | None = None


def nodes(el):
    """Child elements and the text between them, in reading order."""
    if el.text:
        yield el.text
    for child in el:
        if name_of(child) is None:
            yield entity(child)
        elif name_of(child) not in IGNORED:
            yield child
        if child.tail:
            yield child.tail


def holds_blocks(el):
    return any(name_of(x) in BLOCKS for x in el.iterdescendants())


def backlink(el):
    """The way back from a note, which the builder writes again."""
    if (
        name_of(el) != "a"
        or "".join(el.itertext()).strip().strip("\ufe0e\ufe0f") != "↩"
    ):
        return False
    around = {t for p in el.iterancestors() for t in types(p)}
    return "return" in classes(el) or bool("backlink" in types(el) or NOTES & around)


def spaced(pieces):
    """Collapse white space as a reader does, unless the book preserves it."""
    result = []

    def trim():
        while result and result[-1].text is not None and not result[-1].pre:
            result[-1].text = result[-1].text.rstrip(SPACE)
            if result[-1].text:
                break
            result.pop()

    fresh = True
    for piece in pieces:
        if piece.text is None:
            trim()
            result.append(piece)
            fresh = True
        elif piece.pre:
            for i, line in enumerate(re.split(r"\r\n|\r|\n", piece.text)):
                if i:
                    result.append(replace(piece, text=None, link=None))
                if line:
                    result.append(replace(piece, text=line))
            fresh = False
        else:
            text = re.sub(f"[{SPACE}]+", " ", piece.text)
            text = text.lstrip(" ") if fresh else text
            if text:
                result.append(replace(piece, text=text))
                fresh = text.endswith(" ")
    trim()
    return result


def bare(text):
    return re.sub(r"\s+", "", text)


def words(block):
    return " ".join("".join(r.text or " " for r in block.runs).split())


def shown(el):
    """Every visible character, read separately from the conversion itself."""
    if name_of(el) == "svg" or backlink(el):
        return ""
    return "".join(n if isinstance(n, str) else shown(n) for n in nodes(el))


class Reader:
    def __init__(self, data, opf):
        self.data, self.opf, self.path = data, opf, opf
        self.package = xml(data[opf])
        self.items = {}
        for item in self.package.findall("{*}manifest/{*}item"):
            path = resolve(opf, urlsplit(item.get("href", "")).path)
            self.items[item.get("id")] = (path, item)
        self.sheets, self.files, self.assets = {}, {}, {}
        self.targets, self.pending = {}, []
        self.drafts, self.described, self.warnings = {}, [], []
        self.count = 0

    def warn(self, code, text):
        if all(w.code != code for w in self.warnings):
            self.warnings.append(
                WarningItem(code=code, sourceRef=self.path, message=text)
            )

    # Text

    def block(self, kind="paragraph", **values):
        self.count += 1
        block = Block(
            id=f"b{self.count}",
            sourceRef=f"{self.path}#{self.count}",
            type=kind,
            **values,
        )
        self.settle(block)
        return block

    def settle(self, block):
        """Anchors that were waiting for content now lead to this block."""
        for key in self.pending:
            self.targets.setdefault(key, block.id)
        self.pending = []

    def anchor(self, el):
        for name in {el.get("id"), el.get("name") if name_of(el) == "a" else None}:
            if name:
                self.pending.append((self.path, name))

    def asset(self, path, alt):
        if (path, alt) not in self.assets:
            raw = self.data.get(path) or b""
            mime = image_type(raw)
            if not mime:
                raise Unsupported("pictures other than PNG, JPEG or GIF")
            with Image.open(BytesIO(raw)) as image:
                width, height = image.size
            if width * height > SIZE_LIMIT:
                raise Unsupported("a picture over 40 megapixels")
            key = sha256(raw).hexdigest() + "." + EXTENSIONS[mime]
            self.files[key] = raw
            self.assets[path, alt] = Asset(
                id=f"image{len(self.assets) + 1}",
                sourceRef=path,
                key=key,
                mediaType=mime,
                alt=alt,
                decorative=alt == "",
                width=width,
                height=height,
            )
        return self.assets[path, alt]

    def picture(self, el):
        """An image, or an SVG that only frames one."""
        href, alt = el.get("src"), el.get("alt")
        if name_of(el) == "svg":
            drawn = [
                x
                for x in el.iterdescendants()
                if name_of(x) not in (None, "g", "defs", "title", "desc")
            ]
            if len(drawn) != 1 or name_of(drawn[0]) != "image":
                raise Unsupported(UNSUPPORTED["svg"])
            href = drawn[0].get(HREF) or drawn[0].get("href")
            alt = el.findtext("{*}title") or None
        return self.asset(resolve(self.path, urlsplit(href or "").path), alt).id

    def inline(self, content, state, link=None):
        pieces = []
        for node in content:
            if isinstance(node, str):
                pieces.append(Piece(node, state.marks, link, state.pre))
                continue
            tag = name_of(node)
            if tag not in INLINE:
                raise Unsupported(UNSUPPORTED.get(tag, "unusual page elements"))
            self.anchor(node)
            if tag == "br":
                pieces.append(Piece())
            elif tag in ("img", "svg"):
                if link:
                    self.warn(
                        "image_link",
                        "If you apply a template, pictures that act as links stay but no longer open them.",
                    )
                pieces.append(Piece(asset=self.picture(node)))
            elif not backlink(node):
                pieces += self.span(node, tag, state, link, pieces)
        return pieces

    def span(self, node, tag, state, link, before):
        values = self.styles.of(node)
        inner = state.inside(values, *([MARKS[tag]] if tag in MARKS else []))
        raised = {"super": "superscript", "sub": "subscript"}.get(
            values.get("vertical-align")
        )
        if tag == "a" and node.get("href"):
            link = (self.path, node.get("href"), "noteref" in types(node))
        # The builder raises note marks itself.
        if raised and not (link and link[2]):
            inner = replace(inner, marks=inner.marks | {raised})
        pieces = self.inline(nodes(node), inner, link)
        if pieces and values.get("display") == "block":
            # The source starts and ends a line here.
            if (
                any((p.text or "").strip() for p in before)
                and before[-1].text is not None
            ):
                pieces.insert(0, Piece())
            after = node.getnext()
            if not (node.tail or "").strip(SPACE) and (
                after is None or name_of(after) == "br"
            ):
                return pieces
            pieces.append(Piece())
        return pieces

    def compose(self, content, state, keep=False, **values):
        """Blocks for one stretch of text. Pictures inside it stand alone."""
        block = self.block(state.kind, wordRole=state.role, **values)
        pieces = self.inline(content, state)
        self.settle(block)
        groups = [[]]
        for piece in pieces:
            if piece.asset:
                groups += [piece, []]
            else:
                groups[-1].append(piece)
        blocks, free = [], block
        for group in groups:
            if isinstance(group, Piece):
                blocks.append(self.block("image", assetId=group.asset))
                continue
            runs = spaced(group)
            if not any((r.text or "").strip() for r in runs) and not (
                keep and len(groups) == 1
            ):
                continue
            made = free or self.block(state.kind, wordRole=state.role)
            free = None
            self.drafts[made.id] = runs
            blocks.append(made)
        if free:
            # Nothing used this block, so its anchors move to what did.
            moved = [k for k, v in self.targets.items() if v == free.id]
            for key in moved:
                del self.targets[key]
                if blocks:
                    self.targets[key] = blocks[0].id
                else:
                    self.pending.append(key)
        return blocks

    # Structure

    def container(self, el, state):
        """Blocks inside an element. Loose text becomes a paragraph."""
        blocks, loose = [], []
        for node in nodes(el):
            if isinstance(node, str) or (
                name_of(node) in INLINE and not holds_blocks(node)
            ):
                loose.append(node)
                continue
            blocks += self.loose(loose, state)
            loose = []
            blocks += self.element(node, state)
        return blocks + self.loose(loose, state)

    def loose(self, content, state):
        if all(isinstance(n, str) and not n.strip(SPACE) for n in content):
            return []
        return self.compose(content, state)

    def element(self, el, state):
        tag = name_of(el)
        self.anchor(el)
        blocks = self.structure(el, tag, state)
        if blocks and el.get("aria-describedby"):
            self.described.append((blocks[0], (self.path, el.get("aria-describedby"))))
        return blocks

    def structure(self, el, tag, state):
        values = self.styles.of(el)
        role = next((c for c in classes(el) if c in ROLES), None)
        kind = next((TYPES[c] for c in classes(el) if c in TYPES), None)
        heading = re.fullmatch("h([1-6])", tag)
        plain = {k: v for k, v in values.items() if k == "white-space"}
        if role or kind or heading:
            # A template styles these itself, so their old look is not emphasis.
            state = replace(state.inside(plain), marks=frozenset())
        else:
            state = state.inside(values)
        state = replace(state, role=role or state.role, kind=kind or state.kind)
        if heading:
            return self.compose(
                nodes(el), replace(state, kind="heading"), level=int(heading[1])
            )
        if tag == "hr":
            return [self.block("sceneBreak")]
        if tag in ("ul", "ol"):
            return self.listing(el, tag == "ol", values, state)
        if tag == "table":
            return self.table(el, state)
        if tag in ("figcaption", "caption"):
            state = replace(state, kind="caption", marks=frozenset())
        if tag == "blockquote":
            state = replace(state, kind="quote")
        if tag == "pre":
            state = replace(state, pre=True)
        if NOTES & types(el) and not any(
            name_of(x) in BLOCKS - {"p", "div"} | {"img", "svg"}
            for x in el.iterdescendants()
        ):
            return self.note(el, state)
        if tag in ("p", "pre"):
            return self.compose(nodes(el), state, keep=True)
        if tag not in BLOCKS and tag not in INLINE:
            raise Unsupported(UNSUPPORTED.get(tag, "unusual page elements"))
        blocks = self.container(el, state)
        if tag == "figure":
            pictures = [b for b in blocks if b.type in ("image", "table")]
            captions = [b for b in blocks if b.type == "caption"]
            if len(pictures) == 1 and captions:
                pictures[0].captionId = captions[0].id
        return blocks

    def note(self, el, state):
        """One note. Its paragraphs become lines, because a note holds text only."""
        ending = types(el) & {"endnote", "rearnote"}
        block = self.block("note", wordRole="endnotes" if ending else None)
        lines = [[]]

        def collect(parent, state):
            for node in nodes(parent):
                if isinstance(node, str) or not (
                    name_of(node) in BLOCKS or holds_blocks(node)
                ):
                    lines[-1] += self.inline([node], state)
                    continue
                self.anchor(node)
                lines.append([])
                collect(node, state.inside(self.styles.of(node)))
                lines.append([])

        collect(el, state)
        self.settle(block)
        runs = []
        for line in map(spaced, lines):
            if line:
                runs += [Piece(), *line] if runs else line
        self.drafts[block.id] = runs
        return [block]

    def listing(self, el, ordered, values, state):
        if (
            el.get("start", "1") != "1"
            or el.get("reversed") is not None
            or el.xpath("*[local-name()='li'][@value]")
        ):
            raise Unsupported("lists with custom numbering")
        look = values.get("list-style-type", "").split()
        numbering = next((NUMBERS[v] for v in look if v in NUMBERS), None)
        numbering = LISTS.get(el.get("type"), numbering) if ordered else None
        state = replace(state, kind="paragraph")
        items = []
        for child in nodes(el):
            if isinstance(child, str):
                continue
            self.anchor(child)
            inner = state.inside(self.styles.of(child))
            if name_of(child) == "li":
                items.append(self.container(child, inner) or [self.block()])
            elif items:
                items[-1] += self.structure(child, name_of(child), state)
            else:
                items.append(self.structure(child, name_of(child), state))
        items = [i for i in items if i]
        if not items:
            return []
        return [
            self.block(
                "list",
                items=items,
                ordered=ordered and "none" not in look,
                numbering=numbering,
            )
        ]

    def table(self, el, state):
        state = replace(state, kind="paragraph")
        blocks, rows = [], []
        for row in el.xpath(
            "*[local-name()='caption'] | *[local-name()='tr'] | *[local-name()='thead' or local-name()='tbody' or local-name()='tfoot']/*[local-name()='tr']"
        ):
            if name_of(row) == "caption":
                blocks += self.element(row, state)
                continue
            self.anchor(row)
            cells = []
            for cell in row:
                if name_of(cell) not in ("td", "th"):
                    continue
                self.anchor(cell)
                inner = state.inside(self.styles.of(cell))
                cells.append(
                    Cell(
                        blocks=self.container(cell, inner) or [self.block()],
                        rowSpan=int(cell.get("rowspan", "1")),
                        colSpan=int(cell.get("colspan", "1")),
                        header=name_of(cell) == "th",
                    )
                )
            if cells:
                rows.append(cells)
        if rows:
            caption = next((b.id for b in blocks if b.type == "caption"), None)
            blocks.append(self.block("table", rows=rows, captionId=caption))
        return blocks

    # Files

    def sheet(self, path):
        """The rules of one stylesheet, with the sheets it imports first."""
        if path not in self.sheets:
            self.sheets[path] = []
            text = self.data.get(path, b"").decode("utf8", "replace")
            rules = []
            for href in re.findall(r"@import\s+(?:url\()?\s*[\"']?([^\"')\s;]+)", text):
                rules += self.sheet(resolve(path, href))
            self.sheets[path] = rules + stylesheet(text)
        return self.sheets[path]

    def page(self, path):
        root = xml(self.data[path])
        rules = []
        for el in root.iterfind("{*}head/{*}*"):
            if name_of(el) == "style":
                rules += stylesheet(el.text or "")
            elif name_of(el) == "link" and "stylesheet" in el.get("rel", ""):
                rules += self.sheet(resolve(path, urlsplit(el.get("href", "")).path))
        body = root.find("{*}body")
        if body is None:
            raise Unsupported("unusual page elements")
        self.path, self.styles = path, Styles(rules)
        self.pending.append((path, ""))
        self.anchor(body)
        blocks = self.container(body, State().inside(self.styles.of(body)))
        if blocks:
            self.settle(blocks[-1])
        kinds = types(body) | {t for child in body for t in types(child)}
        return body, blocks, kinds

    def find(self, path, href):
        """The block an internal address leads to."""
        parts = urlsplit(href)
        path = resolve(path, parts.path) if parts.path else path
        key = path, unquote(parts.fragment)
        return self.targets.get(key) or self.targets.get((path, ""))

    def finish(self, blocks):
        """Write the runs once every link target is known."""
        for block in blocks:
            pieces = self.drafts.get(block.id, [])
            runs = []
            for p in pieces:
                if p.text is None:
                    runs.append(Run.model_validate({"break": True}))
                    continue
                goal = {}
                if p.link:
                    source, href, noteref = p.link
                    if href.lower().startswith(("https://", "http://", "mailto:")):
                        goal = {"href": href}
                    elif not urlsplit(href).scheme and (
                        target := self.find(source, href)
                    ):
                        note = noteref and self.kinds[target] == "note"
                        goal = {"noteId" if note else "target": target}
                    else:
                        self.warn(
                            "link_removed",
                            "If you apply a template, a few links that lead nowhere in the new book become plain text.",
                        )
                runs.append(
                    Run(text=p.text, marks=[m for m in ORDER if m in p.marks], **goal)
                )
            block.runs = runs

    def metadata(self):
        meta = self.package.find("{*}metadata")

        def values(name):
            found = (
                " ".join((e.text or "").split()) for e in meta.findall("{*}" + name)
            )
            return [v for v in found if v]

        language = next(iter(values("language")), None)
        if language and not re.fullmatch(
            r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,8})*", language
        ):
            language = None
        isbn = None
        for el in meta.findall("{*}identifier"):
            value = (el.text or "").strip()
            digits = re.sub(r"(?i)^(?:urn:)?isbn[:\s]*|[\s-]", "", value)
            named = "isbn" in (value + str(dict(el.attrib))).lower()
            if re.fullmatch(
                r"97[89]\d{10}" + (r"|\d{9}[\dXx]" if named else ""), digits
            ):
                isbn = isbn or digits
        if any(
            values(n)
            for n in ("description", "subject", "contributor", "rights", "date")
        ):
            self.warn(
                "extra_details",
                "If you apply a template, details such as the description, subjects and contributors are left out of the new file.",
            )
        return Metadata(
            title=next(iter(values("title")), None),
            author=", ".join(values("creator")) or None,
            language=language,
            publisher=next(iter(values("publisher")), None),
            isbn=isbn,
        )

    def cover(self):
        for path, item in self.items.values():
            if "cover-image" in item.get("properties", "").split():
                return path
        for meta in self.package.findall("{*}metadata/{*}meta"):
            if meta.get("name") == "cover" and meta.get("content") in self.items:
                return self.items[meta.get("content")][0]
        return None

    def contents(self):
        """The source's own table of contents as (label, block, children)."""

        def label(el):
            return " ".join("".join(el.itertext()).split()) if el is not None else ""

        def tree(entries, path, read):
            result = []
            for entry in entries:
                text, href, below = read(entry)
                children = tree(below, path, read)
                target = self.find(path, href) if href else None
                if not href and children:
                    target = children[0].target
                if text and target in self.tops:
                    node = Node(label=text, target=self.tops[target], children=children)
                    result.append(node)
                else:
                    result += children
            return result

        def from_nav(li):
            name = next((c for c in li if name_of(c) in ("a", "span")), None)
            return (
                label(name),
                name.get("href") if name is not None else None,
                li.findall("{*}ol/{*}li"),
            )

        def from_ncx(point):
            content = point.find("{*}content")
            return (
                label(point.find("{*}navLabel/{*}text")),
                content.get("src") if content is not None else None,
                point.findall("{*}navPoint"),
            )

        def pages():
            self.warn(
                "page_list",
                "If you apply a template, the list of printed page numbers is left out.",
            )

        for path, item in self.items.values():
            if "nav" in item.get("properties", "").split():
                root = xml(self.data[path])
                navs = {t: n for n in root.iter("{*}nav") for t in types(n)}
                if "page-list" in navs:
                    pages()
                if "toc" in navs:
                    return tree(navs["toc"].findall("{*}ol/{*}li"), path, from_nav)
        for path, item in self.items.values():
            if item.get("media-type") == "application/x-dtbncx+xml":
                root = xml(self.data[path])
                if root.find("{*}pageList") is not None:
                    pages()
                return tree(root.findall("{*}navMap/{*}navPoint"), path, from_ncx)
        return []

    def book(self):
        cover, dropped = self.cover(), False
        files = []
        for ref in self.package.findall("{*}spine/{*}itemref"):
            path, item = self.items[ref.get("idref")]
            if "nav" in item.get("properties", "").split():
                self.path = path
                self.warn(
                    "contents_page",
                    "If you apply a template, the contents page is replaced by the reader’s own table of contents.",
                )
                continue
            if path in {f[0] for f in files}:
                raise Unsupported("a page that repeats")
            body, blocks, kinds = self.page(path)
            pictures = [b for b in blocks if b.type == "image"]
            if len(blocks) == len(pictures) == 1:
                asset = next(
                    a for a in self.assets.values() if a.id == pictures[0].assetId
                )
                if not cover and "cover" in kinds and not files:
                    cover = asset.sourceRef
                if asset.sourceRef == cover and not dropped:
                    # The builder writes this page again from the metadata.
                    dropped = asset
                    self.targets = {
                        k: v for k, v in self.targets.items() if v != blocks[0].id
                    }
                    continue
            files.append((path, body, blocks, kinds))
        every = [b for f in files for root in f[2] for b in root.walk()]
        if not any(self.drafts.get(b.id) for b in every):
            raise Unsupported("pictures only and no text")
        self.kinds = {b.id: b.type for b in every}
        self.tops = {b.id: r.id for f in files for r in f[2] for b in r.walk()}
        self.finish(every)
        for block, key in self.described:
            target = self.targets.get(key)
            if block.type in ("image", "table") and self.kinds.get(target) == "caption":
                block.captionId = target
        for path, body, blocks, _ in files:
            found = "".join(
                r.text or "" for root in blocks for b in root.walk() for r in b.runs
            )
            if bare(shown(body)) != bare(found):
                raise Unsupported("text in an unusual place")
        meta = self.metadata()
        toc = self.contents()
        self.promote(toc, every)
        sections = self.sections(files, toc)
        if not toc:
            toc = [
                Node(label=words(s.blocks[0]), target=s.blocks[0].id)
                for s in sections
                if s.blocks[0].type == "heading"
            ] or [
                Node(
                    label=meta.title or "Untitled source",
                    target=sections[0].blocks[0].id,
                )
            ]
        used = {b.assetId for b in every if b.assetId}
        assets = [a for a in self.assets.values() if a.id in used]
        if cover:
            on_page = next((a for a in assets if a.sourceRef == cover), None)
            if on_page and not dropped:
                meta.coverAssetId = on_page.id
            else:
                asset = dropped or self.asset(cover, None)
                assets.append(asset.model_copy(update={"id": "cover"}))
                meta.coverAssetId = "cover"
        book = Book(
            source=Source(format="epub", id="source"),
            metadata=meta,
            styles={},
            sections=sections,
            assets=assets,
            toc=toc,
            warnings=self.warnings,
        )
        book._files = {a.key: self.files[a.key] for a in assets}
        return book

    @staticmethod
    def promote(toc, blocks):
        """A paragraph that the contents list names word for word is a heading."""
        known = {b.id: b for b in blocks}

        def visit(entries, level):
            for node in entries:
                block = known[node.target]
                if (
                    block.type == "paragraph"
                    and not block.wordRole
                    and words(block).casefold() == node.label.casefold()
                ):
                    block.type, block.level = "heading", min(level, 3)
                visit(node.children, level + 1)

        visit(toc, 1)

    @staticmethod
    def sections(files, toc):
        labels, pending = {}, list(toc)
        while pending:
            node = pending.pop()
            labels[node.target] = node.label
            pending += node.children
        sections, started = [], False
        for path, _, blocks, kinds in files:
            groups = []
            for block in blocks:
                # Several chapters may share a file. A number stays with its title.
                if not groups or (
                    block.level == 1
                    and block.id in labels
                    and any(b.type != "heading" and not b.wordRole for b in groups[-1])
                ):
                    groups.append([])
                groups[-1].append(block)
            for group in groups:
                first = group[0]
                if "part" in kinds or first.wordRole in ("part-title", "part-number"):
                    role = "part"
                elif first.wordRole in FRONT:
                    role = "front"
                elif first.wordRole in BACK or "backmatter" in kinds:
                    role = "back"
                elif slug(labels.get(first.id)) in FILES:
                    role = "back" if started else "front"
                elif first.type == "heading" or started:
                    role, started = "chapter", True
                else:
                    role = "front"
                sections.append(
                    Section(
                        id=f"c{len(sections) + 1}",
                        role=role,
                        sourceRef=path,
                        blocks=group,
                    )
                )
        return sections


def read(data, opf):
    """The book inside an unpacked EPUB. Raises Unsupported over losing content."""
    return Reader(data, opf).book()
