"""Reduce rich Word markup to plain paragraphs, runs, links, pictures and tables.

Works on a private in-memory copy. Author text stays in order. Every dropped or
moved object leaves a warning, so nothing disappears silently.
"""

import re
from copy import deepcopy
from urllib.parse import quote, urlsplit

from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from lxml import etree as ET

from .reasons import Refusal

MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
VML = "{urn:schemas-microsoft-com:vml}"
BLIP = qn("a:blip")
EMBED = qn("r:embed")

NOTICES = {
    "changed_comments": "Comments were left out. The commented text is still in the book.",
    "changed_revisions": "Tracked changes were accepted. Inserted text was kept and deleted text was left out.",
    "changed_picture_position": "Pictures placed beside or inside a paragraph now sit before or after it.",
    "changed_text_box": "Text boxes became ordinary paragraphs. Check that they read in the right place.",
    "changed_doc_text_box": "Text from text boxes was moved to the end of the book. Check where it belongs.",
    "changed_shape": "A drawing, chart or shape couldn’t be converted and was left out.",
    "changed_linked_picture": "A picture stored outside the file was left out. Insert it into the document to include it.",
    "changed_picture_format": "A picture in a format eBooks can’t show was left out. Replace it with a JPG or PNG to include it.",
    "changed_equation": "Equations were converted to plain text. Check them in the preview.",
    "changed_field": "An automatic Word field had no saved text and was left out.",
    "changed_link": "A link that can’t work in an eBook was removed. Its text is still in the book.",
    "changed_hidden_text": "Hidden text was left out.",
    "changed_symbol": "A symbol from a special font couldn’t be matched and shows as □.",
    "changed_table": "A table inside another table became ordinary text in its cell.",
    "changed_empty_table": "An empty table was left out.",
    "changed_note": "A footnote or endnote had no matching reference and was left out.",
    "changed_note_object": "A picture or table layout inside a note was left out. Its text was kept.",
    "changed_list": "Some list numbering was simplified. Check the lists in the preview.",
    "changed_break": "A page or column break inside a list, link or column layout was removed.",
    "changed_object": "An embedded object couldn’t be converted and was left out.",
}


def w(name):
    return qn("w:" + name)


UNWRAP = {w(n) for n in ("ins", "moveTo", "smartTag", "customXml", "sdt", "dir", "bdo")}
DELETED = {w(n) for n in ("del", "moveFrom")}
MARKUP = {
    w(n)
    for n in (
        "proofErr",
        "permStart",
        "permEnd",
        "moveFromRangeStart",
        "moveFromRangeEnd",
        "moveToRangeStart",
        "moveToRangeEnd",
        "customXmlInsRangeStart",
        "customXmlInsRangeEnd",
        "customXmlDelRangeStart",
        "customXmlDelRangeEnd",
        "customXmlMoveFromRangeStart",
        "customXmlMoveFromRangeEnd",
        "customXmlMoveToRangeStart",
        "customXmlMoveToRangeEnd",
        "smartTagPr",
        "customXmlPr",
        "sdtPr",
        "sdtEndPr",
        "fldData",
    )
}
COMMENTS = {w(n) for n in ("commentRangeStart", "commentRangeEnd", "commentReference")}
PROPERTIES = {w(n) for n in ("rPr", "pPr", "trPr", "tcPr", "tblPr", "sectPr", "numPr")}
# Fields that mark a place and never print anything themselves.
INVISIBLE = {"XE", "TC", "TA", "RD", "SET", "ASK", "PRIVATE", "BOOKMARK", "ADDIN"}

# Private-use codes for the bullets, ticks and arrows Word inserts most often.
WINGDINGS = {
    0x4A: "☺", 0x6C: "●", 0x6E: "■", 0x6F: "□", 0x71: "❑", 0x75: "◆", 0x76: "❖",
    0x9F: "•", 0xA7: "▪", 0xA8: "◻", 0xD8: "➢", 0xDF: "←", 0xE0: "→", 0xE1: "↑",
    0xE2: "↓", 0xE8: "➔", 0xF0: "⇨", 0xFB: "✗", 0xFC: "✓", 0xFD: "☒", 0xFE: "☑",
}  # fmt: skip
SYMBOL = {
    **dict(
        zip(
            range(0x61, 0x7B),
            "αβχδεφγηιϕκλμνοπθρστυϖωξψζ",
            strict=True,
        )
    ),
    0x44: "Δ", 0x46: "Φ", 0x47: "Γ", 0x4C: "Λ", 0x50: "Π", 0x51: "Θ", 0x53: "Σ",
    0x57: "Ω", 0x58: "Ξ", 0x59: "Ψ", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←",
    0xAD: "↑", 0xAE: "→", 0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB3: "≥", 0xB4: "×",
    0xB6: "∂", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBB: "≈", 0xBC: "…", 0xD6: "√",
    0xE5: "∑", 0xF2: "∫",
}  # fmt: skip


