"""Build and independently reopen a prose EPUB before publication."""

import json
import re
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from lxml import etree as ET

from .markup import Markup, links_of
from .scratch import scratch
from .stylesheet import class_names, tidy
from .word_structure import element_counts, prepare

X = "http://www.w3.org/1999/xhtml"
OPF = "http://www.idpf.org/2007/opf"
DC = "http://purl.org/dc/elements/1.1/"
EP = "http://www.idpf.org/2007/ops"
NS = "{" + X + "}"
MODES = ("classic", "modern", "elegant", "preserve")
MARK = {
    "bold": "strong",
    "italic": "em",
    "underline": "u",
    "strike": "s",
    "superscript": "sup",
    "subscript": "sub",
    "smallCaps": "span",
}
INLINE = {"a", "span", "strong", "em", "u", "s", "sup", "sub", "br", "img"}
LIST_TYPES = {
    "lower-alpha": "a",
    "upper-alpha": "A",
    "lower-roman": "i",
    "upper-roman": "I",
}


def embedded_fonts(book, mode):
    if mode != "preserve" or book.source.format != "pdf":
        return {}
    return {f.key: "font/" + f.key[-3:] for f in book.fonts if f.key}


def css(book, mode, plan=None):
    """Every rule the design offers. The book keeps those it uses."""
    if mode not in MODES:
        raise ValueError("Unknown design")
    if mode != "preserve":
        directory = Path(__file__).parent / "templates" / mode
        config = json.loads((directory / "config.json").read_text(encoding="utf8"))
        rules = (directory / "stylesheet.css").read_text(encoding="utf8")
        if config["dropCaps"] and mode in ("classic", "elegant"):
            rules += "\nh1 + p.paragraph::first-letter{font-size:2em;line-height:1}"
        if mode == "elegant" and config["indent"]:
            rules += "\np.paragraph+p.paragraph{text-indent:1.25em}"
    else:
        plan = plan or plan_markup(book, mode)
        rules = "p { margin:0; }"
        resources = embedded_fonts(book, mode)
        for face in book.fonts:
            if face.key not in resources:
                continue
            if not re.fullmatch(r"[\w -]+", face.family):
                raise ValueError("Invalid embedded font family")
            slant = "italic" if face.italic else "normal"
            rules += f'\n@font-face {{font-family:"{face.family}";font-style:{slant};font-weight:{face.weight};src:url("{plan.fonts[face.key]}")}}'
        rules += plan.rules
    rules += "\nbody{line-height:1.45; margin:5%} h1,h2,h3{line-height:1.2;overflow-wrap:break-word} img{max-width:100%;height:auto} table{border-collapse:collapse} td,th{border:1px solid;padding:.3em} .verse,.caption,.note,li p,td p{ text-indent:0 } .caption{text-align:center;font-style:italic} .cover-page{margin:0;text-align:center} .note{font-size:.9em} li p[class],td p[class],th p[class]{margin-left:0;margin-right:0;text-indent:0} .reference{vertical-align:super;font-size:.75em}"
    if book.source.format == "pdf":
        rules += """
.section-label {display:block;font-size:.72em;font-weight:normal;margin-bottom:1.5em}
.cover img,.title-art img,.illustration img,.ornament img {display:block;margin:0 auto;max-width:100%;height:auto}
.cover img {max-height:95vh;width:auto}
.title-art {padding:15% 0 1.2em}
body .subtitle,body .author-name {text-align:center;text-indent:0;margin:0;overflow-wrap:anywhere}
body .author-name {margin-top:4em;font-size:1.6em;letter-spacing:.08em}
body p {word-wrap:break-word;overflow-wrap:break-word;overflow-wrap:anywhere}
body.publication {margin:.5em;font:1em/1.25 "Times New Roman",serif;text-align:left}
body.publication p {font:inherit;text-indent:0;margin:1em 0 0;white-space:normal}
body.publication p:first-child {margin-top:0}
body.publication p.revision {margin-top:3em}
body.publication table.editions {margin-top:1em;width:100%;break-inside:avoid}
body.publication .editions td {border:0;padding:0 .5em .25em 0;vertical-align:top;overflow-wrap:anywhere}
body.publication .editions td:last-child {padding-right:0}
body.publication .editions td p {margin:0}
.illustration {margin:0 auto 1.2em;break-inside:avoid}
.ornament {margin:1.5em auto}
.division {page-break-before:always;text-align:center;margin:5em auto 2em}
"""
        if mode == "preserve":
            rules += """
body {margin:.5em;font-family:serif}
body .prose,body .compact,body .indented {margin:0 0 1.167em;text-indent:0;orphans:2;widows:2;hyphens:none;white-space:normal}
body .compact,body .indented {margin-bottom:0}
body .indented {text-indent:1.5em}
body h1 {text-align:center;margin:7.583rem auto 3em;font-size:1.167em;page-break-after:avoid;break-after:avoid;white-space:normal}
body h1.chapter-title {font-size:2.083em;font-weight:normal;margin:3.583em auto 1.167em}
body h1.section-title .section-label,body h1.part-title .section-label {font-weight:normal;font-size:1rem;line-height:1.2;margin-bottom:2.25em}
body.part h1 {font-size:1.583em;margin-top:15rem;text-transform:uppercase}
body.part h1 .section-label {font-size:1.5rem;text-transform:none}
body .illustration {margin-bottom:1.167em}
body .ornament {margin:0 auto 1.167em}
body .illustration img {max-height:70vh;width:auto}
body .title-art {padding:5em 0 .5em}
body .subtitle {font-size:1.5em;line-height:1.2;font-weight:900;text-transform:uppercase}
body .author-name {font-size:2.083em;line-height:1.2;font-weight:300;letter-spacing:normal;margin-top:6.6em}
body .subtitle + .author-name {font-size:2.584em;font-weight:900;margin-top:4.35em}
@media (max-height:32em) {
 body h1,body.part h1,body h1.chapter-title,body .author-name,body .subtitle + .author-name {margin-top:1.5em}
 body .title-art {padding-top:1em}
}
"""
    if mode == "preserve" and book.source.wordLayout:
        rules += "\nh1 + h1 {page-break-before:avoid;break-before:avoid}"
        rules += "\n.word-break:not(:first-child) {page-break-before:always;break-before:page}"
    if mode != "preserve" and book.source.format in ("doc", "docx", "epub"):
        rules += "\n" + (directory.parent / "word.css").read_text(encoding="utf8")
        rules += "\n" + (directory / "word.css").read_text(encoding="utf8")
    return (
        rules
        + "\np, h1, h2, h3, h4, h5, h6 { white-space:pre-wrap; }\np:empty { min-height:1em; }\n.scene-break { text-align:center; text-indent:0; }\n.caps { font-variant:small-caps; }"
    )


