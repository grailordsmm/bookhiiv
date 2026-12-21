"""Local structured IDML reflow. Never resolve links outside the archive."""

import re
import stat
from hashlib import sha256
from io import BytesIO
from math import isfinite
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image

from .model import (
    Asset,
    Block,
    Book,
    Bounds,
    Metadata,
    Node,
    Page,
    Run,
    Section,
    Source,
    Style,
    WarningItem,
)

PKG = "{http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging}"
MIME = b"application/vnd.adobe.indesign-idml-package"
INDD_MESSAGE = "Native INDD worker unavailable. Export IDML or EPUB from InDesign."


def package(z):
    names = set()
    if len(z.filelist) > 2000 or sum(i.file_size for i in z.filelist) > 100_000_000:
        raise ValueError("IDML expansion limit")
    roots = {}
    parser = ET.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, remove_comments=True
    )
    for i in z.filelist:
        name = i.filename
        if (
            i.flag_bits & 1
            or stat.S_ISLNK(i.external_attr >> 16)
            or name.casefold() in names
            or name.startswith("/")
            or "\\" in name
            or ":" in name
            or any(x in ("", ".", "..") for x in name.removesuffix("/").split("/"))
            or i.file_size > 200 * max(1, i.compress_size)
            or i.compress_type not in (0, 8)
        ):
            raise ValueError("Unsafe IDML member")
        names.add(name.casefold())
        if name.endswith(".xml"):
            root = ET.fromstring(z.read(i), parser)
            if root.getroottree().docinfo.doctype:
                raise ValueError("IDML doctype prohibited")
            roots[name] = root
        elif not (
            i.is_dir()
            or name in ("mimetype", "META-INF/metadata.xml")
            or (
                name.startswith("Links/")
                and PurePosixPath(name).suffix.lower()
                in (".png", ".jpg", ".jpeg", ".gif")
            )
        ):
            raise ValueError("Unsupported IDML resource")
    if z.read("mimetype") != MIME or roots["designmap.xml"].tag != "Document":
        raise ValueError("Invalid IDML package")
    return roots


def parts(roots, kind):
    seen = set()
    for ref in roots["designmap.xml"].findall(PKG + kind):
        path = ref.attrib["src"]
        if path in seen or path not in roots or roots[path].tag != PKG + kind:
            raise ValueError("Invalid IDML " + kind + " reference")
        seen.add(path)
        yield roots[path]
    if seen != {p for p, r in roots.items() if r.tag == PKG + kind}:
        raise ValueError("Unreferenced IDML " + kind)


def translation(item):
    a, b, c, d, x, y = map(float, item.get("ItemTransform", "1 0 0 1 0 0").split())
    if (a, b, c, d) != (1, 0, 0, 1) or not all(map(isfinite, (x, y))):
        raise ValueError("Review transformed IDML layout")
    return x, y


def frame_bounds(item, page, origin):
    x, y = translation(item)
    points = [
        tuple(map(float, p.attrib["Anchor"].split()))
        for p in item.findall(
            "./Properties/PathGeometry/GeometryPathType/PathPointArray/PathPointType"
        )
    ]
    if len(points) != 4 or any(
        len(p) != 2 or not all(map(isfinite, p)) for p in points
    ):
        raise ValueError("Review IDML frame geometry")
    xs, ys = zip(*points)
    if len(set(points)) != 4 or len(set(xs)) != 2 or len(set(ys)) != 2:
        raise ValueError("Review nonrectangular frame")
    box = Bounds(
        page=page.number,
        xPt=min(xs) + x - origin[0],
        yPt=min(ys) + y - origin[1],
        widthPt=max(xs) - min(xs),
        heightPt=max(ys) - min(ys),
    )
    if (
        min(box.xPt, box.yPt) < -0.01
        or box.xPt + box.widthPt > page.widthPt + 0.01
        or box.yPt + box.heightPt > page.heightPt + 0.01
    ):
        raise ValueError("Review off-page frame")
    return box


