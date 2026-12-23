"""Word layout evidence. A region is delimited by author breaks, not a physical folio."""

import re
from collections import Counter
from copy import deepcopy

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml import etree as ET

from .model import WordPosition, WordSection

PAGE = re.compile(r"^\s*(?:PAGE|NUMPAGES|SECTIONPAGES)\b", re.IGNORECASE)


def section_settings(doc):
    result = []
    for section in doc.sections:
        props = section._sectPr

        def val(name, attr="val", props=props):
            item = props.find(qn("w:" + name))
            if item is not None:
                return item.get(qn("w:" + attr))
            return None

        restart = val("pgNumType", "start")
        result.append(
            WordSection(
                start=val("type") or "nextPage",
                numbering=val("pgNumType", "fmt"),
                restart=int(restart) if restart else None,
                firstPageDifferent=bool(section.different_first_page_header_footer),
                vertical=val("vAlign"),
            )
        )
    return result or [WordSection(start="nextPage")]


def inspect_margins(package, layout, warnings):
    """Count separate print stories. Never import their cached page numbers as prose."""
    for name in package.namelist():
        if not re.fullmatch(r"word/(?:header|footer)\d*\.xml", name):
            continue
        root = ET.fromstring(
            package.read(name), ET.XMLParser(resolve_entities=False, no_network=True)
        )
        instructions = []
        complex_part = False
        for el in root.iter(ET.Element):
            tag = ET.QName(el).localname
            if tag in {
                "drawing",
                "object",
                "pict",
                "txbxContent",
                "altChunk",
                "tbl",
                "ins",
                "del",
            }:
                complex_part = True
            if tag == "instrText":
                instructions.append(el.text or "")
            if tag == "fldSimple":
                instructions.append(el.get(qn("w:instr"), ""))
        layout.pageFields += sum(bool(PAGE.match(s)) for s in instructions)
        if (
            not complex_part
            and not instructions
            and not any((n.text or "").strip() for n in root.iter(qn("w:t")))
        ):
            continue
        if name.startswith("word/header"):
            layout.headers += 1
        else:
            layout.footers += 1
    if layout.headers or layout.footers:
        warnings.append(
            {
                "code": "print_margins",
                "sourceRef": "word/document.xml",
                "message": "Print headers and footers are excluded from reflow. Check that they contain no book content.",
            }
        )


def segments(p):
    """Split manual breaks, retaining the paragraph and run properties on both sides."""
    if not p._p.xpath('.//w:br[@w:type="page"]'):
        yield p
        return
    if p._p.xpath('./w:pPr/w:numPr|.//w:hyperlink//w:br[@w:type="page"]'):
        raise ValueError("Review a page break inside a list or link")

    def fresh():
        node = OxmlElement("w:p")
        if p._p.pPr is not None:
            node.append(deepcopy(p._p.pPr))
        return node

    node = fresh()
    for child in p._p:
        if child.tag == qn("w:pPr"):
            continue
        if child.tag != qn("w:r"):
            node.append(deepcopy(child))
            continue
        run = None
        for item in child:
            if item.tag == qn("w:rPr"):
                continue
            if item.tag == qn("w:br") and item.get(qn("w:type")) == "page":
                yield Paragraph(node, p._parent)
                node = fresh()
                run = None
                continue
            if run is None:
                run = OxmlElement("w:r")
                if child.rPr is not None:
                    run.append(deepcopy(child.rPr))
                node.append(run)
            run.append(deepcopy(item))
    yield Paragraph(node, p._parent)


