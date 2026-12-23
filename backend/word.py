"""Word adapters for trusted local manuscripts."""

import re
import subprocess
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_BREAK, WD_LINE_SPACING
from docx.image.exceptions import UnexpectedEndOfFileError, UnrecognizedImageError
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Length, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run as WordRun
from lxml import etree as ET
from PIL import Image, UnidentifiedImageError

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
    Style,
    WordLayout,
)
from .reasons import Refusal
from .word_chapters import NUMBER, combine_headings
from .word_layout import cached_contents, inspect_margins, positioned, section_settings
from .word_simplify import NOTICES, Simplifier, w

CHAPTER = re.compile(NUMBER.pattern + r"(?:\b.*)?", re.IGNORECASE)


LIST_FORMATS = {
    "decimal": "decimal",
    "decimalZero": "decimal",
    "lowerLetter": "lower-alpha",
    "upperLetter": "upper-alpha",
    "lowerRoman": "lower-roman",
    "upperRoman": "upper-roman",
}


def preflight(path):
    if path.suffix.lower() != ".docx" or path.stat().st_size > 50_000_000:
        raise Refusal("word_too_large", "Expected a DOCX up to 50 MB")
    try:
        with ZipFile(path) as z:
            from .packages import inspect_package

            if (
                len(z.filelist) > 2000
                or sum(i.file_size for i in z.filelist) > 100_000_000
            ):
                raise Refusal("word_too_large", "DOCX exceeds expansion limits")
            try:
                # Embedded workbooks and objects are never opened or copied.
                inspect_package(z, opaque="word/embeddings/")
            except ValueError as exc:
                raise Refusal("word_unsafe", str(exc)) from exc
            names = set()
            for entry in z.filelist:
                name = entry.filename
                if (
                    name in names
                    or name.startswith("/")
                    or "\\" in name
                    or ".." in PurePosixPath(name).parts
                    or entry.flag_bits & 1
                ):
                    raise Refusal("word_unsafe", "Unsafe archive member")
                names.add(name)
                if name.endswith((".xml", ".rels")):
                    root = ET.fromstring(
                        z.read(name),
                        ET.XMLParser(resolve_entities=False, no_network=True),
                    )
                    if root.getroottree().docinfo.doctype:
                        raise Refusal("word_unsafe", "Unsupported XML doctype")
            if not any(re.fullmatch(r"word/document\d*\.xml", n) for n in names):
                raise Refusal("word_damaged", "Missing Word document")
    except (BadZipFile, ET.XMLSyntaxError) as exc:
        raise Refusal("word_damaged", "Invalid DOCX package") from exc


def document(path):
    try:
        return Document(path)
    except (KeyError, ValueError, AttributeError, OSError) as exc:
        raise Refusal("word_damaged", "Unreadable DOCX parts") from exc


def language_of(path):
    """Read the language Word stored for the default text, such as es or de."""
    preflight(Path(path))
    doc = document(path)
    for node in doc.styles.element.xpath(
        './w:style[@w:type="paragraph" and @w:default="1"]/w:rPr/w:lang/@w:val'
        "|./w:docDefaults/w:rPrDefault/w:rPr/w:lang/@w:val"
    )[::-1]:
        found = re.fullmatch(r"([a-zA-Z]{2,3})(?:-[a-zA-Z0-9]{1,8})*", node)
        if found:
            return found[1].lower()
    return None


def ancestry(style):
    seen = set()
    while style:
        if style.style_id in seen:
            raise Refusal("word_structure", "Cyclic Word style")
        seen.add(style.style_id)
        yield style
        style = style.base_style


def first(objects, key):
    return next((v for obj in objects if (v := getattr(obj, key)) is not None), None)


