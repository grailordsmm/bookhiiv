"""Recover usable PDF font faces for local EPUB embedding."""

import re
from collections import defaultdict
from hashlib import sha256
from io import BytesIO

from fontTools.agl import toUnicode
from fontTools.cffLib import CFFFontSet
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from PIL import ImageFont

from ..model import FontFace


def family_name(name):
    base = name.split("+")[-1].split("-")[0].lstrip("/")
    return {
        "ACaslonPro": "Adobe Caslon Pro",
        "CenturySchoolbook": "Century Schoolbook",
    }.get(base, base)


def required_faces(book):
    needs = defaultdict(set)
    for b in book.blocks():
        style = book.styles.get(b.style)
        if (
            not style
            or not style.fontFamily
            or style.sourceName in {"imprint", "revision"}
        ):
            continue
        for r in b.runs:
            if not r.text:
                continue
            label = bool(r.style and r.style.startswith("section-label"))
            family = (
                book.styles[r.style].fontFamily if label else None
            ) or style.fontFamily
            weight = 700 if "bold" in r.marks else 400
            if not label and style.sourceName in {"section-title", "part-title"}:
                weight = 700
            if style.sourceName in {"author-name", "subtitle"}:
                weight = (
                    300 if family == "Oswald" else 700 if "bold" in r.marks else 400
                )
            text = (
                r.text.upper()
                if not label and style.sourceName in {"subtitle", "part-title"}
                else r.text
            )
            needs[family, weight, "italic" in r.marks].update(
                c for c in text if not c.isspace()
            )
    return needs


class SkipFont(ValueError):
    pass


def permissions(value):
    # Unknown, conflicting, preview-only, bitmap-only and no-subsetting
    # permissions are not eligible for this editable subset pipeline.
    if value not in (0, 8):
        raise SkipFont("embedding permission unavailable or restricted")


def wrap_cff(data, face):
    """Keep original Type 2 charstrings, private dictionary and subroutines."""
    cff = CFFFontSet()
    cff.decompile(BytesIO(data), None)
    top = cff[0]
    flags = re.fullmatch(
        r"\s*/FSType\s+([0-9]+)\s+def\s*", getattr(top, "PostScript", "")
    )
    fs_type = int(flags[1]) if flags else None
    permissions(fs_type)
    if (
        len(cff) != 1
        or hasattr(top, "ROS")
        or len(top.charset) > 4096
        or list(top.FontMatrix) != [0.001, 0, 0, 0.001, 0, 0]
    ):
        raise SkipFont("unsupported CFF encoding")
    family, weight, italic = face
    cmap = {}
    metrics = {}
    for glyph in top.charset:
        char = toUnicode(glyph)
        pen = BoundsPen(None)
        cs = top.CharStrings[glyph]
        cs.draw(pen)
        metrics[glyph] = (round(cs.width), round(pen.bounds[0]) if pen.bounds else 0)
        if len(char) == 1 and (pen.bounds or char == " "):
            if ord(char) in cmap:
                raise SkipFont("ambiguous Unicode mapping")
            cmap[ord(char)] = glyph
    builder = FontBuilder(1000, isTTF=False)
    font = builder.font
    font.sfntVersion = "OTTO"
    font.recalcBBoxes = False
    font.setGlyphOrder(top.charset)
    font["maxp"].numGlyphs = len(top.charset)
    font["CFF "] = DefaultTable("CFF ")
    font["CFF "].data = data
    bold = weight >= 700
    font["head"].macStyle = int(bold) + 2 * int(italic)
    bbox = list(map(round, top.FontBBox))
    head = font["head"]
    head.xMin, head.yMin, head.xMax, head.yMax = bbox
    builder.setupCharacterMap(cmap)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(
        ascent=800,
        descent=-200,
        advanceWidthMax=max(w for w, _ in metrics.values()),
        xMaxExtent=bbox[2],
        minLeftSideBearing=bbox[0],
    )
    style = (
        ("Bold Italic" if italic else "Bold")
        if bold
        else ("Italic" if italic else "Regular")
    )
    builder.setupNameTable(
        {
            "familyName": family,
            "styleName": style,
            "fullName": family + " " + style,
            "psName": cff.fontNames[0],
            "copyright": getattr(top, "Notice", ""),
        }
    )
    builder.setupOS2(
        fsType=fs_type,
        usWeightClass=weight,
        fsSelection=(32 if bold else 0)
        + (1 if italic else 0)
        + (64 if not bold and not italic else 0),
        sTypoAscender=800,
        sTypoDescender=-200,
        usWinAscent=max(800, bbox[3]),
        usWinDescent=max(200, -bbox[1]),
    )
    builder.setupPost(italicAngle=top.ItalicAngle)
    out = BytesIO()
    builder.save(out)
    return out.getvalue()


