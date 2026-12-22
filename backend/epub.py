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
from .word_structure import WORD_ROLES, element_counts, prepare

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


def embedded_fonts(book, mode):
    if mode != "preserve" or book.source.format != "pdf":
        return {}
    return {f.key: "font/" + f.key[-3:] for f in book.fonts if f.key}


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
        resources = embedded_fonts(book, mode)
        for face in book.fonts:
            if face.key not in resources:
                continue
            if not re.fullmatch(r"[\w -]+", face.family):
                raise ValueError("Invalid embedded font family")
            slant = "italic" if face.italic else "normal"
            rules += f'\n@font-face {{font-family:"{face.family}";font-style:{slant};font-weight:{face.weight};src:url("fonts/{face.key}")}}'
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
                fallback = (
                    "sans-serif"
                    if s.fontFamily
                    in {"Montserrat", "HelveticaLT", "Oswald", "Helvetica", "Arial"}
                    else "serif"
                )
                family = f'"{s.fontFamily}",{fallback}'
                if book.source.format == "pdf":
                    family = {
                        "HelveticaLT": '"Helvetica LT Std Cond Blk","HelveticaLT",sans-serif',
                        "Oswald": '"Oswald Light","Oswald",sans-serif',
                        "Montserrat": '"Montserrat (TT)","Montserrat",sans-serif',
                    }.get(s.fontFamily, family)
                if any(
                    f.key in resources and f.family == s.fontFamily for f in book.fonts
                ):
                    family = f'"{s.fontFamily}",{fallback}'
                values.append("font-family:" + family)
            if s.sizePt:
                values.append(f"font-size:{s.sizePt / 12:g}rem")
            if s.alignment:
                values.append("text-align:" + s.alignment)
            if s.lineHeight:
                values.append(f"line-height:{s.lineHeight:g}")
            if values:
                rules += f"\n.{key} {{" + ";".join(values) + "}"
    rules += "\nbody{line-height:1.45; margin:5%} h1,h2,h3{line-height:1.2;overflow-wrap:break-word} img{max-width:100%;height:auto} table{border-collapse:collapse} td,th{border:1px solid;padding:.3em} .verse,.caption,.note,li p,td p{ text-indent:0 } .caption{text-align:center;font-style:italic} .note{font-size:.9em} .reference{vertical-align:super;font-size:.75em}"
    if book.source.format == "pdf":
        rules += """
.section-label {display:block;font-size:.72em;font-weight:normal;margin-bottom:1.5em}
.cover img,.title-art img,.illustration img,.ornament img {display:block;margin:0 auto;max-width:100%;height:auto}
.cover img {max-height:95vh;width:auto}
.title-art {padding:15% 0 1.2em}
body .subtitle,body .byline {text-align:center;text-indent:0;margin:0;overflow-wrap:anywhere}
body .byline {margin-top:4em;font-size:1.6em;letter-spacing:.08em}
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
body .byline {font-size:2.083em;line-height:1.2;font-weight:300;letter-spacing:normal;margin-top:6.6em}
body .subtitle + .byline {font-size:2.584em;font-weight:900;margin-top:4.35em}
@media (max-height:32em) {
 body h1,body.part h1,body h1.chapter-title,body .byline,body .subtitle + .byline {margin-top:1.5em}
 body .title-art {padding-top:1em}
}
"""
    if mode == "preserve" and book.source.wordLayout:
        rules += "\nh1 + h1 {page-break-before:avoid;break-before:avoid}"
        rules += "\n.word-break:not(:first-child) {page-break-before:always;break-before:page}"
    if mode != "preserve" and book.source.format in ("doc", "docx"):
        rules += "\n" + (directory.parent / "word.css").read_text(encoding="utf8")
        rules += "\n" + (directory / "word.css").read_text(encoding="utf8")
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


def anchors(book):
    """Keep internal inventory IDs out of flat PDF prose unless referenced."""
    if book.source.format != "pdf":
        return None
    ids = set()
    nodes = list(book.toc)
    while nodes:
        node = nodes.pop()
        ids.add(node.target)
        nodes.extend(node.children)
    for block in book.blocks():
        if block.captionId:
            ids.add(block.captionId)
        for run in block.runs:
            if run.target or run.noteId:
                ids.add(run.target or run.noteId)
    return ids