def paragraph_style(p):
    formats = [p.paragraph_format, *(s.paragraph_format for s in ancestry(p.style))]

    def pt(key):
        v = first(formats, key)
        return v.pt if v is not None else None

    for node in [p._p, *(s.element for s in ancestry(p.style))]:
        for jc in node.xpath("./w:pPr/w:jc"):
            value = jc.get(qn("w:val"))
            if value in ("start", "end"):
                rtl = bool(node.xpath("./w:pPr/w:bidi"))
                jc.set(qn("w:val"), "right" if (value == "end") != rtl else "left")
    align = first(formats, "alignment")
    line = first(formats, "line_spacing")
    fonts = [s.font for s in ancestry(p.style)]
    size = first(fonts, "size")
    rule = first(formats, "line_spacing_rule")
    ratio = line if isinstance(line, float) else None
    if isinstance(line, Length):
        ratio = round(line.pt / (size.pt if size else 12), 2)
        if rule == WD_LINE_SPACING.AT_LEAST:
            ratio = max(ratio, 1.2)
        # An exact height below the text size clips on screens.
        ratio = min(4, max(1, ratio))
    return Style(
        fontFamily=first(fonts, "name"),
        sizePt=size.pt if size else None,
        sourceName=p.style.name,
        alignment=align.name.lower() if align is not None else None,
        indentPt=pt("first_line_indent"),
        leftIndentPt=pt("left_indent"),
        beforePt=pt("space_before"),
        afterPt=pt("space_after"),
        lineHeight=ratio or None,
        rightIndentPt=pt("right_indent"),
        color=text_color(fonts),
        allCaps=True if first(fonts, "all_caps") else None,
    )


def text_color(fonts):
    """Keep readable text colors. Black and near-white follow the reader's theme."""
    for font in fonts:
        node = font.element.find(f"{qn('w:rPr')}/{qn('w:color')}")
        value = node.get(qn("w:val")) if node is not None else None
        if not value:
            continue
        if not re.fullmatch("[0-9A-Fa-f]{6}", value):
            return None
        channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        light = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        ]
        luminance = sum(a * b for a, b in zip((0.2126, 0.7152, 0.0722), light))
        if max(channels) < 0.12 or 1.05 / (luminance + 0.05) < 3:
            return None
        return "#" + value.lower()
    return None


def check_children(element, allowed):
    tags = {qn("w:" + tag) for tag in allowed.split()}
    for child in element:
        if child.tag not in tags:
            raise Refusal(
                "word_structure",
                f"Review unsupported Word element {ET.QName(child).localname}",
            )


DOC_MARKERS = {
    "0": "decimal",
    "1": "upperRoman",
    "2": "lowerRoman",
    "3": "upperLetter",
    "4": "lowerLetter",
    "22": "decimalZero",
    "23": "bullet",
    "255": "none",
}


def element(name, parent=None, **values):
    el = OxmlElement("w:" + name)
    for key, value in values.items():
        el.set(w(key), str(value))
    if parent is not None:
        parent.append(el)
    return el