def remove(el):
    """Drop an element. Word stores no text between elements."""
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def unwrap(el, children=None):
    parent = el.getparent()
    if parent is None:
        return
    for child in list(el if children is None else children):
        el.addprevious(child)
    parent.remove(el)


def text_run(value, like=None):
    run = OxmlElement("w:r")
    if like is not None and like.find(w("rPr")) is not None:
        run.append(deepcopy(like.find(w("rPr"))))
    node = OxmlElement("w:t")
    node.text = value
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    run.append(node)
    return run


def clean_url(value):
    """Return a usable web or mail address, or None."""
    value = "".join((value or "").split("\n")).strip()
    if value.lower().startswith("www."):
        value = "http://" + value
    value = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", value)
    value = quote(value, safe="%/:=&?~#+!$,;'@()*-._")
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() in ("http", "https"):
            return value if parts.hostname and value.count("#") < 2 else None
        if parts.scheme.lower() == "mailto":
            return value if "@" in parts.path else None
    except ValueError:
        pass
    return None


def linear(node):
    """Spell an equation out on one line, keeping every visible character."""
    if not isinstance(node.tag, str):
        return ""
    tag = ET.QName(node).localname
    if tag == "t":
        return node.text or ""
    if tag.endswith("Pr"):
        return ""

    def part(name):
        child = node.find(MATH + name)
        return "".join(linear(c) for c in child) if child is not None else ""

    def group(value):
        return value if len(value) < 2 or value.isalnum() else f"({value})"

    if tag == "f":
        return group(part("num")) + "/" + group(part("den"))
    if tag == "sSup":
        return part("e") + "^" + group(part("sup"))
    if tag == "sSub":
        return part("e") + "_" + group(part("sub"))
    if tag == "sSubSup":
        return part("e") + "_" + group(part("sub")) + "^" + group(part("sup"))
    if tag == "rad":
        degree = part("deg")
        return (f"{degree}" if degree else "") + "√" + group(part("e"))
    if tag == "nary":
        char = node.find(f"{MATH}naryPr/{MATH}chr")
        sign = char.get(MATH + "val") if char is not None else "∫"
        low, high = part("sub"), part("sup")
        return (
            (sign or "∫")
            + ("_" + group(low) if low else "")
            + ("^" + group(high) if high else "")
            + " "
            + part("e")
        )
    if tag == "d":
        props = node.find(MATH + "dPr")

        def edge(name, default):
            found = props.find(MATH + name) if props is not None else None
            return found.get(MATH + "val", "") if found is not None else default

        inner = [
            "".join(linear(c) for c in child) for child in node.findall(MATH + "e")
        ]
        return edge("begChr", "(") + ", ".join(inner) + edge("endChr", ")")
    if tag == "mr":
        return ", ".join(
            "".join(linear(c) for c in child) for child in node.findall(MATH + "e")
        )
    if tag == "m":
        return "[" + "; ".join(linear(row) for row in node.findall(MATH + "mr")) + "]"
    return "".join(linear(child) for child in node)


