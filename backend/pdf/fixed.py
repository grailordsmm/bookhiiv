"""Pre-paginated EPUB 3. Each PDF page is a separate lossless raster resource."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as ET

from ..epub import (
    EP,
    NS,
    accessibility,
    document,
    package_parts,
    page,
    write_container,
)
from ..quality import qualify
from ..reasons import Refusal
from .source import open_pdf, png, render


@dataclass(frozen=True)
class Frame:
    key: str
    width: int
    height: int
    digest: str
    kind: str = "png"


LIMIT = 48_000_000
# Resolution and JPEG quality, best first. None keeps the pages lossless.
STEPS = ((144, None), (144, 88), (108, 85), (96, 78))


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
                or img.get("src") != f"images/{frame.key}.{frame.kind}"
                or img.get("width") != str(frame.width)
                or img.get("height") != str(frame.height)
            ):
                raise ValueError("Page geometry mismatch")
            if sha256(z.read("EPUB/" + img.get("src"))).hexdigest() != frame.digest:
                raise ValueError("Page raster mismatch")


def build_fixed(pdf, meta, dest, *, dpi=144, quality=None):
    if dpi not in (96, 108, 144):
        raise ValueError("Unsupported fixed PDF resolution")
    package, spine, item = package_parts(meta)
    md = package.find("metadata")
    ET.SubElement(md, "meta", property="rendition:layout").text = "pre-paginated"
    ET.SubElement(md, "meta", property="rendition:spread").text = "none"
    accessibility(
        md,
        modes=["visual"],
        sufficient="visual",
        features=["none"],
        hazard="none",
        summary="Every page is a picture of the printed page. The text cannot be resized, searched or read aloud.",
    )
    nav, body = page(meta.title, meta.language)
    ol = ET.SubElement(
        ET.SubElement(body, NS + "nav", attrib={f"{{{EP}}}type": "toc"}), NS + "ol"
    )
    frames = []
    total = 0
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as z:
        write_container(z)
        z.writestr(
            "EPUB/style.css",
            "html,\nbody {\n  margin: 0;\n  padding: 0;\n}\n\nimg {\n  display: block;\n  width: 100%;\n  height: auto;\n}\n",
        )
        for i in range(len(pdf)):
            key = f"page-{i + 1}"
            image = render(pdf, i, dpi / 72)
            data, kind = png(image), "png"
            if quality:
                compact = BytesIO()
                image.convert("RGB").save(compact, "JPEG", quality=quality)
                if len(compact.getvalue()) < len(data):
                    data, kind = compact.getvalue(), "jpg"
            w, h = image.size
            total += len(data)
            # Stop early once the remaining pages clearly cannot fit.
            if total > LIMIT or i >= 4 and total / (i + 1) * len(pdf) > 1.5 * LIMIT:
                raise Refusal(
                    "fixed_too_large",
                    "Fixed-layout images exceed the EPUB size budget. Try a lower --fixed-dpi.",
                )
            frames.append(Frame(key, w, h, sha256(data).hexdigest(), kind))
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
                src=f"images/{key}.{kind}",
                alt=label,
                width=str(w),
                height=str(h),
            )
            item(key, key + ".xhtml")
            item(
                f"image-{i + 1}",
                f"images/{key}.{kind}",
                "image/png" if kind == "png" else "image/jpeg",
            )
            ET.SubElement(spine, "itemref", idref=key)
            ET.SubElement(
                ET.SubElement(ol, NS + "li"), NS + "a", href=key + ".xhtml"
            ).text = label
            z.writestr(f"EPUB/images/{key}.{kind}", data)
            z.writestr("EPUB/" + key + ".xhtml", document(doc))
        z.writestr("EPUB/nav.xhtml", document(nav))
        z.writestr("EPUB/content.opf", document(package, ""))
    return frames


def fixed(path, output, *, auto=True, stage=None, dpi=None, **kwargs):
    """Use the best quality that fits, or exactly the resolution asked for."""
    with (
        open_pdf(path, **kwargs) as (pdf, _, source, meta),
        TemporaryDirectory(dir=Path(output).parent) as folder,
    ):
        dest = Path(folder) / "fixed.epub"
        steps = [(dpi, None)] if dpi else STEPS
        for scale, quality in steps:
            try:
                frames = build_fixed(pdf, meta, dest, dpi=scale, quality=quality)
                break
            except Refusal as exc:
                if exc.code != "fixed_too_large" or (scale, quality) == steps[-1]:
                    raise
                dest.unlink()
        warnings = ["Each page is a picture, so the text can’t be searched or resized."]
        if (scale, quality) != steps[0]:
            warnings.append(
                "The page pictures were compressed so that the EPUB stays under 50 MB. Zoom in on the preview to check fine print."
            )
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
            "dpi": scale,
            "ocrPages": [],
            "imageQuality": quality,
            "warnings": warnings,
        }
