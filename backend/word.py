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
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run as WordRun
from lxml import etree as ET
from PIL import Image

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
from .word_chapters import NUMBER, combine_headings
from .word_layout import cached_contents, inspect_margins, positioned, section_settings

CHAPTER = re.compile(NUMBER.pattern + r"(?:\b.*)?", re.IGNORECASE)


def preflight(path):
    if path.suffix.lower() != ".docx" or path.stat().st_size > 50_000_000:
        raise ValueError("Expected a DOCX up to 50 MB")
    try:
        with ZipFile(path) as z:
            from .packages import inspect_package

            inspect_package(z)
            names = set()
            if (
                len(z.filelist) > 2000
                or sum(i.file_size for i in z.filelist) > 100_000_000
            ):
                raise ValueError("DOCX exceeds expansion limits")
            for entry in z.filelist:
                name = entry.filename
                if (
                    name in names
                    or name.startswith("/")
                    or "\\" in name
                    or ".." in PurePosixPath(name).parts
                    or entry.flag_bits & 1
                ):
                    raise ValueError("Unsafe archive member")
                names.add(name)
                if name.startswith("word/comments") or name.lower().endswith(".bin"):
                    raise ValueError(f"Review unsupported part {name}")
                if name.endswith((".xml", ".rels")):
                    root = ET.fromstring(
                        z.read(name),
                        ET.XMLParser(resolve_entities=False, no_network=True),
                    )
                    if root.getroottree().docinfo.doctype:
                        raise ValueError("Unsupported XML doctype")
                    if name.endswith(".rels") and root.xpath(
                        '//*[@TargetMode="External" and not(contains(@Type,"/hyperlink"))]'
                    ):
                        raise ValueError("Review external references")
            if "word/document.xml" not in names:
                raise ValueError("Missing Word document")
    except (BadZipFile, ET.XMLSyntaxError) as exc:
        raise ValueError("Invalid DOCX package") from exc


def ancestry(style):
    seen = set()
    while style:
        if style.style_id in seen:
            raise ValueError("Cyclic Word style")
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
    return Style(
        fontFamily=first(fonts, "name"),
        sizePt=size.pt if size else None,
        sourceName=p.style.name,
        alignment=align.name.lower() if align is not None else None,
        indentPt=pt("first_line_indent"),
        leftIndentPt=pt("left_indent"),
        beforePt=pt("space_before"),
        afterPt=pt("space_after"),
        lineHeight=line if isinstance(line, float) else None,
    )


def check_children(element, allowed):
    tags = {qn("w:" + tag) for tag in allowed.split()}
    for child in element:
        if child.tag not in tags:
            raise ValueError(
                f"Review unsupported Word element {ET.QName(child).localname}"
            )