def page(title, lang):
    html = ET.Element(NS + "html", nsmap={None: X, "epub": EP}, lang=lang)
    html.set("{http://www.w3.org/XML/1998/namespace}lang", lang)
    head = ET.SubElement(html, NS + "head")
    ET.SubElement(head, NS + "title").text = title
    ET.SubElement(
        head, NS + "link", rel="stylesheet", href="style.css", type="text/css"
    )
    return html, ET.SubElement(html, NS + "body")


def plan_markup(book, mode):
    """Name everything once the design's own class names are known."""
    plan = Markup(book, None, cover_page(book))
    if mode:
        reserved = class_names(css(book, mode, plan))
        plan = Markup(book, mode, cover_page(book), reserved)
        plan.known = class_names(css(book, mode, plan))
    return plan


def indent(el, depth=0):
    """Lay out containers. Text elements keep their exact whitespace."""
    children = list(el)
    if (
        not children
        or el.text
        or any(c.tail for c in children)
        or all(ET.QName(c).localname in INLINE for c in children)
    ):
        return
    el.text = "\n" + "  " * (depth + 1)
    for child in children:
        indent(child, depth + 1)
        child.tail = el.text
    children[-1].tail = "\n" + "  " * depth


def document(root, doctype="<!DOCTYPE html>\n"):
    indent(root)
    return (
        b'<?xml version="1.0" encoding="utf-8"?>\n'
        + doctype.encode()
        + ET.tostring(root, encoding="utf-8")
        + b"\n"
    )