def positioned(doc, layout, ancestry, first):
    section = region = 1
    blanks = 0
    boundary = None
    rendered = False
    seen = False
    inherited_breaks = {}
    for ordinal, obj in enumerate(doc.iter_inner_content(), 1):
        para = isinstance(obj, Paragraph)
        end = para and bool(obj._p.xpath("./w:pPr/w:sectPr"))
        if para:
            before = obj.paragraph_format.page_break_before
            if before is None:
                key = obj._p.style
                if key not in inherited_breaks:
                    inherited_breaks[key] = first(
                        (s.paragraph_format for s in ancestry(obj.style)),
                        "page_break_before",
                    )
                before = inherited_breaks[key]
            if before:
                boundary = boundary or "before"
                layout.breakBefore += 1
        for part, segment in enumerate(segments(obj) if para else [obj]):
            if part:
                layout.manualBreaks += 1
                boundary = "manual"
            empty = False
            if para:
                el = segment._p
                hints = el.xpath(".//w:lastRenderedPageBreak")
                layout.renderedBreaks += len(hints)
                if hints:
                    for node in el.iter():
                        if node.tag == qn("w:lastRenderedPageBreak"):
                            rendered = True
                            break
                        if node.tag == qn("w:t") and node.text:
                            break
                empty = not el.xpath(
                    "./*[not(self::w:pPr or self::w:r)]|./w:r/*[not(self::w:rPr or self::w:lastRenderedPageBreak)]"
                )
                if empty and (part or end or hints or segment is not obj):
                    continue
            if boundary and not empty and seen:
                region += 1
            pos = WordPosition(
                paragraph=ordinal,
                section=section,
                region=region,
                boundary=boundary if not empty and seen else None,
                renderedBefore=rendered,
                blanksBefore=blanks,
            )
            yield segment, pos
            if empty:
                blanks += 1
            else:
                seen = True
                blanks = 0
                boundary = None
                rendered = False
        if end:
            section += 1
            if section > len(layout.sections):
                layout.sections.append(WordSection(start="nextPage"))
            if layout.sections[section - 1].start not in ("continuous", "nextColumn"):
                boundary = boundary or "section"


def typography(book):
    """Weight type by the number of characters, so headings do not dominate."""
    stats = {
        key: Counter()
        for key in (
            "fontFamily",
            "sizePt",
            "alignment",
            "indentPt",
            "beforePt",
            "afterPt",
            "lineHeight",
            "words",
        )
    }
    for section in book.sections:
        for b in section.blocks:
            if b.type != "paragraph" or not b.style:
                continue
            base = book.styles[b.style]
            words = 0
            for r in b.runs:
                if not r.text:
                    continue
                words += len(r.text.split())
                for key in ("fontFamily", "sizePt"):
                    v = getattr(book.styles.get(r.style, base), key) or getattr(
                        base, key
                    )
                    if v is not None:
                        stats[key][v] += len(r.text)
            if words:
                stats["words"][words] += 1
                for key in (
                    "alignment",
                    "indentPt",
                    "beforePt",
                    "afterPt",
                    "lineHeight",
                ):
                    value = getattr(base, key)
                    if value is not None:
                        stats[key][value] += 1
    return {k: c.most_common(1)[0][0] for k, c in stats.items() if c}


def cached_contents(doc):
    """Expose saved TOC results without evaluating fields or following external links."""
    body = doc.element.body
    for control in body.xpath("./w:sdt"):
        content = control.find(qn("w:sdtContent"))
        if content is None or not any(
            re.match(r"^\s*TOC\b", n.text or "", re.IGNORECASE)
            for n in content.iter(qn("w:instrText"))
        ):
            continue
        for child in list(content):
            control.addprevious(child)
        body.remove(control)
    rows = set()
    stack = []
    for p in body.xpath("./w:p"):
        for simple in p.xpath("./w:fldSimple"):
            if re.match(r"^\s*TOC\b", simple.get(qn("w:instr"), ""), re.IGNORECASE):
                if not simple.xpath(".//w:t"):
                    raise ValueError("Review empty Word contents field")
                for item in list(simple):
                    simple.addprevious(item)
                p.remove(simple)
                rows.add(p)
        for item in p.xpath(".//w:fldChar|.//w:instrText|.//w:t"):
            if item.tag == qn("w:t"):
                if stack and item.text:
                    if not all(f["result"] for f in stack):
                        raise ValueError("Review Word field outside saved result")
                    rows.add(p)
                    stack[0]["text"] = True
                continue
            kind = item.get(qn("w:fldCharType"))
            if kind == "begin":
                stack.append({"code": "", "result": False, "text": False})
            elif not stack:
                raise ValueError("Review unmatched Word field")
            elif item.tag == qn("w:instrText") and not stack[-1]["result"]:
                stack[-1]["code"] += item.text or ""
            elif kind == "separate" and not stack[-1]["result"]:
                code = stack[-1]["code"].strip().upper().split()
                allowed = {"TOC"} if len(stack) == 1 else {"PAGEREF", "HYPERLINK"}
                if not code or code[0] not in allowed:
                    raise ValueError("Review unsupported Word field")
                stack[-1]["result"] = True
            elif kind == "end" and stack[-1]["result"]:
                if len(stack) == 1 and not stack[0]["text"]:
                    raise ValueError("Review empty Word contents field")
                stack.pop()
            else:
                raise ValueError("Review unsupported Word field")
            item.getparent().remove(item)
    if stack:
        raise ValueError("Review unfinished Word contents field")
    return rows
