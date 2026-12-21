"""Build and independently reopen a prose EPUB before publication."""

import json
import re
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from lxml import etree as ET

from .scratch import scratch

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
    "superscript": "sup",
    "subscript": "sub",
    "smallCaps": "span",
}


def css(book, mode):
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
        rules = "p { margin:0; }"
        for key, s in book.styles.items():
            values = []
            for name, v in [
                ("text-indent", s.indentPt),
                ("margin-top", s.beforePt),
                ("margin-bottom", s.afterPt),
            ]:
                if v is not None:
                    values.append(f"{name}:{v / 12:g}em")
            if s.fontFamily and re.fullmatch(r"[\w -]+", s.fontFamily):
                values.append(f'font-family:"{s.fontFamily}",serif')
            if s.sizePt:
                values.append(f"font-size:{s.sizePt / 12:g}rem")
            if s.alignment:
                values.append("text-align:" + s.alignment)
            if s.lineHeight:
                values.append(f"line-height:{s.lineHeight:g}")
            rules += f"\n.{key} {{" + ";".join(values) + "}"
    rules += "\nbody{line-height:1.45; margin:5%} h1,h2,h3{line-height:1.2;overflow-wrap:break-word} img{max-width:100%;height:auto} table{border-collapse:collapse} td,th{border:1px solid;padding:.3em} .verse,.caption,.note,li p,td p{ text-indent:0 } .caption{text-align:center;font-style:italic} .note{font-size:.9em} .reference{vertical-align:super;font-size:.75em}"
    return (
        rules
        + "\np, h1, h2, h3, h4, h5, h6 { white-space:pre-wrap; }\np:empty { min-height:1em; }\n.scene { text-align:center; text-indent:0; }\n.caps { font-variant:small-caps; }"
    )


def page(title, lang):
    html = ET.Element(NS + "html", nsmap={None: X, "epub": EP}, lang=lang)
    html.set("{http://www.w3.org/XML/1998/namespace}lang", lang)
    head = ET.SubElement(html, NS + "head")
    ET.SubElement(head, NS + "title").text = title
    ET.SubElement(head, NS + "link", rel="stylesheet", href="book.css", type="text/css")
    return html, ET.SubElement(html, NS + "body")


