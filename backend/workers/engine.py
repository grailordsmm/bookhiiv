"""One isolated conversion attempt. The supervisor alone may publish its files."""

import json
import os
import sys
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from zipfile import BadZipFile

from lxml import etree as ET
from PIL import Image

from .. import epub, quality


def digest(data):
    return sha256(data).hexdigest()


from ..model import Asset, Book, Metadata

TEMPLATES = list(epub.MODES[:3])
TEMPLATE = "apply_template"
KEEP = "preserve_formatting"
FIXED = "preserve_layout"


def send(state):
    print(state, flush=True)


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf8")


def preview(path, generated_css=""):
    data, opf, _ = quality.archive(path)
    package = quality.xml(data[opf])
    files = {
        i.attrib["id"]: quality.resolve(opf, i.attrib["href"])
        for i in package.findall("{*}manifest/{*}item")
    }
    allowed = {
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "strong",
        "b",
        "i",
        "em",
        "u",
        "sup",
        "sub",
        "ol",
        "ul",
        "li",
        "div",
        "section",
        "aside",
        "blockquote",
        "table",
        "tr",
        "th",
        "td",
        "span",
        "br",
        "figure",
        "figcaption",
    }

    def render(node, base):
        if not isinstance(node.tag, str):
            return ""
        tag = ET.QName(node).localname
        if tag in (
            "script",
            "style",
            "iframe",
            "object",
            "svg",
            "form",
            "audio",
            "video",
        ):
            return ""
        if tag == "img":
            raw = data.get(quality.resolve(base, node.get("src", "")), b"")
            mime = (
                "png"
                if raw.startswith(b"\x89PNG\r\n\x1a\n")
                else "jpeg"
                if raw.startswith(b"\xff\xd8")
                else "gif"
                if raw.startswith(b"GIF8")
                else None
            )
            if not mime:
                raise ValueError("Unsupported preview image")
            return f'<img alt="{escape(node.get("alt", ""))}" src="data:image/{mime};base64,{b64encode(raw).decode()}">'
        inner = escape(node.text or "") + "".join(
            render(c, base) + escape(c.tail or "") for c in node
        )
        if tag not in allowed:
            return inner
        return f'<{tag} class="{escape(node.get("class", ""))}">{inner}</{tag}>'

    lang = escape(package.findtext("{*}metadata/{*}language") or "en")
    html = [
        '<!doctype html><html lang="'
        + lang
        + '"><meta charset="utf-8"><title>Book preview</title><style>body{max-width:42em;margin:auto;padding:1em;overflow-wrap:anywhere}img{max-width:100%}p{white-space:pre-wrap}'
        + generated_css
        + "</style><body>"
    ]
    for item in package.findall("{*}spine/{*}itemref"):
        name = files[item.attrib["idref"]]
        body = quality.xml(data[name]).find("{*}body")
        if body is None:
            raise ValueError("Unsupported preview")
        label = quality.xml(data[name]).findtext("{*}head/{*}title") or ""
        html.append(
            f'<section data-spine="{escape(label)}">'
            + render(body, name)
            + "</section>"
        )
    return "".join(html) + "</body></html>"