def layout(roots, stories):
    pages, frames, order = [], {}, []
    for wrapper in parts(roots, "Spread"):
        (spread,) = wrapper.findall("Spread")
        if len(spread.findall("Page")) != 1:
            raise ValueError("Review multi-page IDML spread")
        page = spread.find("Page")
        if spread.xpath(
            ".//TextFrame//*[self::Image or self::TextFrame or self::Story]"
        ) or spread.xpath(
            ".//Group|.//Polygon|.//Oval|.//GraphicLine|.//PDF|.//EPS|.//TextPath"
        ):
            raise ValueError("Review unsupported spread content")
        occupied = []
        top, left, bottom, right = map(float, page.attrib["GeometricBounds"].split())
        dx, dy = translation(page)
        pages.append(
            Page(number=len(pages) + 1, widthPt=right - left, heightPt=bottom - top)
        )
        for item in spread:
            if item.tag in (
                "Page",
                "Properties",
                "FlattenerPreference",
                "SpreadPreference",
                "Guide",
            ):
                continue
            if (
                item.tag not in ("TextFrame", "Rectangle")
                or item.get("Visible") == "false"
                or item.get("Nonprinting") == "true"
            ):
                raise ValueError("Review unsupported spread item")
            key = item.attrib["Self"]
            if key in frames:
                raise ValueError("Duplicate IDML frame")
            box = frame_bounds(item, pages[-1], (left + dx, top + dy))
            for other in occupied:
                if max(box.xPt, other.xPt) < min(
                    box.xPt + box.widthPt, other.xPt + other.widthPt
                ) and max(box.yPt, other.yPt) < min(
                    box.yPt + box.heightPt, other.yPt + other.heightPt
                ):
                    raise ValueError("Ambiguous overlapping IDML frames")
            occupied.append(box)
            frames[key] = (item, box)
            if item.tag == "Rectangle" or item.get("PreviousTextFrame", "n") == "n":
                order.append((box.page, box.yPt, box.xPt, key))
    visited = set()
    threads = {}
    for _, _, _, key in sorted(order):
        item, box = frames[key]
        if item.tag == "Rectangle":
            visited.add(key)
            continue
        story = item.attrib["ParentStory"]
        if story not in stories or story in threads:
            raise ValueError("Review IDML story ownership")
        chain = threads[story] = []
        previous = "n"
        while key != "n":
            if key in visited or key not in frames:
                raise ValueError("Broken IDML thread")
            item, box = frames[key]
            if (
                item.tag != "TextFrame"
                or item.get("ParentStory") != story
                or item.get("PreviousTextFrame", "n") != previous
            ):
                raise ValueError("Inconsistent IDML thread")
            visited.add(key)
            chain.append(dict(frame=key, **box.model_dump()))
            previous, key = key, item.get("NextTextFrame", "n")
    if visited != frames.keys() or stories.keys() != threads.keys():
        raise ValueError("Cycle or unplaced IDML story")
    return pages, threads, [frames[row[-1]] for row in sorted(order)]


def picture(z, item, files, assets):
    if len(item.findall("Image")) != 1 or len(item.findall("Image/Link")) != 1:
        raise ValueError("Review missing or unsupported IDML image link")
    (image,) = item.findall("Image")
    (link,) = image.findall("Link")
    path = unquote(link.attrib["LinkResourceURI"])
    if not re.fullmatch(r"Links/[^/\\:?#]+", path) or path not in z.namelist():
        raise ValueError(
            "Missing or external IDML image. Package the original under Links/ or export EPUB."
        )
    data = z.read(path)
    try:
        decoded = Image.open(BytesIO(data), formats=["PNG", "JPEG", "GIF"])
    except Image.DecompressionBombError as exc:
        raise ValueError("Oversized IDML image") from exc
    with decoded as img:
        if img.width * img.height > 40_000_000 or getattr(img, "is_animated", False):
            raise ValueError("Unsupported IDML image")
        img.load()
        key = (
            sha256(data).hexdigest()
            + "."
            + {"JPEG": "jpg", "PNG": "png", "GIF": "gif"}[img.format]
        )
        files[key] = data
        assets.append(
            Asset(
                id=f"img{len(assets) + 1}",
                sourceRef=path,
                key=key,
                mediaType=Image.MIME[img.format],
                width=img.width,
                height=img.height,
                alt=image.get("CustomAltText")
                or item.findtext("ObjectExportOption/Properties/CustomAltText"),
            )
        )
    return assets[-1].id