def classes(block, pdf, styles):
    role = block.wordRole or ("scene" if block.type == "sceneBreak" else block.type)
    boundary = (
        " word-break" if block.wordPosition and block.wordPosition.boundary else ""
    )
    if not block.style:
        return role + boundary
    if (
        not pdf
        and not block.wordRole
        and block.type == "paragraph"
        and block.style in styles
    ):
        name = styles[block.style].sourceName.strip().casefold()
        role = WORD_ROLES.get(name, role)
    base = block.style.rsplit("-", 1)
    variant = base[0] + " " if pdf and len(base) == 2 and base[1].isdigit() else ""
    return variant + block.style + " " + role + boundary


def chapter(
    section, label, lang, links, assets, returns, targets, styles, contents=None
):
    html, body = page(label, lang)

    if targets is None and section.blocks:
        kind = {
            "book-title": "titlepage",
            "copyright": "copyright-page",
            "dedication": "dedication",
            "epigraph": "epigraph",
        }.get(section.blocks[0].wordRole)
        if kind:
            body.set(f"{{{EP}}}type", kind)

    if targets is not None and section.blocks:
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

    def render(parent, b):
        el = ET.SubElement(parent, NS + block_tag(b))
        if targets is None or b.id in targets:
            el.set("id", b.id)
        if b.captionId and links[b.captionId].split("#")[0] == section.id + ".xhtml":
            el.set("aria-describedby", b.captionId)
        el.set("class", classes(b, targets is not None, styles))
        if b.type == "note":
            el.set(
                f"{{{EP}}}type", "endnote" if b.wordRole == "endnotes" else "footnote"
            )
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
                style = run.style
                if targets is not None and style.startswith("section-label-"):
                    style = "section-label " + style
                current = ET.SubElement(current, NS + "span", attrib={"class": style})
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
        if contents and block.id in contents:
            listing = ET.SubElement(body, NS + "ol", attrib={"class": "chapter-links"})
            for entry in contents[block.id]:
                li = ET.SubElement(listing, NS + "li")
                ET.SubElement(li, NS + "a", href=links[entry.target]).text = entry.label
    if targets is not None:
        body.text = "\n  "
        for child in body:
            child.tail = "\n  "
        body[-1].tail = "\n"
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
    targets = anchors(book)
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

        for i, (key, mime) in enumerate(embedded_fonts(book, mode).items()):
            data = book._files.get(key)
            if not data or sha256(data).hexdigest() != key.split(".")[0]:
                raise ValueError("Missing or modified font")
            item(f"font{i}", "fonts/" + key, mime)
            z.writestr("EPUB/fonts/" + key, data)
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
        contents = {}
        if book.source.wordLayout:
            from .word_chapters import empty_contents

            contents = empty_contents(book)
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
                chapter(
                    section,
                    label,
                    meta.language,
                    links,
                    assets,
                    returns,
                    targets,
                    book.styles,
                    contents,
                ),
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
    targets = anchors(book)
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
        if mode:
            expected = embedded_fonts(book, mode)
            declared = {
                i.get("href"): i.get("media-type")
                for i in package.findall(".//{*}item")
                if i.get("media-type", "").startswith("font/")
            }
            if declared != {"fonts/" + k: m for k, m in expected.items()} or {
                p for p in z.namelist() if p.startswith("EPUB/fonts/")
            } != {"EPUB/fonts/" + k for k in expected}:
                raise ValueError("Font manifest mismatch")
            for key in expected:
                if z.read("EPUB/fonts/" + key) != book._files[key]:
                    raise ValueError("Font mismatch")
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
            elements = (
                [
                    el
                    for el in body.iterdescendants()
                    if el.getparent() is body
                    or el.getparent().tag in {NS + "td", NS + "th", NS + "li"}
                ]
                if targets is not None
                else [
                    el
                    for el in body.iter()
                    if el.get("id") and not el.get("id").startswith("ref-")
                ]
            )
            blocks = [b for root in section.blocks for b in root.walk()]
            expected_ids = [
                b.id if targets is None or b.id in targets else None for b in blocks
            ]
            if expected_ids != [el.get("id") for el in elements]:
                raise ValueError("Block order mismatch")
            for b, el in zip(blocks, elements, strict=True):
                if el.tag != NS + block_tag(b) or el.get("class") != classes(
                    b, targets is not None, book.styles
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
        "blocks": sum(1 for _ in book.blocks()),
        "warnings": [w.model_dump() for w in book.warnings],
    }