def elements_used(roots):
    """Every distinct tag and class combination in the book."""
    return {
        (ET.QName(el).localname, frozenset((el.get("class") or "").split()))
        for root in roots
        for el in root.iter()
    }


def block_tag(b):
    return (
        f"h{b.level}"
        if b.level
        else {
            "table": "table",
            "image": "div",
            "quote": "blockquote",
            "note": "aside",
            "list": "ol" if b.ordered else "ul",
        }.get(b.type, "p")
    )


def chapter(section, plan, contents):
    book = plan.book
    html, body = page(
        plan.labels.get(section.id, book.metadata.title), book.metadata.language
    )
    if not plan.pdf and section.blocks:
        kind = {
            "book-title": "titlepage",
            "copyright": "copyright-page",
            "dedication": "dedication",
            "epigraph": "epigraph",
        }.get(section.blocks[0].wordRole)
        if not kind and book.source.format == "epub" and section.role == "part":
            kind = "part"
        if kind:
            body.set(f"{{{EP}}}type", kind)

    if plan.pdf and section.blocks:
        first = section.blocks[0]
        kind = {
            "copyright": "copyright-page",
            "cover": "cover",
            "title-page": "titlepage",
        }.get(first.id)
        if kind == "copyright-page":
            body.set("class", "publication")
        if section.role == "part":
            body.set("class", "part")
        if not kind and first.level:
            kind = section.role
        if kind:
            body.set(f"{{{EP}}}type", kind)

    own = {b.id for root in section.blocks for b in root.walk()}
    assets = {a.id: a for a in book.assets}

    def render(parent, b):
        el = ET.SubElement(parent, NS + block_tag(b))
        if b.id in plan.ids:
            el.set("id", plan.ids[b.id])
        if b.captionId in own:
            el.set("aria-describedby", plan.ids[b.captionId])
        if b.numbering:
            el.set("type", LIST_TYPES[b.numbering])
        if names := plan.block_class(b):
            el.set("class", names)
        if b.type == "note":
            el.set(
                f"{{{EP}}}type", "endnote" if b.wordRole == "endnotes" else "footnote"
            )
        if b.assetId:
            a = assets[b.assetId]
            ET.SubElement(el, NS + "img", src=plan.images[a.key], alt=a.alt or "")
        for row in b.rows:
            tr = ET.SubElement(el, NS + "tr")
            for cell in row:
                td = ET.SubElement(tr, NS + ("th" if cell.header else "td"))
                if cell.rowSpan > 1:
                    td.set("rowspan", str(cell.rowSpan))
                if cell.colSpan > 1:
                    td.set("colspan", str(cell.colSpan))
                for child in cell.blocks:
                    render(td, child)
        for group in b.items:
            li = ET.SubElement(el, NS + "li")
            for child in group:
                render(li, child)
        write_runs(el, b)
        if b.id in plan.returns:
            ET.SubElement(
                el, NS + "a", href=plan.returns[b.id], attrib={"class": "return"}
            ).text = "↩"
        if not len(el) and not el.text:
            # Readers that treat the page as HTML need a closing tag.
            el.text = ""

    def write_runs(el, b):
        # Neighbouring runs share every tag they have in common.
        opened = []
        for piece in plan.pieces(b):
            if piece.text is None:
                ET.SubElement(el, NS + "br")
                opened = []
                continue
            path = [("a", (piece.link, piece.note))] if piece.link else []
            if piece.span:
                path.append(("span", piece.span))
            path += [
                (MARK[m], "caps" if m == "smallCaps" else None) for m in piece.marks
            ]
            shared = 0
            while (
                shared < min(len(path), len(opened))
                and path[shared] == opened[shared][0]
            ):
                shared += 1
            opened = opened[:shared]
            for step in path[shared:]:
                tag, value = step
                child = ET.SubElement(opened[-1][1] if opened else el, NS + tag)
                if tag == "a":
                    child.set("href", piece.link)
                    if piece.note:
                        child.set(f"{{{EP}}}type", "noteref")
                        child.set("class", "reference")
                        if piece.note not in referenced:
                            referenced.add(piece.note)
                            child.set("id", plan.reference(piece.note))
                elif value:
                    child.set("class", value)
                opened.append((step, child))
            current = opened[-1][1] if opened else el
            if len(current):
                current[-1].tail = (current[-1].tail or "") + piece.text
            else:
                current.text = (current.text or "") + piece.text

    # An ID may appear once, so only the first mention of a note carries it.
    name = plan.files[section.id] + ".xhtml#"
    referenced = {k for k, v in plan.returns.items() if not v.startswith(name)}
    for block in section.blocks:
        render(body, block)
        if block.id in contents:
            listing = ET.SubElement(body, NS + "ol", attrib={"class": "chapter-links"})
            for entry in contents[block.id]:
                li = ET.SubElement(listing, NS + "li")
                ET.SubElement(
                    li, NS + "a", href=plan.links[entry.target]
                ).text = entry.label
    return html