class Simplifier:
    def __init__(self, part, ref, warn):
        self.part = part
        self.ref = ref
        self.seen = set()
        self._warn = warn

    def warn(self, code):
        # One notice per kind and story. The preview shows the actual places.
        if code not in self.seen:
            self.seen.add(code)
            self._warn(code, self.ref, NOTICES[code])

    def run(self, root):
        self.alternatives(root)
        self.revisions(root)
        self.wrappers(root)
        self.equations(root)
        self.fields(root)
        self.characters(root)
        self.links(root)
        self.objects(root)
        self.containers(root)

    # Markup layers

    def alternatives(self, root):
        for alt in list(root.iter(MC + "AlternateContent")):
            if alt.getparent() is None:
                continue
            options = [c for c in alt if c.tag in (MC + "Choice", MC + "Fallback")]

            def useful(option):
                return any(
                    n.tag in (BLIP, w("txbxContent"), VML + "imagedata", w("t"))
                    for n in option.iter()
                )

            chosen = next((o for o in options if useful(o)), None)
            if chosen is None:
                chosen = options[0] if options else []
            unwrap(alt, list(chosen))

    def revisions(self, root):
        for tag in DELETED | {w("ins"), w("moveTo")}:
            if next(root.iter(tag), None) is not None:
                self.warn("changed_revisions")
        for row in list(root.iter(w("tr"))):
            if row.find(f"{w('trPr')}/{w('del')}") is not None:
                remove(row)
        for table in list(root.iter(w("tbl"))):
            if table.find(w("tr")) is None:
                remove(table)
        joined = []
        for p in root.iter(w("p")):
            mark = p.find(f"{w('pPr')}/{w('rPr')}")
            if mark is not None and any(c.tag in DELETED for c in mark):
                joined.append(p)
        for tag in DELETED | {w("ins"), w("moveTo")}:
            for el in list(root.iter(tag)):
                if el.getparent() is not None and (
                    tag in DELETED or el.getparent().tag in PROPERTIES
                ):
                    remove(el)
        # A deleted paragraph mark joins the paragraph to the one after it.
        for p in joined:
            following = p.getnext()
            if following is None or following.tag != w("p"):
                continue
            if p.find(f"{w('pPr')}/{w('sectPr')}") is not None:
                continue
            place = 1 if following.find(w("pPr")) is not None else 0
            for child in [c for c in p if c.tag != w("pPr")]:
                following.insert(place, child)
                place += 1
            remove(p)

    def wrappers(self, root):
        for tag in COMMENTS:
            for el in list(root.iter(tag)):
                self.warn("changed_comments")
                remove(el)
        for el in list(root.iter(*MARKUP)):
            remove(el)
        for tag in UNWRAP:
            # Innermost first keeps nested controls in order.
            for el in reversed(list(root.iter(tag))):
                content = el.find(w("sdtContent")) if tag == w("sdt") else el
                unwrap(el, [] if content is None else list(content))

    def equations(self, root):
        for tag in (MATH + "oMathPara", MATH + "oMath"):
            for el in list(root.iter(tag)):
                if el.getparent() is None:
                    continue
                self.warn("changed_equation")
                value = "".join(linear(c) for c in el).strip()
                if value:
                    el.addprevious(text_run(value))
                remove(el)

    # Automatic fields

    def fields(self, root):
        for run in list(root.iter(w("r"))):
            children = [c for c in run if c.tag != w("rPr")]
            if len(children) > 1 and any(
                c.tag in (w("fldChar"), w("instrText")) for c in children
            ):
                props = run.find(w("rPr"))
                for child in children:
                    single = OxmlElement("w:r")
                    if props is not None:
                        single.append(deepcopy(props))
                    single.append(child)
                    run.addprevious(single)
                remove(run)
        stack, done, stray = [], [], []
        for el in root.iter(w("fldChar"), w("instrText"), w("t"), w("drawing")):
            if el.tag == w("fldChar"):
                kind = el.get(w("fldCharType"))
                if kind == "begin":
                    stack.append(
                        {
                            "begin": el,
                            "code": "",
                            "marks": [el],
                            "sep": None,
                            "end": None,
                            "text": False,
                            "parent": stack[-1] if stack else None,
                        }
                    )
                elif not stack:
                    stray.append(el)
                elif kind == "separate":
                    stack[-1]["sep"] = el
                    stack[-1]["marks"].append(el)
                else:
                    field = stack.pop()
                    field["end"] = el
                    field["marks"].append(el)
                    done.append(field)
            elif el.tag == w("instrText"):
                if stack and stack[-1]["sep"] is None:
                    stack[-1]["code"] += el.text or ""
                    stack[-1]["marks"].append(el)
                else:
                    stray.append(el)
            else:
                for field in stack:
                    field["text"] |= field["sep"] is not None and bool(
                        el.tag != w("t") or el.text
                    )
        for el in stray + [m for field in stack for m in field["marks"]]:
            remove(el)

        def kind(field):
            words = field["code"].upper().split()
            return words[0] if words else ""

        def contents(field):
            paragraph = field["begin"].getparent().getparent()
            return (
                kind(field) == "TOC"
                and field["parent"] is None
                and field["text"]
                and paragraph is not None
                and paragraph.getparent() is root
            )

        def keep(field):
            if contents(field):
                return True
            parent = field["parent"]
            return (
                parent is not None
                and parent["parent"] is None
                and field["sep"] is not None
                and kind(field) in ("PAGEREF", "HYPERLINK")
                and parent["end"] is not None
                and contents(parent)
            )

        kept = [keep(f) for f in done]
        for field, saved in zip(done, kept, strict=True):
            if saved:
                continue
            if kind(field) == "HYPERLINK":
                self.field_link(field)
            elif not field["text"] and kind(field) not in INVISIBLE:
                self.warn("changed_field")
            for mark in field["marks"]:
                holder = mark.getparent()
                remove(mark)
                if holder is not None and all(c.tag == w("rPr") for c in holder):
                    remove(holder)
        for el in list(root.iter(w("fldSimple"))):
            code = el.get(w("instr"), "")
            words = code.upper().split()
            if words and words[0] == "TOC" and el.getparent().getparent() is root:
                if next(el.iter(w("t")), None) is not None:
                    continue
                self.warn("changed_field")
            if words and words[0] == "HYPERLINK":
                link = self.link_for(code)
                for child in list(el):
                    link.append(child)
                el.addprevious(link)
                remove(el)
            else:
                unwrap(el)

    def link_for(self, code):
        link = OxmlElement("w:hyperlink")
        anchor = re.search(r'\\l\s+(?:"([^"]*)"|(\S+))', code, re.IGNORECASE)
        rest = re.sub(r'\\[lotmn](?:\s+"[^"]*")?', "", code, flags=re.IGNORECASE)
        target = re.search(
            r'HYPERLINK\s+(?:"([^"]*)"|([^\s\\"]+))', rest, re.IGNORECASE
        )
        address = (target[1] or target[2] or "") if target else ""
        mark = (anchor[1] or anchor[2] or "") if anchor else ""
        if address:
            link.set("href", address + ("#" + mark if mark else ""))
        elif mark:
            link.set(w("anchor"), mark)
        return link

    def field_link(self, field):
        first, last = field["sep"], field["end"]
        if first is None:
            return
        first, last = first.getparent(), last.getparent()
        if first.getparent() is not last.getparent():
            self.warn("changed_link")
            return
        link = self.link_for(field["code"])
        node = first.getnext()
        while node is not None and node is not last:
            following = node.getnext()
            link.append(node)
            node = following
        last.addprevious(link)

    # Characters and links

    def characters(self, root):
        for tag, value in (("noBreakHyphen", "\u2011"), ("softHyphen", "\u00ad")):
            for el in list(root.iter(w(tag))):
                node = OxmlElement("w:t")
                node.text = value
                el.addprevious(node)
                remove(el)
        for el in list(root.iter(w("sym"))):
            font = (el.get(w("font")) or "").lower()
            try:
                code = int(el.get(w("char"), ""), 16)
            except ValueError:
                code = 0
            low = code - 0xF000 if 0xF000 <= code <= 0xF0FF else code
            if font == "symbol":
                value = SYMBOL.get(low) or (chr(low) if 0x20 <= low < 0x40 else None)
            elif font.startswith("wingdings") or font == "webdings":
                value = WINGDINGS.get(low) if font == "wingdings" else None
            else:
                value = chr(low) if 0x20 <= low < 0xD800 else None
            if value is None:
                self.warn("changed_symbol")
                value = "□"
            node = OxmlElement("w:t")
            node.text = value
            el.addprevious(node)
            remove(el)
        for el in list(root.iter(w("ptab"))):
            el.addprevious(OxmlElement("w:tab"))
            remove(el)
        for el in list(root.iter(w("ruby"))):
            base, note = (
                "".join(t.text or "" for t in part.iter(w("t")))
                if (part := el.find(w(name))) is not None
                else ""
                for name in ("rubyBase", "rt")
            )
            node = OxmlElement("w:t")
            node.text = base + (f" ({note})" if note else "")
            el.addprevious(node)
            remove(el)
        for tag in ("annotationRef", "separator", "continuationSeparator", "pgNum"):
            for el in list(root.iter(w(tag))):
                remove(el)
        for el in list(root.iter(w("br"))):
            kind = el.get(w("type"))
            run = el.getparent()
            holder = run.getparent()
            p = next(el.iterancestors(w("p")), None)
            inside = (
                holder.tag == w("hyperlink")
                or p is None
                or p.find(f"{w('pPr')}/{w('numPr')}") is not None
                or p.getparent().tag == w("tc")
            )
            if kind == "column" or (kind == "page" and inside):
                self.warn("changed_break")
                texts = list(p.iter(w("t"), w("br"))) if p is not None else []
                place = texts.index(el) if el in texts else 0
                between = any(t.text for t in texts[:place]) and any(
                    t.text for t in texts[place + 1 :]
                )
                if between:
                    el.attrib.pop(w("type"))
                else:
                    remove(el)
            elif kind == "textWrapping":
                el.attrib.pop(w("type"))

    def links(self, root):
        for link in list(root.iter(w("hyperlink"))):
            if any(a.tag == w("hyperlink") for a in link.iterancestors()):
                unwrap(link)
        for link in root.iter(w("hyperlink")):
            href = link.get("href")
            rel = link.attrib.pop(qn("r:id"), None)
            if rel:
                try:
                    href = self.part.rels[rel].target_ref
                except KeyError:
                    href = "missing:"
                if link.get(w("anchor")) and "#" not in href:
                    href += "#" + quote(link.get(w("anchor")))
            if href:
                link.attrib.pop(w("anchor"), None)
                address = clean_url(href)
                if address:
                    link.set("href", address)
                else:
                    link.attrib.pop("href", None)
                    self.warn("changed_link")
            for child in list(link):
                if child.tag != w("r"):
                    link.addprevious(child)

    # Pictures, text boxes and drawings

    def picture(self, rel, alt):
        node = parse_xml(
            '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><wp:inline><wp:docPr id="1" name="Picture"/><a:graphic><a:graphicData uri="picture"><a:blip/></a:graphicData></a:graphic></wp:inline></w:drawing>'
        )
        next(node.iter(BLIP)).set(EMBED, rel)
        if alt:
            next(node.iter(qn("wp:docPr"))).set("descr", alt)
        run = OxmlElement("w:r")
        run.append(node)
        return run

    def objects(self, root):
        kinds = (w("drawing"), w("pict"), w("object"))
        in_note = root.tag in (w("footnote"), w("endnote"))
        queue = [p for p in root.iter(w("p")) if next(p.iter(*kinds), None) is not None]
        while queue:
            p = queue.pop(0)
            if p.getparent() is None:
                continue
            found = [
                el
                for el in p.iter(*kinds)
                if not any(a.tag in kinds for a in el.iterancestors())
            ]
            if not found:
                continue
            before, after = [], []
            order = list(p.iter())
            position = {id(el): i for i, el in enumerate(order)}
            texts = [
                position[id(t)]
                for t in p.iter(w("t"))
                if (t.text or "").strip()
                and not any(a.tag in kinds for a in t.iterancestors())
            ]
            style = p.find(f"{w('pPr')}/{w('pStyle')}")
            fixed = (
                p.find(f"{w('pPr')}/{w('pageBreakBefore')}") is not None
                or p.find(f"{w('pPr')}/{w('numPr')}") is not None
                or any(b.get(w("type")) == "page" for b in p.iter(w("br")))
                or (style is not None and "heading" in style.get(w("val"), "").lower())
            )
            for el in found:
                pictures, boxes = self.parts(el)
                leading = texts and position[id(el)] < texts[0] and not fixed
                (before if leading else after).extend(pictures)
                for box in boxes:
                    after.extend(box)
                    queue.extend(
                        q
                        for block in box
                        for q in block.iter(w("p"))
                        if next(q.iter(*kinds), None) is not None
                    )
                run = el.getparent()
                remove(el)
                if run.tag == w("r") and all(c.tag == w("rPr") for c in run):
                    remove(run)
            pictures = [b for b in before + after if b.tag == w("r")]
            if in_note and pictures:
                self.warn("changed_note_object")
                before = []
                after = [b for b in after if b.tag != w("r")]
            elif texts and pictures:
                self.warn("changed_picture_position")
            elif pictures and after[0].tag == w("r"):
                # A paragraph holding only pictures keeps its own place and breaks.
                p.append(after.pop(0))
            for block in before:
                p.addprevious(self.block(block))
            anchor = p
            for block in after:
                block = self.block(block)
                anchor.addnext(block)
                anchor = block

    def block(self, item):
        if item.tag != w("r"):
            return item
        p = OxmlElement("w:p")
        p.append(item)
        return p

    def parts(self, el):
        """Return canonical picture runs and lists of text box blocks."""
        pictures, boxes = [], []
        outer = [
            box
            for box in el.iter(w("txbxContent"))
            if not any(a.tag == w("txbxContent") for a in box.iterancestors())
        ]
        for box in outer:
            blocks = [b for b in box if b.tag in (w("p"), w("tbl"))]
            for block in blocks:
                box.remove(block)
            if any((t.text or "").strip() for b in blocks for t in b.iter(w("t"))):
                self.warn("changed_text_box")
            if any(
                n.tag in (w("t"), BLIP, VML + "imagedata")
                for b in blocks
                for n in b.iter()
            ):
                boxes.append(blocks)
        props = next(el.iter(qn("wp:docPr")), None)
        alt = props.get("descr") if props is not None else None
        linked = False
        for node in el.iter(BLIP, VML + "imagedata"):
            if node.tag == BLIP:
                rel = node.get(EMBED)
                linked |= not rel and bool(node.get(qn("r:link")))
            else:
                rel = node.get(qn("r:id"))
                alt = alt or node.getparent().get("alt")
            if rel and rel in self.part.rels and not self.part.rels[rel].is_external:
                pictures.append(self.picture(rel, alt))
            elif rel:
                linked = True
        if linked:
            self.warn("changed_linked_picture")
        elif not pictures and not boxes:
            self.warn("changed_object" if el.tag == w("object") else "changed_shape")
        return pictures, boxes

    # Block structure

    def containers(self, root):
        if next(root.iter(w("altChunk"), w("subDoc")), None) is not None:
            raise Refusal("word_embedded_document", "Word altChunk or subdocument")
        for mark in list(root.iter(w("bookmarkStart"))):
            if mark.getparent().tag == w("p"):
                continue
            holder, target = mark, None
            while target is None and holder is not root and holder is not None:
                target = next(
                    (
                        p
                        for near in holder.itersiblings()
                        for p in near.iter(w("p"))
                    ),
                    None,
                )
                holder = holder.getparent()
            if target is None:
                target = next(iter(list(root.iter(w("p")))[-1:]), None)
            if target is not None:
                has_props = target.find(w("pPr")) is not None
                target.insert(1 if has_props else 0, mark)
            else:
                remove(mark)
        for mark in list(root.iter(w("bookmarkEnd"))):
            remove(mark)
        for cell in list(root.iter(w("tc"))):
            for table in list(cell.iter(w("tbl"))):
                if table.getparent() is None:
                    continue
                self.warn("changed_table")
                paragraphs = [
                    p
                    for p in table.iter(w("p"))
                    if any((t.text or "").strip() for t in p.iter(w("t")))
                    or next(p.iter(w("drawing")), None) is not None
                ]
                unwrap(table, paragraphs)
            if cell.find(w("p")) is None:
                cell.append(OxmlElement("w:p"))
        if root.tag in (w("footnote"), w("endnote")):
            for table in list(root.iter(w("tbl"))):
                if table.getparent() is not None:
                    self.warn("changed_note_object")
                    unwrap(table, list(table.iter(w("p"))))
        allowed = {
            w("p"): {w("pPr"), w("r"), w("hyperlink"), w("bookmarkStart")},
            w("tc"): {w("tcPr"), w("p")},
            w("r"): {
                w(n)
                for n in [
                    "rPr",
                    "t",
                    "br",
                    "cr",
                    "tab",
                    "lastRenderedPageBreak",
                    "footnoteReference",
                    "footnoteRef",
                    "endnoteReference",
                    "endnoteRef",
                    "drawing",
                    "fldChar",
                    "instrText",
                ]
            },
            root.tag: {w("p"), w("tbl"), w("sectPr")},
        }
        for tag, tags in allowed.items():
            for parent in [root] if tag == root.tag else list(root.iter(tag)):
                for child in list(parent):
                    if child.tag in tags or (
                        child.tag == w("fldSimple") and tag == w("p")
                    ):
                        continue
                    if any((t.text or "").strip() for t in child.iter(w("t"))):
                        raise Refusal(
                            "word_structure",
                            f"Review unsupported Word element {ET.QName(child).localname}",
                        )
                    if isinstance(child.tag, str):
                        self.warn("changed_object")
                    remove(child)