def normalize(path, directory):
    """Use HWPF's read-only binary parser, then map prose into the shared adapter."""
    from docx.shared import Pt

    root = Path(__file__).resolve().parents[1]
    jars = root / ".tools" / "poi"
    if not jars.exists():
        raise ValueError("Run python tools/install_poi.py before importing DOC")
    xml = Path(directory) / "prose.xml"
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
    if result.returncode:
        raise ValueError(
            "Apache POI could not safely read this DOC. Review complex objects, protection or damaged content and supply a DOCX."
        )
    source = ET.parse(
        xml, ET.XMLParser(resolve_entities=False, no_network=True)
    ).getroot()
    doc = Document()
    doc.core_properties.author = source.get("author", "")
    doc.core_properties.title = source.get("title", "")
    styles = {s.name.lower(): s.name for s in doc.styles if s.type == 1}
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
                for old in props.findall(qn("w:" + name)):
                    props.remove(old)
            number = OxmlElement("w:pgNumType")
            fmt = {
                "0": "decimal",
                "1": "upperRoman",
                "2": "lowerRoman",
                "3": "upperLetter",
                "4": "lowerLetter",
            }.get(node.get("format"))
            if fmt:
                number.set(qn("w:fmt"), fmt)
            if node.get("restart"):
                number.set(qn("w:start"), node.get("restart"))
            props.append(number)
            align = OxmlElement("w:vAlign")
            align.set(
                qn("w:val"),
                {"0": "top", "1": "center", "2": "both", "3": "bottom"}.get(
                    node.get("vertical"), "top"
                ),
            )
            props.append(align)
            continue
        p = doc.add_paragraph(style=styles.get(node.get("style", "").lower(), "Normal"))
        fmt = p.paragraph_format
        fmt.page_break_before = node.get("pageBefore") == "true"
        fmt.first_line_indent = Pt(int(node.get("indent")) / 20)
        fmt.space_before = Pt(int(node.get("before")) / 20)
        fmt.space_after = Pt(int(node.get("after")) / 20)
        p.alignment = int(node.get("align"))
        for child in node:
            if child.tag == "page":
                p.add_run().add_break(WD_BREAK.PAGE)
                continue
            run = p.add_run(child.text)
            for key in ["bold", "italic", "underline"]:
                setattr(run, key, child.get(key) == "true")
            if child.get("font"):
                run.font.name = child.get("font")
            if int(child.get("size")) > 0:
                run.font.size = Pt(int(child.get("size")) / 2)
    dest = Path(directory) / "prose.docx"
    doc.save(dest)
    return dest, source.attrib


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
                raise ValueError("Expected a legacy Word binary")
        with TemporaryDirectory() as temp:
            normalized, attrs = normalize(path, temp)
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
    doc = Document(path)
    saved_toc = cached_contents(doc)
    check_children(doc.element.body, "p sectPr tbl")
    meta = Metadata(
        title=title or doc.core_properties.title or None,
        author=author or doc.core_properties.author or None,
        language=language,
        publisher=publisher,
        isbn=isbn,
    )
    sections, styles, toc, warnings = [], {}, [], []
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
        for kind in ["footnote", "endnote"]:
            name = f"word/{kind}s.xml"
            if name in z.namelist():
                for entry in parse_xml(z.read(name)):
                    if entry.get(qn("w:type"), "normal") == "normal":
                        notes[kind + entry.get(qn("w:id"))] = entry

    def asset(data, ref, alt):
        if len(data) > 50_000_000:
            raise ValueError("Image too large")
        with Image.open(BytesIO(data)) as img:
            suffix = {"JPEG": "jpg", "PNG": "png", "GIF": "gif"}.get(img.format)
            if not suffix or img.width * img.height > 40_000_000:
                raise ValueError("Unsupported image format or dimensions")
            img.verify()
            key = sha256(data).hexdigest() + "." + suffix
            files[key] = data
            a = Asset(
                id="img" + str(len(assets) + 1),
                key=key,
                mediaType=Image.MIME[img.format],
                width=img.width,
                height=img.height,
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
            if text or len(drawings) != 1 or p._p.xpath(".//wp:anchor") or role:
                raise ValueError(f"Review positioned or mixed drawing at {ref}")
            blips = p._p.xpath(".//a:blip")
            if len(blips) != 1:
                raise ValueError("Review drawing")
            data = doc.part.related_parts[blips[0].get(qn("r:embed"))].blob
            alt = p._p.xpath(".//wp:docPr/@descr")
            if not alt:
                warnings.append(
                    {
                        "code": "missing_alt",
                        "sourceRef": ref,
                        "message": "Review image alternative text",
                    }
                )
            return Block(
                id=ident,
                sourceRef=ref,
                type="image",
                assetId=asset(data, ref, alt[0] if alt else None),
            )
        match = re.fullmatch(r"Heading ([1-6])", style_name, re.IGNORECASE)
        level = int(match[1]) if match and text and not role else None
        if (
            not level
            and not role
            and p._p not in saved_toc
            and len(text) < 100
            and CHAPTER.fullmatch(text)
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
                rel = child.get(qn("r:id"))
                if rel:
                    link = p.part.rels[rel].target_ref
                else:
                    bookmark = child.get(qn("w:anchor"))
                elements = child.xpath("./w:r")
            else:
                elements = [child]
            for element in elements:
                check_children(
                    element,
                    "rPr t br cr tab lastRenderedPageBreak footnoteReference footnoteRef endnoteReference endnoteRef",
                )
                if element.xpath('./w:br[@w:type="page" or @w:type="column"]'):
                    raise ValueError(f"Review explicit page or column break at {ref}")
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
                    if any(
                        first(fonts, k) for k in ("hidden", "strike", "double_strike")
                    ):
                        raise ValueError(f"Review hidden or struck text at {ref}")
                    marks = [
                        name
                        for key, name in (
                            ("bold", "bold"),
                            ("italic", "italic"),
                            ("underline", "underline"),
                            ("superscript", "superscript"),
                            ("subscript", "subscript"),
                            ("small_caps", "smallCaps"),
                        )
                        if first(fonts, key)
                    ]
                    mark_cache[run_key] = marks
                marks = mark_cache[run_key]
                direct = None
                if r.font.size or r.font.name:
                    direct = f"r{index}_{len(runs)}"
                    styles[direct] = Style(
                        sourceName=r.style.name,
                        fontFamily=r.font.name,
                        sizePt=r.font.size.pt if r.font.size else None,
                    )
                for note in element.xpath("./w:footnoteReference|./w:endnoteReference"):
                    key = ET.QName(note).localname.removesuffix("Reference") + note.get(
                        qn("w:id")
                    )
                    if key not in notes or key in pending:
                        raise ValueError("Review missing or duplicate note")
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

    unresolved = []
    stack = []
    numbered = (
        doc.part.numbering_part.element
        if doc.element.body.xpath(".//w:numPr")
        else None
    )
    for i, (obj, position) in enumerate(positioned(doc, layout, ancestry, first), 1):
        ordered = None
        if isinstance(obj, Table):
            rows = []
            for row in obj.rows:
                cells = []
                for tc in row._tr.tc_lst:
                    check_children(tc, "tcPr p")
                    if tc.xpath("./w:tcPr/w:vMerge"):
                        raise ValueError("Review vertically merged table")
                    cells.append(
                        Cell(
                            blocks=[
                                paragraph(Paragraph(p, doc), "paragraph")
                                for p in tc.p_lst
                            ],
                            colSpan=tc.grid_span,
                            header=bool(row._tr.xpath("./w:trPr/w:tblHeader")),
                        )
                    )
                rows.append(cells)
            if not any(
                r.text
                for row in rows
                for cell in row
                for b in cell.blocks
                for r in b.runs
            ):
                raise ValueError("Review empty tbl")
            block = Block(
                id=f"table{i}",
                type="table",
                rows=rows,
                sourceRef=f"word/document.xml#tbl{i}",
            )
        else:
            block = paragraph(obj)
            position.contentsEntry = obj._p in saved_toc
            if styles[f"s{index}"].sourceName.startswith(
                ("List Bullet", "List Number")
            ):
                ordered = styles[f"s{index}"].sourceName.startswith("List Number")
            num = obj._p.xpath("./w:pPr/w:numPr")
            if num:
                if num[0].xpath('./w:ilvl[@w:val!="0"]'):
                    raise ValueError("Review nested numbering")
                numid = int(num[0].xpath("./w:numId/@w:val")[0])
                if numid:
                    abstract = int(
                        numbered.xpath(
                            f'./w:num[@w:numId="{numid}"]/w:abstractNumId/@w:val'
                        )[0]
                    )
                    fmts = numbered.xpath(
                        f'./w:abstractNum[@w:abstractNumId="{abstract}"]/w:lvl[@w:ilvl="0"]/w:numFmt/@w:val'
                    )
                    if not fmts or fmts[0] not in ("bullet", "decimal"):
                        raise ValueError("Review unsupported list format")
                    ordered = fmts[0] == "decimal"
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
        if ordered is not None:
            if dest and dest[-1].type == "list" and dest[-1].ordered == ordered:
                dest[-1].items.append([block])
            else:
                dest.append(
                    Block(
                        id=f"list{i}",
                        wordPosition=position,
                        sourceRef=block.sourceRef,
                        type="list",
                        items=[[block]],
                        ordered=ordered,
                    )
                )
        else:
            dest.append(block)
    if set(notes) != set(pending):
        raise ValueError("Review orphan notes")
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
            raise ValueError("Empty note")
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
    for run, anchor in unresolved:
        if anchor not in anchors:
            raise ValueError("Review broken bookmark")
        run.target = anchors[anchor]
    if not sections:
        raise ValueError("No manuscript text")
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
        raise ValueError("No manuscript text")
    return book