def package_parts(meta):
    package = ET.Element("package", nsmap={None: OPF, "dc": DC}, version="3.0")
    package.set("unique-identifier", "uid")
    md = ET.SubElement(package, "metadata")
    ET.SubElement(md, f"{{{DC}}}identifier", id="uid").text = "urn:uuid:" + str(uuid4())
    for name, value in [
        ("title", meta.title),
        ("creator", meta.author),
        ("language", meta.language),
    ]:
        ET.SubElement(md, f"{{{DC}}}" + name).text = value
    ET.SubElement(md, "meta", property="dcterms:modified").text = datetime.now(
        UTC
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    if meta.publisher:
        ET.SubElement(md, f"{{{DC}}}publisher").text = meta.publisher
    if meta.isbn:
        ET.SubElement(md, f"{{{DC}}}identifier").text = "urn:isbn:" + meta.isbn
    manifest = ET.SubElement(package, "manifest")
    spine = ET.SubElement(package, "spine")

    def item(key, href, mime="application/xhtml+xml"):
        return ET.SubElement(
            manifest, "item", id=key, href=href, attrib={"media-type": mime}
        )

    item("style", "style.css", "text/css")
    item("nav", "nav.xhtml").set("properties", "nav")
    return package, spine, item


def accessibility(md, *, modes, sufficient, features, hazard, summary):
    """Declare what readers and stores can expect, in schema.org terms."""
    for name, values in (
        ("accessMode", modes),
        ("accessModeSufficient", [sufficient]),
        ("accessibilityFeature", features),
        ("accessibilityHazard", [hazard]),
        ("accessibilitySummary", [summary]),
    ):
        for value in values:
            ET.SubElement(md, "meta", property="schema:" + name).text = value


def describe(book, md):
    shown = {b.assetId for b in book.blocks() if b.assetId}
    if cover_page(book):
        shown.add(book.metadata.coverAssetId)
    pictures = [a for a in book.assets if a.id in shown and not a.decorative]
    described = all((a.alt or "").strip() for a in pictures)
    accessibility(
        md,
        modes=["textual"] + (["visual"] if pictures else []),
        sufficient="textual" if described else "textual,visual",
        features=[
            "structuralNavigation",
            "tableOfContents",
            "readingOrder",
            "displayTransformability",
            *(["alternativeText"] if pictures and described else []),
        ],
        hazard="unknown"
        if any(a.mediaType == "image/gif" for a in pictures)
        else "none",
        summary="The text can be resized, searched and read aloud, and headings are marked."
        + ("" if described else " Some pictures have no text description."),
    )


def cover_page(book):
    """A stored cover needs its own page unless the book already shows it."""
    cover = book.metadata.coverAssetId
    return bool(cover) and all(b.assetId != cover for b in book.blocks())


def write_container(z):
    z.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
    root = ET.Element(
        "container",
        nsmap={None: "urn:oasis:names:tc:opendocument:xmlns:container"},
        version="1.0",
    )
    ET.SubElement(
        ET.SubElement(root, "rootfiles"),
        "rootfile",
        attrib={
            "full-path": "EPUB/content.opf",
            "media-type": "application/oebps-package+xml",
        },
    )
    z.writestr("META-INF/container.xml", document(root, ""))


def build(book, mode, path):
    meta = book.metadata
    if not all(x and x.strip() for x in (meta.title, meta.author, meta.language)):
        raise ValueError("Supply title, author and language")
    plan = plan_markup(book, mode)
    assets = {a.id: a for a in book.assets}
    package, spine, item = package_parts(meta)
    describe(book, package.find("metadata"))
    nav, body = page(meta.title, meta.language)
    toc = ET.SubElement(body, NS + "nav")
    toc.set(f"{{{EP}}}type", "toc")
    ol = ET.SubElement(toc, NS + "ol")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        write_container(z)
        for i, (key, mime) in enumerate(embedded_fonts(book, mode).items(), 1):
            data = book._files.get(key)
            if not data or sha256(data).hexdigest() != key.split(".")[0]:
                raise ValueError("Missing or modified font")
            item(f"font-{i}", plan.fonts[key], mime)
            z.writestr("EPUB/" + plan.fonts[key], data)
        seen = {}
        for a in assets.values():
            data = book._files.get(a.key)
            if not data or sha256(data).hexdigest() != a.key.split(".")[0]:
                raise ValueError("Missing or modified image")
            if a.key not in seen:
                href = plan.images[a.key]
                stem = Path(href).stem
                key = "cover-image" if stem == "cover" else stem
                seen[a.key] = item(key, href, a.mediaType)
                z.writestr("EPUB/" + href, data)
            if a.id == meta.coverAssetId:
                seen[a.key].set("properties", "cover-image")

        def navigation(nodes, parent):
            for node in nodes:
                li = ET.SubElement(parent, NS + "li")
                ET.SubElement(
                    li, NS + "a", href=plan.links[node.target]
                ).text = node.label
                if node.children:
                    navigation(node.children, ET.SubElement(li, NS + "ol"))

        navigation(book.toc, ol)
        contents = {}
        if book.source.wordLayout:
            from .word_chapters import empty_contents

            contents = empty_contents(book)
        pages = {}
        if cover_page(book):
            doc, front = page("Cover", meta.language)
            front.set(f"{{{EP}}}type", "cover")
            front.set("class", "cover-page")
            ET.SubElement(
                ET.SubElement(front, NS + "div"),
                NS + "img",
                src=plan.images[assets[meta.coverAssetId].key],
                alt=assets[meta.coverAssetId].alt or meta.title,
            )
            pages["cover"] = doc
        for section in book.chapters():
            pages[plan.files[section.id]] = chapter(section, plan, contents)
        for name, doc in pages.items():
            item(name, name + ".xhtml")
            ET.SubElement(spine, "itemref", idref=name)
            z.writestr(f"EPUB/{name}.xhtml", document(doc))
        z.writestr("EPUB/nav.xhtml", document(nav))
        rules = tidy(css(book, mode, plan), elements_used(pages.values()))
        z.writestr("EPUB/style.css", rules.encode())
        z.writestr("EPUB/content.opf", document(package, ""))


def formatted_text(element, marks=()):
    """Walk actual XHTML and associate each character with its enclosing marks."""
    if element.text:
        yield from ((c, marks) for c in element.text)
    for child in element:
        if child.get("class") == "return":
            continue
        if child.tag == NS + "br":
            yield ("\n", ())
        else:
            tag = ET.QName(child).localname
            if tag == "span":
                tag = "span." + (child.get("class") or "")
            yield from formatted_text(child, marks + (tag,))
        if child.tail:
            yield from ((c, marks) for c in child.tail)


def compare(book, path, mode=None):
    """Reopen the EPUB and check it against the book, character by character."""
    from itertools import zip_longest

    plan = plan_markup(book, mode)
    links = plan.links
    assets = {a.id: a for a in book.assets}

    def toc(nodes):
        for node in nodes:
            yield node.label, links[node.target]
            yield from toc(node.children)

    with ZipFile(path) as z:
        package = ET.fromstring(z.read("EPUB/content.opf"))
        spine = [r.get("idref") for r in package.findall(".//{*}itemref")]
        manifest = {
            item.get("id"): item.get("href") for item in package.findall(".//{*}item")
        }
        if any(manifest.get(key) != key + ".xhtml" for key in spine):
            raise ValueError("Manifest mismatch")
        front = ["cover"] if cover_page(book) else []
        if spine != front + [plan.files[s.id] for s in book.chapters()]:
            raise ValueError("Spine mismatch")
        if front:
            shown = ET.fromstring(z.read("EPUB/cover.xhtml")).findall(f".//{NS}img")
            if [i.get("src") for i in shown] != [
                plan.images[assets[book.metadata.coverAssetId].key]
            ]:
                raise ValueError("Cover mismatch")
        if mode:
            expected = embedded_fonts(book, mode)
            declared = {
                i.get("href"): i.get("media-type")
                for i in package.findall(".//{*}item")
                if i.get("media-type", "").startswith("font/")
            }
            if declared != {plan.fonts[k]: m for k, m in expected.items()} or {
                p for p in z.namelist() if p.startswith("EPUB/fonts/")
            } != {"EPUB/" + plan.fonts[k] for k in expected}:
                raise ValueError("Font manifest mismatch")
            for key in expected:
                if z.read("EPUB/" + plan.fonts[key]) != book._files[key]:
                    raise ValueError("Font mismatch")
        nav = ET.fromstring(z.read("EPUB/nav.xhtml"))
        if [(a.text, a.get("href")) for a in nav.iter(NS + "a")] != list(toc(book.toc)):
            raise ValueError("Navigation mismatch")
        for a in book.assets:
            if z.read("EPUB/" + plan.images[a.key]) != book._files[a.key]:
                raise ValueError("Asset mismatch")
        pages = {key: ET.fromstring(z.read(f"EPUB/{manifest[key]}")) for key in spine}
        if mode:
            rules = tidy(css(book, mode, plan), elements_used(pages.values()))
            if z.read("EPUB/style.css") != rules.encode():
                raise ValueError("Stylesheet mismatch")
        for section in book.chapters():
            body = pages[plan.files[section.id]].find(NS + "body")
            holders = {NS + "td", NS + "th", NS + "li"}
            added = {
                el
                for listing in body.findall(f"{NS}ol[@class='chapter-links']")
                for el in listing.iter()
            }
            elements = [
                el
                for el in body.iterdescendants()
                if (el.getparent() is body or el.getparent().tag in holders)
                and el not in added
            ]
            blocks = [b for root in section.blocks for b in root.walk()]
            if [plan.ids.get(b.id) for b in blocks] != [
                el.get("id") for el in elements
            ]:
                raise ValueError("Block order mismatch")
            for b, el in zip(blocks, elements, strict=True):
                if el.tag != NS + block_tag(b) or (
                    mode and el.get("class") != plan.block_class(b)
                ):
                    raise ValueError("Formatting mismatch at " + b.sourceRef)
                if b.rows:
                    expected_cells = [
                        ("th" if c.header else "td", c.rowSpan, c.colSpan)
                        for row in b.rows
                        for c in row
                    ]
                    cells = [
                        (
                            ET.QName(c).localname,
                            int(c.get("rowspan", "1")),
                            int(c.get("colspan", "1")),
                        )
                        for row in el
                        for c in row
                    ]
                    if cells != expected_cells or len(el) != len(b.rows):
                        raise ValueError("Table structure mismatch")
                    continue
                if b.items:
                    if len(el) != len(b.items):
                        raise ValueError("List mismatch")
                    continue
                if (
                    b.assetId
                    and el.find(NS + "img").get("src")
                    != plan.images[assets[b.assetId].key]
                ):
                    raise ValueError("Image mismatch")
                actual = [
                    a.get("href")
                    for a in el.iter(NS + "a")
                    if a.get("class") != "return"
                ]
                pieces = plan.pieces(b)
                source = "".join(r.text or "\n" for r in b.runs)
                if source != "".join(p.text or "\n" for p in pieces):
                    raise ValueError(f"Content mismatch at {b.sourceRef}")
                expected = links_of(pieces)
                if actual != expected:
                    raise ValueError("Link mismatch")

                def characters(pieces=pieces):
                    for piece in pieces:
                        tags = tuple(
                            (["a"] if piece.link else [])
                            + ([f"span.{piece.span}"] if piece.span else [])
                            + [
                                "span.caps" if m == "smallCaps" else MARK[m]
                                for m in piece.marks
                            ]
                        )
                        for c in piece.text or "\n":
                            yield c, tags

                def visible(pairs):
                    """Without a design only the text and its marks are known."""
                    for c, tags in pairs:
                        yield (
                            c,
                            tags
                            if mode
                            else tuple(
                                t
                                for t in tags
                                if t == "span.caps" or not t.startswith("span.")
                            ),
                        )

                if any(
                    a != e
                    for a, e in zip_longest(
                        visible(formatted_text(el)), visible(characters())
                    )
                ):
                    raise ValueError(f"Content mismatch at {b.sourceRef}")


def recommend(book):
    kinds = {b.type for b in book.blocks()}
    if "verse" in kinds:
        return "elegant"
    if kinds & {"list", "table", "note"} or any(n.children for n in book.toc):
        return "modern"
    return "classic"


def convert(
    book,
    mode,
    output,
    *,
    auto=True,
    stage=None,
    word_overrides=None,
    source_metadata=None,
):
    from .quality import qualify

    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    if output.suffix.lower() != ".epub":
        raise ValueError("Expected .epub output")
    detected = []
    if mode != "preserve" and book.source.format in ("doc", "docx"):
        from .word_review import confidence_counts

        rows = []
        confirmed = book.metadata
        if source_metadata is not None:
            book = book.model_copy(update={"metadata": source_metadata})
        book, detected = prepare(book, overrides=word_overrides, rows=rows)
        if source_metadata is not None:
            if (
                book.toc
                and book.toc[0].label == (book.metadata.title or "Front matter")
                and book.sections[0].role == "front"
            ):
                book.toc[0].label = confirmed.title
            book.metadata = confirmed
        confidence = confidence_counts(rows)
        by_id = {r["id"]: r for r in rows}
        for item in detected:
            evidence = by_id[item["id"]]
            item.update(
                confidence=evidence["confidence"],
                reason=evidence["reason"],
                suggestedRole=evidence["role"],
            )
    elif word_overrides:
        raise ValueError("Word review requires a Word template")
    with scratch(output.parent) as folder:
        path = Path(folder) / "candidate.epub"
        build(book, mode, path)
        report = qualify(
            path,
            output,
            auto=auto,
            stage=stage,
            verify=lambda p: compare(book, p, mode),
        )
    return {
        **report,
        "sourceId": book.source.id,
        "sourceFormat": book.source.format,
        **(
            {"wordLayout": book.source.wordLayout.model_dump()}
            if book.source.wordLayout
            else {}
        ),
        "fontFaces": [f.model_dump() for f in book.fonts] if mode == "preserve" else [],
        "fontFallbacks": sorted({f.family for f in book.fonts if not f.key})
        if mode == "preserve" and book.fonts
        else sorted(
            {
                style.fontFamily
                for style in book.styles.values()
                if style.fontFamily and mode == "preserve"
            }
        ),
        "design": mode,
        **({"detectedElements": detected} if detected else {}),
        **(
            {
                "elementCounts": element_counts(book),
                "confidenceCounts": confidence,
                "wordOverrides": word_overrides or {},
            }
            if mode != "preserve" and book.source.format in ("doc", "docx")
            else {}
        ),
        "recommendation": recommend(book),
        "sections": len(book.sections),
        "assets": len(book.assets),
        "coverPage": cover_page(book),
        "blocks": sum(1 for _ in book.blocks()),
        "warnings": [w.model_dump() for w in book.warnings],
    }
