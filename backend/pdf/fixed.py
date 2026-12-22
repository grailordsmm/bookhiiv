"""Pre-paginated EPUB 3. Each PDF page is a separate lossless raster resource."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as ET

from ..epub import EP, NS, package_parts, page, write_container
from ..quality import qualify
from .source import open_pdf, png, render


@dataclass(frozen=True)
class Frame:
    key: str
    width: int
    height: int
    digest: str


def verify_fixed(path, frames):
    with ZipFile(path) as z:
        opf = ET.fromstring(z.read("EPUB/content.opf"))
        if opf.findtext('.//{*}meta[@property="rendition:layout"]') != "pre-paginated":
            raise ValueError("Missing fixed layout declaration")
        if [e.get("idref") for e in opf.findall(".//{*}itemref")] != [
            f.key for f in frames
        ]:
            raise ValueError("Fixed page order mismatch")
        nav = ET.fromstring(z.read("EPUB/nav.xhtml"))
        if [e.get("href") for e in nav.iter(NS + "a")] != [
            f.key + ".xhtml" for f in frames
        ]:
            raise ValueError("Fixed navigation mismatch")
        for frame in frames:
            doc = ET.fromstring(z.read(f"EPUB/{frame.key}.xhtml"))
            viewport = doc.find('.//{*}meta[@name="viewport"]')
            img = doc.find(".//{*}img")
            if (
                viewport is None
                or viewport.get("content")
                != f"width={frame.width}, height={frame.height}"
                or img is None
                or img.get("src") != frame.key + ".png"
                or img.get("width") != str(frame.width)
                or img.get("height") != str(frame.height)
            ):
                raise ValueError("Page geometry mismatch")
            if sha256(z.read("EPUB/" + img.get("src"))).hexdigest() != frame.digest:
                raise ValueError("Page raster mismatch")


def build_fixed(pdf, meta, dest, *, dpi=144):
    if dpi not in (96, 108, 144):
        raise ValueError("Unsupported fixed PDF resolution")
    package, spine, item = package_parts(meta)
    md = package.find("metadata")
    ET.SubElement(md, "meta", property="rendition:layout").text = "pre-paginated"
    ET.SubElement(md, "meta", property="rendition:spread").text = "none"
    nav, body = page(meta.title, meta.language)
    ol = ET.SubElement(
        ET.SubElement(body, NS + "nav", attrib={f"{{{EP}}}type": "toc"}), NS + "ol"
    )
    frames = []
    total = 0
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as z:
        write_container(z)
        z.writestr(
            "EPUB/book.css",
            "html,body{margin:0;padding:0} img{display:block;width:100%;height:auto}",
        )
        for i in range(len(pdf)):
            key = f"page{i + 1}"
            image = render(pdf, i, dpi / 72)
            data = png(image)
            w, h = image.size
            total += len(data)
            if total > 48_000_000:
                raise ValueError(
                    "Fixed-layout images exceed the EPUB size budget. Try a lower --fixed-dpi."
                )
            frames.append(Frame(key, w, h, sha256(data).hexdigest()))
            label = f"Page {i + 1}"
            doc, body = page(label, meta.language)
            ET.SubElement(
                doc.find(NS + "head"),
                NS + "meta",
                name="viewport",
                content=f"width={w}, height={h}",
            )
            ET.SubElement(
                body,
                NS + "img",
                src=key + ".png",
                alt=label,
                width=str(w),
                height=str(h),
            )
            item(key, key + ".xhtml")
            item("img" + key, key + ".png", "image/png")
            ET.SubElement(spine, "itemref", idref=key)
            ET.SubElement(
                ET.SubElement(ol, NS + "li"), NS + "a", href=key + ".xhtml"
            ).text = label
            z.writestr("EPUB/" + key + ".png", data)
            z.writestr("EPUB/" + key + ".xhtml", ET.tostring(doc, encoding="utf-8"))
        z.writestr("EPUB/nav.xhtml", ET.tostring(nav, encoding="utf-8"))
        z.writestr("EPUB/content.opf", ET.tostring(package, encoding="utf-8"))
    return frames


def fixed(path, output, *, auto=True, stage=None, dpi=144, **kwargs):
    with (
        open_pdf(path, **kwargs) as (pdf, _, source, meta),
        TemporaryDirectory(dir=Path(output).parent) as folder,
    ):
        dest = Path(folder) / "fixed.epub"
        frames = build_fixed(pdf, meta, dest, dpi=dpi)
        result = qualify(
            dest,
            output,
            auto=auto,
            stage=stage,
            verify=lambda p: verify_fixed(p, frames),
        )
        result["gates"].update(
            content="Page raster hashes and sequence compared",
            formatting="Page dimensions, navigation and viewport checked",
        )
        return {
            **result,
            "sourceFormat": "pdf",
            "sourceId": source.id,
            "layout": "fixed",
            "pdfEngine": "docling-parse",
            "pages": len(frames),
            "dpi": dpi,
            "ocrPages": [],
            "warnings": [
                "Image-based pages lack searchable text and text reflow. Review accessibility before publication."
            ],
        }