def recover(stream, face, chars):
    data = stream.get_data()
    if len(data) > 4_000_000:
        raise SkipFont("font exceeds size limit")
    if stream.get("/Subtype") == "/Type1C":
        data = wrap_cff(data, face)
    font = TTFont(BytesIO(data), recalcTimestamp=False)
    permissions(font["OS/2"].fsType if "OS/2" in font else None)
    cmap = font.getBestCmap() or {}
    if "glyf" in font:
        glyf = font["glyf"]
        cmap = {c: g for c, g in cmap.items() if c == 32 or glyf[g].numberOfContours}
        # PDF subsets can retain cmap entries for empty glyph slots.
        builder = FontBuilder(font=font)
        builder.setupCharacterMap(cmap)
        out = BytesIO()
        font.save(out)
        data = out.getvalue()
        ext = "ttf"
    elif "CFF " in font:
        ext = "otf"
    else:
        raise SkipFont("unsupported outline format")
    missing = [c for c in chars if ord(c) not in cmap]
    if missing:
        raise SkipFont(f"incomplete glyph coverage ({len(missing)} missing)")
    ImageFont.truetype(BytesIO(data), size=16)
    return data, ext


def collect_fonts(book, reader):
    needs = required_faces(book)
    found = {}
    skipped = {}
    seen = set()
    budget = 12_000_000
    for page in reader.pages:
        resources = page.get("/Resources")
        fonts = resources.get_object().get("/Font") if resources else None
        if not fonts:
            continue
        for ref in fonts.get_object().values():
            obj = ref.get_object()
            if obj.get("/DescendantFonts"):
                obj = obj["/DescendantFonts"][0].get_object()
            name = str(obj.get("/BaseFont", ""))
            weight = (
                700
                if re.search("bold|black", name, re.IGNORECASE)
                else 300
                if "Light" in name
                else 400
            )
            face = (
                family_name(name),
                weight,
                bool(re.search("italic|oblique", name, re.IGNORECASE)),
            )
            if (
                not re.fullmatch(r"[\w -]+", face[0])
                or face not in needs
                or face in found
                or name in seen
                or len(seen) >= 64
            ):
                continue
            seen.add(name)
            descriptor = obj.get("/FontDescriptor")
            if not descriptor:
                continue
            desc = descriptor.get_object()
            file = desc.get("/FontFile2") or desc.get("/FontFile3")
            if not file:
                continue
            try:
                stream = file.get_object()
                if stream.get("/Subtype") not in (None, "/OpenType", "/Type1C"):
                    skipped.setdefault(face, "unsupported font encoding")
                    continue
                data, ext = recover(stream, face, needs[face])
                if len(data) > budget:
                    raise SkipFont("font budget exceeded")
            except SkipFont as exc:
                skipped[face] = str(exc)
                continue
            # Optional fonts must not discard an otherwise recoverable manuscript.
            except Exception:  # noqa: BLE001 - font decoders raise format-specific errors
                skipped[face] = "unreadable font data"
                continue
            key = sha256(data).hexdigest() + "." + ext
            book._files[key] = data
            budget -= len(data)
            found[face] = key
    for face in sorted(needs):
        family, weight, italic = face
        book.fonts.append(
            FontFace(
                family=family,
                weight=weight,
                italic=italic,
                key=found.get(face),
                reason=None
                if face in found
                else skipped.get(face, "no matching embedded face"),
            )
        )