def content(story, definitions, styles, fonts):
    def apply(node, kind, base):
        ref = node.get("Applied" + kind + "Style")
        props = base.copy()
        chain = {}
        while ref and ref not in (
            "CharacterStyle/$ID/[No character style]",
            "ParagraphStyle/$ID/[No paragraph style]",
            "$ID/[No paragraph style]",
            "$ID/[No character style]",
            "n",
        ):
            if ref in chain or len(chain) >= 64:
                raise ValueError("Review cyclic or deep IDML style inheritance")
            if ref not in definitions or definitions[ref].tag != kind + "Style":
                raise ValueError("Missing IDML style")
            definition = definitions[ref]
            chain[ref] = definition
            ref = definition.findtext("Properties/BasedOn") or definition.get("BasedOn")
        for key, definition in reversed(chain.items()):
            props.update(definition.attrib)
            props["Name"] = definition.get("Name", key.split("/")[-1])
            font = definition.findtext("Properties/AppliedFont")
            if font:
                props["font"] = font
        props.update(node.attrib)
        font = node.findtext("Properties/AppliedFont") or props.get("font")
        if font:
            props["font"] = font
            fonts.add(font)
        return props

    def style(props):
        value = Style(
            sourceName=props.get("Name", ""),
            fontFamily=props.get("font"),
            sizePt=float(props["PointSize"]) if "PointSize" in props else None,
            alignment={
                "CenterAlign": "center",
                "LeftAlign": "left",
                "RightAlign": "right",
                "FullyJustified": "justify",
            }.get(props.get("Justification")),
        )
        if len(styles) > 2000:
            raise ValueError("Too many IDML styles")
        if value not in styles:
            styles.append(value)
        return "style" + str(styles.index(value) + 1)

    if story.xpath(
        ".//Table|.//Footnote|.//Note|.//TextFrame|.//Image|.//Change|.//HiddenText|.//XmlStory//Content"
    ):
        raise ValueError("Review complex IDML story")
    runs = []
    for para in story:
        if para.tag in (
            "StoryPreference",
            "InCopyExportOption",
            "Properties",
            "XmlStory",
        ):
            continue
        if para.tag != "ParagraphStyleRange":
            raise ValueError("Review unsupported IDML story element")
        props = apply(para, "Paragraph", {})
        heading = re.fullmatch(
            r"heading\s*([1-6])", props.get("Name", ""), re.IGNORECASE
        )
        level = int(heading[1]) if heading else None
        kind = "heading" if level else "paragraph"
        paragraph_style = style(props)
        for span in para:
            if span.tag == "Properties":
                continue
            if span.tag != "CharacterStyleRange":
                raise ValueError("Review unsupported IDML paragraph element")
            char = apply(span, "Character", props)
            marks = [
                m for m in ("bold", "italic") if m in char.get("FontStyle", "").lower()
            ]
            if char.get("Underline") == "true":
                marks.append("underline")
            if char.get("Position") in ("Superscript", "Subscript"):
                marks.append(char["Position"].lower())
            if char.get("Capitalization") == "SmallCaps":
                marks.append("smallCaps")
            for part in span:
                if part.tag == "Properties":
                    continue
                if part.tag == "Br":
                    yield kind, level, paragraph_style, runs
                    runs = []
                elif part.tag == "Content" and not len(part):
                    if part.text:
                        runs.append(Run(text=part.text, marks=marks, style=style(char)))
                else:
                    raise ValueError("Review unsupported IDML inline content")
        if runs:
            yield kind, level, paragraph_style, runs
            runs = []