def read_doc(path, directory):
    """Run HWPF's read-only binary parser. It never starts a desktop application."""
    root = Path(__file__).resolve().parents[1]
    jars = root / ".tools" / "poi"
    if not jars.exists():
        raise Refusal("doc_setup", "Run python tools/install_poi.py for DOC files")
    xml = Path(directory) / "prose.xml"
    try:
        result = subprocess.run(
            [
                "java",
                "-Djava.awt.headless=true",
                "-Xmx384m",
                "-cp",
                str(jars / "*"),
                str(root / "tools" / "ReadDoc.java"),
                str(path.resolve()),
                str(xml),
            ],
            timeout=60,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise Refusal("doc_setup", "Java is missing") from exc
    except subprocess.TimeoutExpired as exc:
        raise Refusal("doc_damaged", "Apache POI timed out") from exc
    if result.returncode == 3:
        raise Refusal("doc_notes")
    if result.returncode:
        raise Refusal("doc_damaged", "Apache POI could not safely read this DOC")
    return ET.parse(
        xml, ET.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    ).getroot()


def normalize(path, directory):
    """Rebuild binary DOC records as DOCX, then let the shared adapter apply its rules."""
    source = read_doc(path, directory)
    doc = Document()
    doc.core_properties.author = source.get("author", "")[:255]
    doc.core_properties.title = source.get("title", "")[:255]
    styles = {s.name.lower(): s.name for s in doc.styles if s.type == 1}
    notices = {n.get("code") for n in source.iter("notice")}
    numbering = doc.part.numbering_part.element
    lists = {}

    def number(p, node):
        """Give each list its own definition, one marker format per level."""
        ident = node.get("list")
        fmt = DOC_MARKERS.get(node.get("marker"))
        if not ident or fmt == "none":
            return
        if fmt is None:
            notices.add("changed_list")
            fmt = "bullet"
        if ident not in lists:
            key = 1000 + len(lists)
            abstract = element("abstractNum", abstractNumId=key)
            numbering.insert(0, abstract)
            num = element("num", numbering, numId=key)
            element("abstractNumId", num, val=key)
            lists[ident] = key, abstract
        key, abstract = lists[ident]
        level = node.get("level")
        if not any(lvl.get(w("ilvl")) == level for lvl in abstract):
            element("numFmt", element("lvl", abstract, ilvl=level), val=fmt)
        props = p._p.get_or_add_pPr().get_or_add_numPr()
        props.get_or_add_ilvl().val = int(level)
        props.get_or_add_numId().val = key

    def fill(p, node):
        p.style = styles.get(node.get("style", "").lower(), "Normal")
        fmt = p.paragraph_format
        fmt.page_break_before = node.get("pageBefore") == "true"
        for key, name in (
            ("first_line_indent", "indent"),
            ("space_before", "before"),
            ("space_after", "after"),
        ):
            setattr(fmt, key, Pt(int(node.get(name)) / 20))
        if "list" not in node.attrib:
            for key, name in (("left_indent", "left"), ("right_indent", "right")):
                if int(node.get(name)):
                    setattr(fmt, key, Pt(int(node.get(name)) / 20))
        p.alignment = int(node.get("align")) if int(node.get("align")) < 4 else 3
        number(p, node)
        for child in node:
            if child.tag == "page":
                p.add_run().add_break(WD_BREAK.PAGE)
            elif child.tag == "field":
                element("fldChar", p.add_run()._r, fldCharType=child.get("type"))
            elif child.tag == "instruction":
                element("instrText", p.add_run()._r).text = child.text
            elif child.tag == "bookmark":
                element("bookmarkStart", p._p, name=child.get("name"), id=0)
            elif child.tag == "symbol":
                element(
                    "sym",
                    p.add_run()._r,
                    char=child.get("char"),
                    font=child.get("font"),
                )
            elif child.tag == "picture":
                try:
                    shape = p.add_run().add_picture(
                        BytesIO((Path(directory) / child.get("file")).read_bytes())
                    )
                except (UnrecognizedImageError, UnexpectedEndOfFileError, OSError):
                    notices.add("changed_picture_format")
                    continue
                if child.get("alt"):
                    shape._inline.docPr.set("descr", child.get("alt"))
            elif child.tag == "run":
                add_text(p, child)

    def add_text(p, child):
        run = p.add_run(child.text)
        for key in (
            "bold",
            "italic",
            "underline",
            "strike",
            "small_caps",
            "all_caps",
            "hidden",
            "superscript",
            "subscript",
        ):
            if child.get(key):
                setattr(run.font, key, True)
        if child.get("font"):
            run.font.name = child.get("font")
        if int(child.get("size")) > 0:
            run.font.size = Pt(int(child.get("size")) / 2)
        if child.get("color"):
            # Word stores the color bytes as blue, green, red.
            value = int(child.get("color")) & 0xFFFFFF
            run.font.color.rgb = RGBColor(
                value & 255, value >> 8 & 255, value >> 16 & 255
            )
        for key, tag in (("deleted", "del"), ("inserted", "ins")):
            if child.get(key):
                holder = element(tag)
                run._r.addprevious(holder)
                holder.append(run._r)
                break

    def fill_table(node):
        # Equal column edges line up across rows. Word lets them drift slightly.
        edges = []
        for value in sorted(
            {
                edge
                for cell in node.iter("cell")
                for left in [int(cell.get("left"))]
                for edge in (left, left + int(cell.get("width")))
            }
        ):
            if not edges or value - edges[-1] > 40:
                edges.append(value)

        def column(value):
            return min(range(len(edges)), key=lambda i: abs(edges[i] - value))

        table = element("tbl", element("body"))
        for row in node:
            tr = element("tr", table)
            if row.get("header"):
                element("tblHeader", element("trPr", tr))
            last = None
            at = 0
            for cell in row:
                left = int(cell.get("left"))
                right = column(left + int(cell.get("width")))
                span = max(1, right - max(at, column(left)))
                at = max(at, column(left)) + span
                if cell.get("covered") and last is not None:
                    last[1] += span
                    target = last[0]
                else:
                    target = element("tc", tr)
                    last = [target, span, cell]
                    element("tcPr", target)
                props = target.find(w("tcPr"))
                for old in list(props):
                    props.remove(old)
                if last[1] > 1:
                    element("gridSpan", props, val=last[1])
                if last[2].get("tall"):
                    element("vMerge", props, val="restart")
                elif last[2].get("below"):
                    element("vMerge", props)
                for child in cell.iter("p"):
                    fill(Paragraph(element("p", target), doc), child)
                if target.find(w("p")) is None:
                    element("p", target)
        doc.element.body.insert(len(doc.element.body) - 1, table)

    section = None
    for node in source:
        if node.tag == "section":
            section = (
                doc.sections[0]
                if section is None
                else doc.add_section(WD_SECTION(int(node.get("start"))))
            )
            section.different_first_page_header_footer = node.get("first") == "true"
            props = section._sectPr
            for name in ("pgNumType", "vAlign"):
                for old in props.findall(w(name)):
                    props.remove(old)
            number_type = element("pgNumType", props)
            fmt = DOC_MARKERS.get(node.get("format"))
            if fmt in (
                "decimal",
                "upperRoman",
                "lowerRoman",
                "upperLetter",
                "lowerLetter",
            ):
                number_type.set(w("fmt"), fmt)
            if node.get("restart"):
                number_type.set(w("start"), node.get("restart"))
            vertical = {"0": "top", "1": "center", "2": "both", "3": "bottom"}
            element("vAlign", props, val=vertical.get(node.get("vertical"), "top"))
        elif node.tag == "table":
            fill_table(node)
        elif node.tag == "p":
            fill(doc.add_paragraph(), node)
    dest = Path(directory) / "prose.docx"
    doc.save(dest)
    return dest, source.attrib, sorted(notices)


def extract(
    path, *, language, title=None, author=None, cover=None, publisher=None, isbn=None
):
    path = Path(path)
    if path.suffix.lower() == ".doc":
        with path.open("rb") as f:
            if (
                f.read(8) != bytes.fromhex("d0cf11e0a1b11ae1")
                or path.stat().st_size > 50_000_000
            ):
                raise Refusal("doc_damaged", "Expected a legacy Word binary")
        with TemporaryDirectory() as temp:
            normalized, attrs, notices = normalize(path, temp)
            book = extract(
                normalized,
                language=language,
                title=title,
                author=author,
                cover=cover,
                publisher=publisher,
                isbn=isbn,
            )
        book.source = Source(
            wordLayout=book.source.wordLayout,
            format="doc",
            id="src" + sha256(path.read_bytes()).hexdigest(),
        )
        for obj in [*book.chapters(), *book.blocks(), *book.assets]:
            obj.sourceRef = "normalized/" + obj.sourceRef
        from .model import WarningItem

        known = {item.code for item in book.warnings}
        for code in notices:
            if code not in known:
                book.warnings.append(
                    WarningItem(
                        code=code, sourceRef=book.source.id, message=NOTICES[code]
                    )
                )
        if attrs.get("margins") == "true":
            book.source.wordLayout.legacyMargins = True
            book.source.wordLayout.pageFields += int(attrs.get("fields", "0"))
            book.warnings.append(
                WarningItem(
                    code="print_margins",
                    sourceRef=book.source.id,
                    message="Print headers and footers are excluded from reflow. Check their contents.",
                )
            )
        book.warnings.append(
            WarningItem(
                code="normalized",
                sourceRef=book.source.id,
                message="Review Apache POI normalization against original DOC",
            )
        )
        return book
    preflight(path)
    doc = document(path)
    simplified = []

    def changed(code, ref, message=None):
        simplified.append(
            {"code": code, "sourceRef": ref, "message": message or NOTICES[code]}
        )

    Simplifier(doc.part, "word/document.xml", changed).run(doc.element.body)
    saved_toc = cached_contents(doc)
    check_children(doc.element.body, "p sectPr tbl")
    meta = Metadata(
        title=title or doc.core_properties.title or None,
        author=author or doc.core_properties.author or None,
        language=language,
        publisher=publisher,
        isbn=isbn,
    )
    sections, styles, toc, warnings = [], {}, [], simplified
    if saved_toc:
        warnings.append(
            {
                "code": "saved_toc",
                "sourceRef": "word/document.xml",
                "message": "Review the saved contents page. Printed page numbers can change in reflow.",
            }
        )
    assets, files = [], {}
    anchors = {}
    notes = {}
    layout = WordLayout(sections=section_settings(doc))
    with ZipFile(path) as z:
        inspect_margins(z, layout, warnings)
    stories = {
        rel.reltype.rsplit("/", 1)[-1].removesuffix("s"): rel.target_part
        for rel in doc.part.rels.values()
        if not rel.is_external
    }
    with ZipFile(path) as z:
        for kind in ("footnote", "endnote"):
            name = f"word/{kind}s.xml"
            part = stories.get(kind, doc.part)
            if kind in stories:
                blob = part.blob
            elif name in z.namelist():
                blob = z.read(name)
            else:
                continue
            simplifier = Simplifier(part, name, changed)
            for entry in parse_xml(blob):
                if (
                    entry.tag == w(kind)
                    and entry.get(w("type"), "normal") == "normal"
                    and entry.get(w("id"))
                ):
                    simplifier.run(entry)
                    notes[kind + entry.get(w("id"))] = entry

    def asset(data, ref, alt):
        if len(data) > 50_000_000:
            raise Refusal("word_image", "Image too large")
        try:
            with Image.open(BytesIO(data)) as img:
                if img.width * img.height > 40_000_000:
                    raise Refusal("word_image", "Unsupported image dimensions")
                kind = "JPEG" if img.format == "MPO" else img.format
                if kind in ("TIFF", "BMP", "WEBP", "DIB", "PPM"):
                    # Lossless copy, because eBooks cannot show these formats.
                    clean = BytesIO()
                    mode = "RGBA" if "A" in img.getbands() else "RGB"
                    img.convert(mode).save(clean, "PNG")
                    data, kind = clean.getvalue(), "PNG"
                elif kind in ("JPEG", "PNG", "GIF"):
                    img.verify()
                else:
                    raise UnidentifiedImageError(kind)
                size = img.size
        except (Image.DecompressionBombError, SyntaxError) as exc:
            raise Refusal("word_image", "Unreadable image") from exc
        key = (
            sha256(data).hexdigest()
            + "."
            + {"JPEG": "jpg", "PNG": "png", "GIF": "gif"}[kind]
        )
        files[key] = data
        a = Asset(
            id="img" + str(len(assets) + 1),
            key=key,
            mediaType=Image.MIME[kind],
            width=size[0],
            height=size[1],
            alt=alt,
            sourceRef=ref,
        )
        assets.append(a)
        return a.id

    if cover:
        meta.coverAssetId = asset(Path(cover).read_bytes(), "cover", meta.title)
    index = 0
    pending = []
    style_cache, mark_cache = {}, {}

    def paragraph(p, role=None, refbase="word/document.xml"):
        nonlocal index
        index += 1
        ident = f"b{index}"
        ref = f"{refbase}#p{index}"
        style = f"s{index}"
        ppr = p._p.pPr
        signature = ET.tostring(ppr) if ppr is not None else None
        if signature not in style_cache:
            style_cache[signature] = paragraph_style(p)
        styles[style] = style_cache[signature]
        style_name = styles[style].sourceName
        text = p.text.strip()
        check_children(p._p, "pPr r bookmarkStart bookmarkEnd proofErr hyperlink")
        for mark in p._p.xpath("./w:bookmarkStart"):
            anchors[mark.get(qn("w:name"))] = ident
        drawings = p._p.xpath(".//w:drawing")
        if drawings:
            rel = p._p.xpath(".//a:blip")[0].get(qn("r:embed"))
            alt = p._p.xpath(".//wp:docPr/@descr")
            try:
                picture = asset(
                    doc.part.related_parts[rel].blob, ref, alt[0] if alt else None
                )
            except (UnidentifiedImageError, OSError, KeyError):
                changed("changed_picture_format", ref)
                return Block(id=ident, style=style, type="paragraph", sourceRef=ref)
            if not alt:
                warnings.append(
                    {
                        "code": "missing_alt",
                        "sourceRef": ref,
                        "message": "Review image alternative text",
                    }
                )
            return Block(id=ident, sourceRef=ref, type="image", assetId=picture)
        match = re.fullmatch(r"Heading ([1-6])", style_name, re.IGNORECASE)
        level = int(match[1]) if match and text and not role else None
        if (
            not level
            and not role
            and p._p not in saved_toc
            and len(text) < 100
            and CHAPTER.fullmatch(text)
            and not re.search(r"\s[a-zà-ÿ][^\s]*[.,;]$", text)
            and not re.search(r"(?:\t|\.{2,}|…+)\s*\d+$", text)
        ):
            level = 1
            warnings.append(
                {
                    "code": "inferred_heading",
                    "sourceRef": ref,
                    "message": "Review inferred chapter",
                }
            )
        kind = role or (
            "heading"
            if level
            else "sceneBreak"
            if text in ("***", "* * *", "⁂")
            else {
                "quote": "quote",
                "intense quote": "quote",
                "verse": "verse",
                "poetry": "verse",
                "caption": "caption",
            }.get(style_name.lower(), "paragraph")
        )
        runs = []
        for child in p._p.xpath("./w:r|./w:hyperlink"):
            link = None
            bookmark = None
            if child.tag == qn("w:hyperlink"):
                check_children(child, "r proofErr")
                link = child.get("href")
                if not link:
                    bookmark = child.get(qn("w:anchor"))
                elements = child.xpath("./w:r")
            else:
                elements = [child]
            for element in elements:
                check_children(
                    element,
                    "rPr t br cr tab lastRenderedPageBreak footnoteReference footnoteRef endnoteReference endnoteRef",
                )
                r = WordRun(element, p)
                # Identical run properties within the same paragraph style resolve alike.
                run_key = (
                    style_name,
                    ET.tostring(element.rPr) if element.rPr is not None else None,
                )
                if run_key not in mark_cache:
                    fonts = [
                        r.font,
                        *(s.font for s in ancestry(r.style)),
                        *(s.font for s in ancestry(p.style)),
                    ]
                    hidden = bool(first(fonts, "hidden"))
                    marks = [
                        name
                        for key, name in (
                            ("strike", "strike"),
                            ("double_strike", "strike"),
                            ("bold", "bold"),
                            ("italic", "italic"),
                            ("underline", "underline"),
                            ("superscript", "superscript"),
                            ("subscript", "subscript"),
                            ("small_caps", "smallCaps"),
                        )
                        if first(fonts, key)
                    ]
                    if marks.count("strike") > 1:
                        marks.remove("strike")
                    direct_fonts = [r.font, *(s.font for s in ancestry(r.style))]
                    mark_cache[run_key] = (
                        hidden,
                        marks,
                        text_color(direct_fonts),
                        True if first(direct_fonts, "all_caps") else None,
                    )
                hidden, marks, color, caps = mark_cache[run_key]
                if hidden:
                    if r.text:
                        changed("changed_hidden_text", ref)
                    continue
                direct = None
                if r.font.size or r.font.name or color or caps:
                    direct = f"r{index}_{len(runs)}"
                    styles[direct] = Style(
                        sourceName=r.style.name,
                        fontFamily=r.font.name,
                        sizePt=r.font.size.pt if r.font.size else None,
                        color=color,
                        allCaps=caps,
                    )
                for note in element.xpath("./w:footnoteReference|./w:endnoteReference"):
                    key = ET.QName(note).localname.removesuffix("Reference") + note.get(
                        qn("w:id")
                    )
                    if key not in notes or key in pending or role == "note":
                        changed("changed_note", ref)
                        continue
                    pending.append(key)
                    runs.append(Run(text=str(len(pending)), noteId=key))
                for i, part in enumerate(r.text.split("\n")):
                    if i:
                        runs.append(Run(**{"break": True}))
                    if part:
                        run = Run(text=part, marks=marks, href=link, style=direct)
                        if bookmark:
                            unresolved.append((run, bookmark))
                        runs.append(run)
        return Block(
            id=ident, style=style, type=kind, level=level, sourceRef=ref, runs=runs
        )

    def table_rows(table):
        rows = []
        open_cells = {}
        for tr in table._tbl.tr_lst:
            cells = []
            column = sum(int(v) for v in tr.xpath("./w:trPr/w:gridBefore/@w:val"))
            for tc in tr.tc_lst:
                check_children(tc, "tcPr p")
                merge = tc.xpath("./w:tcPr/w:vMerge")
                span = tc.grid_span
                blocks = [paragraph(Paragraph(p, doc), "paragraph") for p in tc.p_lst]
                owner = open_cells.get(column)
                if merge and merge[0].get(w("val"), "continue") != "restart" and owner:
                    owner.rowSpan += 1
                    # Word hides text left in a covered cell. Keep it readable.
                    owner.blocks.extend(b for b in blocks if b.runs or b.assetId)
                else:
                    cell = Cell(
                        blocks=blocks,
                        colSpan=span,
                        header=bool(tr.xpath("./w:trPr/w:tblHeader")),
                    )
                    cells.append(cell)
                    open_cells[column] = cell if merge else None
                column += span
            if cells:
                rows.append(cells)
            else:
                # Every cell continues from above, so the row adds nothing.
                for cell in {id(c): c for c in open_cells.values() if c}.values():
                    cell.rowSpan -= 1
        return rows

    def place(dest, block, marker, position, i):
        """Add a list item below the deepest open list that can hold it."""
        level, fmt = marker
        ordered = fmt != "bullet"
        kind = LIST_FORMATS[fmt] if ordered else None

        def fresh():
            return Block(
                id=f"list{i}",
                wordPosition=position,
                sourceRef=block.sourceRef,
                type="list",
                items=[[block]],
                ordered=ordered,
                numbering=kind if kind != "decimal" else None,
            )

        holder = dest
        depth = 0
        while depth < level and holder and holder[-1].type == "list":
            holder = holder[-1].items[-1]
            depth += 1
        last = holder[-1] if holder else None
        if (
            last is not None
            and last.type == "list"
            and last.ordered == ordered
            and (last.numbering or "decimal") == (kind or "decimal")
        ):
            last.items.append([block])
        else:
            holder.append(fresh())

    unresolved = []
    stack = []
    numbered = next(
        (
            rel.target_part.element
            for rel in doc.part.rels.values()
            if rel.reltype.endswith("/numbering") and not rel.is_external
        ),
        None,
    )

    def numbering(p, style_name):
        """Return the list level and marker format, or None for ordinary text."""
        num = p.xpath("./w:pPr/w:numPr")
        if num:
            levels = num[0].xpath("./w:ilvl/@w:val")
            idents = num[0].xpath("./w:numId/@w:val")
            level = min(8, max(0, int(levels[0]))) if levels else 0
            if idents:
                if idents[0] == "0":
                    return None
                fmt = numbering_format(idents[0], level)
                if fmt == "none":
                    return None
                if fmt != "bullet" and fmt not in LIST_FORMATS:
                    changed("changed_list", "word/numbering.xml")
                    fmt = "decimal" if fmt else "bullet"
                return level, fmt
        match = re.match(r"List (Bullet|Number)(?: ([2-5]))?$", style_name)
        if match:
            fmt = "bullet" if match[1] == "Bullet" else "decimal"
            return int(match[2] or 1) - 1, fmt
        return None

    def numbering_format(ident, level):
        if numbered is None:
            return None
        for _ in range(4):
            abstract = numbered.xpath(
                f'./w:num[@w:numId="{int(ident)}"]/w:abstractNumId/@w:val'
            )
            if not abstract:
                return None
            base = f'./w:abstractNum[@w:abstractNumId="{int(abstract[0])}"]'
            formats = numbered.xpath(f'{base}/w:lvl[@w:ilvl="{level}"]/w:numFmt/@w:val')
            if formats:
                return formats[0]
            # A shared list style points at the definition that holds the levels.
            shared = numbered.xpath(base + "/w:numStyleLink/@w:val")
            linked = (
                doc.styles.element.xpath(
                    "./w:style[@w:styleId=$v]/w:pPr/w:numPr/w:numId/@w:val",
                    v=shared[0],
                )
                if shared
                else []
            )
            if not linked:
                return None
            ident = linked[0]
        return None

    for i, (obj, position) in enumerate(positioned(doc, layout, ancestry, first), 1):
        marker = None
        if isinstance(obj, Table):
            rows = table_rows(obj)
            if not any(
                b.assetId or any(r.text for r in b.runs)
                for row in rows
                for cell in row
                for b in cell.blocks
            ):
                changed("changed_empty_table", f"word/document.xml#tbl{i}")
                continue
            block = Block(
                id=f"table{i}",
                type="table",
                rows=rows,
                sourceRef=f"word/document.xml#tbl{i}",
            )
        else:
            block = paragraph(obj)
            position.contentsEntry = obj._p in saved_toc
            marker = numbering(obj._p, styles[f"s{index}"].sourceName)
            if marker and block.level:
                # Word generates this number. The heading text itself has none.
                changed("changed_list", block.sourceRef)
                marker = None
        block.wordPosition = position
        if not sections or block.level == 1:
            sections.append(
                Section(
                    id=f"c{len(sections) + 1}",
                    role="chapter" if block.level else "front",
                    sourceRef=block.sourceRef,
                    blocks=[],
                )
            )
            node = Node(
                label=obj.text.strip() if block.level else meta.title or "Front matter",
                target=block.id,
            )
            toc.append(node)
            stack = [(1, node)]
        elif block.level:
            while len(stack) > 1 and stack[-1][0] >= block.level:
                stack.pop()
            node = Node(label=obj.text.strip(), target=block.id)
            stack[-1][1].children.append(node)
            stack.append((block.level, node))
        dest = sections[-1].blocks
        if block.type == "caption" and dest and dest[-1].type == "image":
            dest[-1].captionId = block.id
        if marker:
            place(dest, block, marker, position, i)
        else:
            dest.append(block)
    if set(notes) - set(pending):
        changed("changed_note", "word/document.xml")
    for key in pending:
        entry = notes[key]
        check_children(entry, "p")
        paras = [
            paragraph(
                Paragraph(p, doc), "note", "word/" + ET.QName(entry).localname + "s.xml"
            )
            for p in entry
        ]
        if not paras:
            paras = [
                paragraph(Paragraph(OxmlElement("w:p"), doc), "note", "word/notes.xml")
            ]
        content = []
        for n, p in enumerate(paras):
            if n:
                content.append(Run(**{"break": True}))
            content += p.runs
        sections[-1].blocks.append(
            Block(
                id=key,
                type="note",
                sourceRef=paras[0].sourceRef,
                runs=content,
                style=paras[0].style,
            )
        )
    present = {b.id for s in sections for root in s.blocks for b in root.walk()}
    for run, anchor in unresolved:
        if anchors.get(anchor) not in present:
            changed("changed_link", "word/document.xml")
            continue
        run.target = anchors[anchor]
    if not sections:
        raise Refusal("word_empty", "No manuscript text")
    kept = set()
    warnings = [
        item
        for item in warnings
        if not item["code"].startswith("changed_")
        or not (item["code"] in kept or kept.add(item["code"]))
    ]
    book = Book(
        source=Source(
            wordLayout=layout, id="src" + sha256(path.read_bytes()).hexdigest()
        ),
        metadata=meta,
        styles=styles,
        sections=sections,
        toc=toc,
        warnings=warnings,
        assets=assets,
    )
    combine_headings(book)
    book._files = files
    if not any(r.text and r.text.strip() for b in book.blocks() for r in b.runs):
        raise Refusal("word_empty", "No manuscript text")
    return book