def locations(book):
    return {
        b.id: s.id + ".xhtml#" + b.id
        for s in book.chapters()
        for root in s.blocks
        for b in root.walk()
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


def chapter(section, label, lang, links, assets, returns):
    html, body = page(label, lang)

    def render(parent, b):
        el = ET.SubElement(parent, NS + block_tag(b), id=b.id)
        if b.captionId and links[b.captionId].split("#")[0] == section.id + ".xhtml":
            el.set("aria-describedby", b.captionId)
        el.set(
            "class",
            (
                (b.style or "") + " " + ("scene" if b.type == "sceneBreak" else b.type)
            ).strip(),
        )
        if b.type == "note":
            el.set(f"{{{EP}}}type", "footnote")
        if b.assetId:
            a = assets[b.assetId]
            ET.SubElement(el, NS + "img", src=a.key, alt=a.alt or "")
        for row in b.rows:
            tr = ET.SubElement(el, NS + "tr")
            for cell in row:
                td = ET.SubElement(
                    tr,
                    NS + ("th" if cell.header else "td"),
                    rowspan=str(cell.rowSpan),
                    colspan=str(cell.colSpan),
                )
                for child in cell.blocks:
                    render(td, child)
        for group in b.items:
            li = ET.SubElement(el, NS + "li")
            for child in group:
                render(li, child)
        for run in b.runs:
            if run.br:
                ET.SubElement(el, NS + "br")
                continue
            current = el
            if run.href or run.target or run.noteId:
                current = ET.SubElement(
                    current, NS + "a", href=run.href or links[run.target or run.noteId]
                )
                if run.noteId:
                    current.set(f"{{{EP}}}type", "noteref")
                    current.set("class", "reference")
                    current.set("id", "ref-" + run.noteId)
            if run.style:
                current = ET.SubElement(
                    current, NS + "span", attrib={"class": run.style}
                )
            for mark in run.marks:
                current = ET.SubElement(current, NS + MARK[mark])
                if mark == "smallCaps":
                    current.set("class", "caps")
            if len(current):
                current[-1].tail = (current[-1].tail or "") + run.text
            else:
                current.text = (current.text or "") + run.text
        if b.id in returns:
            ET.SubElement(
                el, NS + "a", href=returns[b.id], attrib={"class": "return"}
            ).text = "↩"

    for block in section.blocks:
        render(body, block)
    return ET.tostring(html, encoding="utf-8")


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

    item("css", "book.css", "text/css")
    item("nav", "nav.xhtml").set("properties", "nav")
    return package, spine, item


def write_container(z):
    z.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
    z.writestr(
        "META-INF/container.xml",
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
    )


def build(book, mode, path):
    meta = book.metadata
    if not all(x and x.strip() for x in (meta.title, meta.author, meta.language)):
        raise ValueError("Supply title, author and language")
    links = locations(book)
    assets = {a.id: a for a in book.assets}
    returns = {
        r.noteId: links[b.id].split("#")[0] + "#ref-" + r.noteId
        for b in book.blocks()
        for r in b.runs
        if r.noteId
    }
    package, spine, item = package_parts(meta)
    nav, body = page(meta.title, meta.language)
    toc = ET.SubElement(body, NS + "nav")
    toc.set(f"{{{EP}}}type", "toc")
    ol = ET.SubElement(toc, NS + "ol")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        write_container(z)
        z.writestr("EPUB/book.css", css(book, mode).encode())

        seen = {}
        for a in assets.values():
            data = book._files.get(a.key)
            if not data or sha256(data).hexdigest() != a.key.split(".")[0]:
                raise ValueError("Missing or modified image")
            if a.key not in seen:
                seen[a.key] = item(a.id, a.key, a.mediaType)
                z.writestr("EPUB/" + a.key, data)
            if a.id == meta.coverAssetId:
                seen[a.key].set("properties", "cover-image")

        def navigation(nodes, parent):
            for node in nodes:
                li = ET.SubElement(parent, NS + "li")
                ET.SubElement(li, NS + "a", href=links[node.target]).text = node.label
                if node.children:
                    navigation(node.children, ET.SubElement(li, NS + "ol"))

        navigation(book.toc, ol)
        for section in book.chapters():
            href = section.id + ".xhtml"
            item(section.id, href)
            ET.SubElement(spine, "itemref", idref=section.id)
            label = next(
                (n.label for n in book.toc if links[n.target].startswith(href + "#")),
                meta.title,
            )
            z.writestr(
                "EPUB/" + href,
                chapter(section, label, meta.language, links, assets, returns),
            )
        z.writestr("EPUB/nav.xhtml", ET.tostring(nav, encoding="utf-8"))
        z.writestr("EPUB/content.opf", ET.tostring(package, encoding="utf-8"))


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
            yield from formatted_text(child, marks + (ET.QName(child).localname,))
        if child.tail:
            yield from ((c, marks) for c in child.tail)


def compare(book, path, mode=None):
    from itertools import zip_longest

    links = locations(book)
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
        if spine != [s.id for s in book.chapters()]:
            raise ValueError("Spine mismatch")
        if mode and z.read("EPUB/book.css") != css(book, mode).encode():
            raise ValueError("Stylesheet mismatch")
        nav = ET.fromstring(z.read("EPUB/nav.xhtml"))
        if [(a.text, a.get("href")) for a in nav.iter(NS + "a")] != list(toc(book.toc)):
            raise ValueError("Navigation mismatch")
        for a in book.assets:
            if z.read("EPUB/" + a.key) != book._files[a.key]:
                raise ValueError("Asset mismatch")
        for section in book.chapters():
            body = ET.fromstring(z.read(f"EPUB/{section.id}.xhtml")).find(NS + "body")
            elements = [
                el
                for el in body.iter()
                if el.get("id") and not el.get("id").startswith("ref-")
            ]
            blocks = [b for root in section.blocks for b in root.walk()]
            if [b.id for b in blocks] != [el.get("id") for el in elements]:
                raise ValueError("Block order mismatch")
            for b, el in zip(blocks, elements, strict=True):
                if el.tag != NS + block_tag(b) or (
                    b.style and b.style not in el.get("class", "").split()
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
                    and el.find(NS + "img").get("src") != assets[b.assetId].key
                ):
                    raise ValueError("Image mismatch")
                actual = [
                    a.get("href")
                    for a in el.iter(NS + "a")
                    if a.get("class") != "return"
                ]
                expected = [
                    r.href or links[r.target or r.noteId]
                    for r in b.runs
                    if r.href or r.target or r.noteId
                ]
                if actual != expected:
                    raise ValueError("Link mismatch")

                def characters(runs):
                    for r in runs:
                        tags = tuple(
                            (["a"] if r.target or r.noteId or r.href else [])
                            + (["span"] if r.style else [])
                            + [MARK[m] for m in r.marks]
                        )
                        for c in r.text or "\n":
                            yield c, tags

                if any(
                    a != e
                    for a, e in zip_longest(formatted_text(el), characters(b.runs))
                ):
                    raise ValueError(f"Content mismatch at {b.sourceRef}")


def recommend(book):
    kinds = {b.type for b in book.blocks()}
    if "verse" in kinds:
        return "elegant"
    if kinds & {"list", "table", "note"} or any(n.children for n in book.toc):
        return "modern"
    return "classic"


def convert(book, mode, output, *, auto=True, stage=None):
    from .quality import qualify

    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    if output.suffix.lower() != ".epub":
        raise ValueError("Expected .epub output")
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
        "fontFallbacks": sorted(
            {
                style.fontFamily
                for style in book.styles.values()
                if style.fontFamily and mode == "preserve"
            }
        ),
        "design": mode,
        "recommendation": recommend(book),
        "sections": len(book.sections),
        "assets": len(book.assets),
        "blocks": sum(1 for _ in book.blocks()),
        "warnings": [w.model_dump() for w in book.warnings],
    }