def analyze(src, work):
    fmt = src.suffix[1:]
    send("extracting")
    warnings = []
    book = None
    info = {
        "format": fmt,
        "ai": "disabled",
        "reviewItems": [],
        "cover": False,
        "toc": "auto",
        "templates": [],
    }
    if fmt == "epub":
        data, opf, version = quality.archive(src)
        root = quality.xml(data[opf])
        fixed = bool(
            root.xpath('//*[@property="rendition:layout" and text()="pre-paginated"]')
        )
        meta = root.find("{*}metadata")
        info.update(
            version=version,
            metadata={
                key: meta.findtext("{*}" + field)
                for key, field in [
                    ("title", "title"),
                    ("author", "creator"),
                    ("language", "language"),
                    ("publisher", "publisher"),
                ]
            },
            counts={
                "images": sum(
                    i.get("media-type", "").startswith("image/")
                    for i in root.findall("{*}manifest/{*}item")
                ),
                "resources": len(data),
                "sections": len(root.findall("{*}spine/{*}itemref")),
            },
            modes=[FIXED if fixed else KEEP],
            toc="preserve",
            reason="Keep the existing EPUB package and navigation.",
        )
    else:
        if fmt == "pdf":
            from ..pdf.reflow import extract_pdf
            from ..pdf.source import open_pdf

            with open_pdf(
                src, title="Untitled source", author="Unknown author", language="en"
            ) as (pdf, _, source, _):
                raw = pdf.get_metadata_dict()
                pages = len(source.pages)
            title = raw.get("Title") or None
            author = raw.get("Author") or None
            info.update(
                metadata={"title": title, "author": author, "language": "en"},
                counts={"pages": pages},
                modes=[FIXED],
                reason="Page images preserve appearance without searchable text.",
            )
            try:
                book, stats = extract_pdf(
                    src,
                    extract_fonts=False,
                    title=title or "Untitled source",
                    author=author or "Unknown author",
                    language="en",
                )
                info["ocrPages"] = stats.get("ocrPages", [])
            except ValueError:
                warnings.append(
                    {
                        "code": "fixed_only",
                        "message": "Reflow extraction needs review. Only fixed pages are available.",
                    }
                )
        else:
            from ..word import extract

            book = extract(src, language="en")
        if book:
            info.update(
                modes=[TEMPLATE, KEEP] + ([FIXED] if fmt == "pdf" else []),
                templates=TEMPLATES,
                cover=fmt in ("doc", "docx"),
                reason="Use a reflowable template for structured text.",
                template=epub.recommend(book),
            )
            info.setdefault(
                "metadata", book.metadata.model_dump(exclude={"coverAssetId"})
            )
            info.setdefault("counts", {}).update(
                words=sum(
                    len("".join(r.text or " " for r in b.runs).split())
                    for b in book.blocks()
                ),
                toc=len(book.toc),
                blocks=sum(1 for _ in book.blocks()),
                sections=len(book.sections),
                images=len(book.assets),
            )
            warnings.extend(w.model_dump() for w in book.warnings)
    send("analyzing")
    if book:
        if fmt in ("doc", "docx"):
            from ..ai.engine import analyze as classify
            from ..word_chapters import paginated_chapters, title_page_author
            from ..word_layout import typography
            from ..word_review import OPTIONS, confidence_counts
            from ..word_structure import element_counts, prepare

            rows = []
            structured, detected = prepare(book, rows=rows)
            info["wordReview"] = rows
            info["wordRoles"] = OPTIONS
            info["confidenceCounts"] = confidence_counts(rows)
            info["metadata"].update(
                title=structured.metadata.title,
                author=title_page_author(book) or structured.metadata.author,
            )
            info["wordLayout"] = book.source.wordLayout.model_dump()
            info["typography"] = typography(book)
            info["regions"] = max(
                (b.wordPosition.region for b in book.blocks() if b.wordPosition),
                default=1,
            )
            info["presetSections"] = len(structured.sections)
            info["detectedElements"] = detected
            info["elementCounts"] = element_counts(structured)
            _, facts = classify(book)
            info["styling"] = facts["document"].replace("_", " ")
            info["counts"]["chapters"] = sum(
                s.role == "chapter" for s in structured.sections
            )
            info["reason"] = (
                "A template gives your headings and paragraphs a consistent look."
            )
            if facts["document"] == "formatted" or paginated_chapters(book) >= 2:
                info["modes"].reverse()
                info["reason"] = (
                    "Your chapter headings and formatting are already in place. We’ll keep them as the text adapts to each screen."
                )
        baseline = work / "book.json"
        baseline.write_text(book.model_dump_json(), encoding="utf8")
        for key, data in book._files.items():
            (work / key).write_bytes(data)
        info["modelVersion"] = book.version
    info.update(recommendedMode=info["modes"][0], warnings=warnings)
    write(work / "analysis.json", info)