def extract_idml(path, *, language, title, author, publisher=None, isbn=None):
    path = Path(path)
    if path.suffix.lower() == ".indd":
        raise ValueError(INDD_MESSAGE)
    if path.suffix.lower() != ".idml" or path.stat().st_size > 50_000_000:
        raise ValueError("Expected IDML up to 50 MB")
    payload = path.read_bytes()
    if not payload.startswith(b"PK\x03\x04"):
        raise ValueError("Expected an IDML ZIP package. " + INDD_MESSAGE)
    styles, assets, files, fonts, sections, toc = [], [], {}, set(), [], []
    with ZipFile(BytesIO(payload)) as z:
        from .packages import inspect_package

        inspect_package(z)
        try:
            roots = package(z)
        except KeyError as exc:
            raise ValueError("Incomplete IDML package") from exc
        design = roots["designmap.xml"]
        if any(
            layer.get("Visible") == "false" for layer in design.findall("Layer")
        ) or any(node.tag in ("Hyperlink", "CrossReferenceSource") for node in design):
            raise ValueError("Review hidden layers or hyperlinks")
        for root in roots.values():
            if root.tag not in (PKG + "Story", PKG + "Spread") and root.xpath(
                ".//Content|.//TextFrame|.//Image"
            ):
                raise ValueError("Review additional IDML content")
        for wrapper in parts(roots, "MasterSpread"):
            if wrapper.xpath(".//TextFrame|.//Image|.//Rectangle"):
                raise ValueError("Review IDML master content")
        definitions = {}
        for wrapper in parts(roots, "Styles"):
            for obj in wrapper.xpath(".//ParagraphStyle|.//CharacterStyle"):
                key = obj.attrib["Self"]
                if key in definitions:
                    raise ValueError("Duplicate IDML style")
                definitions[key] = obj
        missing_fonts = set()
        for wrapper in parts(roots, "Fonts"):
            for font in wrapper.iter("Font"):
                if font.get("Status", "Installed") != "Installed":
                    missing_fonts.add(
                        font.get("FontFamily") or font.get("Name") or "Unknown font"
                    )
        stories = {}
        for wrapper in parts(roots, "Story"):
            (story,) = wrapper.findall("Story")
            key = story.attrib["Self"]
            if key in stories:
                raise ValueError("Duplicate IDML story")
            stories[key] = story
        pages, threads, items = layout(roots, stories)
        if sum(1 for r in roots.values() for _ in r.iter("Image")) != sum(
            item.tag == "Rectangle" for item, _ in items
        ):
            raise ValueError("Review unsupported IDML image placement")
        blocks = []
        for item, box in items:
            ref = item.attrib["Self"]
            if item.tag == "Rectangle":
                asset = picture(z, item, files, assets)
                blocks.append(
                    Block(
                        id=f"b{len(blocks) + 1}",
                        sourceRef=ref,
                        type="image",
                        bounds=box,
                        assetId=asset,
                    )
                )
                continue
            key = item.attrib["ParentStory"]
            for n, (kind, level, style, runs) in enumerate(
                content(stories[key], definitions, styles, fonts), 1
            ):
                blocks.append(
                    Block(
                        id=f"b{len(blocks) + 1}",
                        sourceRef=f"{key}/p{n}",
                        type=kind,
                        level=level,
                        style=style,
                        runs=runs,
                    )
                )
    if not any(b.runs for b in blocks):
        raise ValueError("No structured IDML text")
    for b in blocks:
        if not sections or b.level == 1:
            label = "".join(r.text for r in b.runs).strip() if b.level == 1 else title
            sections.append(
                Section(
                    id=f"sec{len(sections) + 1}",
                    sourceRef=b.sourceRef,
                    role="chapter" if b.level else "front",
                    blocks=[],
                )
            )
            toc.append(Node(target=b.id, label=label))
        sections[-1].blocks.append(b)
    warnings = [
        WarningItem(
            code="font-missing" if font in missing_fonts else "font-unverified",
            sourceRef="Resources/Fonts.xml",
            message=(
                f"{font} reported unavailable. Review font substitution."
                if font in missing_fonts
                else f"{font} is not embedded. Verify reader fallback."
            ),
        )
        for font in sorted(fonts | missing_fonts)
    ]
    warnings.extend(
        WarningItem(
            code="missing-alt",
            sourceRef=a.sourceRef,
            message="Supply image alternative text.",
        )
        for a in assets
        if not a.alt
    )
    book = Book(
        source=Source(
            id="src" + sha256(payload).hexdigest()[:16], format="idml", pages=pages
        ),
        metadata=Metadata(
            title=title,
            author=author,
            language=language,
            publisher=publisher,
            isbn=isbn,
        ),
        sections=sections,
        toc=toc,
        styles={f"style{i}": s for i, s in enumerate(styles, 1)},
        assets=assets,
        warnings=warnings,
    )
    book._files = files
    return book, {
        "threads": threads,
        "pages": [p.model_dump() for p in pages],
        "readingOrder": [item.attrib["Self"] for item, _ in items],
        "review": "Check story order and image placement. Reflow uses whole stories and uncropped originals.",
    }