def public_checks(checks, work):
    """Keep publication-relative diagnostics without exposing worker paths."""
    from pathlib import PureWindowsPath
    from urllib.parse import unquote

    prefix = work.resolve().as_posix().casefold()
    for check in checks:
        for finding in check["messages"]:
            for location in finding.get("locations") or []:
                path = unquote(location.get("path") or "")
                if PureWindowsPath(path).anchor or path.lower().startswith("file:"):
                    location["path"] = "book.epub"
                location.pop("context", None)
                location.pop("url", None)
            for key in ("message", "suggestion"):
                value = finding.get(key)
                if value and prefix in unquote(value).replace(chr(92), "/").casefold():
                    finding[key] = "See the EPUBCheck finding code and book location."


def convert(src, work, job):
    cfg = job["config"]
    output = work / "book.epub"
    opts = {"auto": cfg["autoRepair"], "stage": send}
    generated_css = ""
    if src.suffix == ".epub":
        send("generating")
        report = quality.qualify(src, output, **opts)
    elif cfg["mode"] == FIXED:
        from ..pdf.fixed import fixed

        send("generating")
        report = fixed(src, output, **cfg["metadata"], **opts)
    else:
        base = work.parent / job["baseline"]
        raw = (base / "book.json").read_bytes()
        if digest(raw) != job["modelHash"]:
            raise ValueError("Changed baseline")
        book = Book.restore(
            raw,
            {
                a.key: (base / a.key).read_bytes()
                for a in Book.model_validate_json(raw).assets
            },
        )
        if cfg["mode"] == TEMPLATE and book.source.format in ("doc", "docx"):
            opts.update(
                word_overrides=cfg.get("wordOverrides", {}),
                source_metadata=book.metadata,
            )
        book.metadata = Metadata(
            **cfg["metadata"], coverAssetId=book.metadata.coverAssetId
        )
        if book.toc[0].label == "Untitled source":
            book.toc[0].label = book.metadata.title
        if cfg["coverId"]:
            raw = (work.parent / cfg["coverId"]).read_bytes()
            key = digest(raw) + ".png"
            if digest(raw) != job["covers"][cfg["coverId"]]:
                raise ValueError("Changed cover")
            with Image.open(work.parent / cfg["coverId"]) as img:
                book.assets.append(
                    Asset(
                        id="replacementCover",
                        sourceRef="cover",
                        key=key,
                        mediaType="image/png",
                        width=img.width,
                        height=img.height,
                        alt=book.metadata.title,
                    )
                )
            book._files[key] = raw
            book.metadata.coverAssetId = "replacementCover"
        send("generating")
        mode = cfg["template"] or "preserve"
        generated_css = epub.css(book, mode)
        if mode == "preserve" and book.source.format == "pdf":
            from pypdf import PdfReader

            from ..pdf.fonts import collect_fonts

            collect_fonts(book, PdfReader(src))
        report = epub.convert(book, mode, output, **opts)
    (work / "preview.html").write_text(preview(output, generated_css), encoding="utf8")
    report.update(
        revision=job["revision"],
        inputFormat=job["format"],
        decisions=cfg["decisions"],
        outputs={"epub": {"status": "ready"}},
        options={
            k: cfg[k] for k in ("mode", "template", "toc", "autoRepair", "outputs")
        },
    )
    public_checks(report["checks"], work)
    write(work / "report.json", report)


def main():
    work = Path(sys.argv[1])
    j = json.loads((work / "input.json").read_bytes())
    src = work.parent / ("source." + j["format"])
    if digest(src.read_bytes()) != j["checksum"]:
        raise ValueError("Changed source")
    if j["action"] == "analyze":
        analyze(src, work)
    else:
        convert(src, work, j)


if __name__ == "__main__":
    if os.getenv("BOOKHIIV_APPCONTAINER") == "1":
        sys.stdout = (Path(sys.argv[1]) / "progress").open("a", encoding="utf8")
    try:
        main()
    except quality.ReviewRequired:
        sys.exit(10)
    except (ValueError, KeyError, IndexError, ET.XMLSyntaxError, BadZipFile):
        sys.exit(11)
