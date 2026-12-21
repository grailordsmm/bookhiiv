"""Optional local KFX output for checked, generated English prose."""

import os
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from lxml import etree as ET

from .quality import archive, resolve, xml

ROOT = Path(__file__).resolve().parents[1]
PYTHON = (
    ROOT
    / ".tools/kfx-env"
    / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
)
WORKER = ROOT / "tools/kfx_worker.py"
PROFILE = "english-prose-v1"


def require(test):
    if not test:
        raise ValueError("Outside KFX profile")


def inventory(path, *, decoded=False):
    data, opf, version = archive(path)
    package = xml(data[opf])
    require(version == "3.0" and not package.xpath('//*[@property="rendition:layout"]'))
    md = package.find("{*}metadata")
    require(md is not None)
    require(
        all(
            len(md.findall("{*}" + name)) == 1
            for name in ("title", "creator", "language")
        )
    )
    require(len(md.findall("{*}publisher")) <= 1)
    metadata = tuple(
        md.findtext("{*}" + name) or ""
        for name in ("title", "creator", "language", "publisher")
    )
    require(metadata[2] == "en" and len(md.findall("{*}identifier")) == 1)
    items = package.findall("{*}manifest/{*}item")
    allowed = {"text/css", "application/xhtml+xml"}
    if decoded:
        allowed.add("application/x-dtbncx+xml")
    require(all(i.get("media-type") in allowed for i in items))
    paths = {i.get("id"): resolve(opf, i.attrib["href"]) for i in items}
    (nav,) = [paths[i.get("id")] for i in items if i.get("properties") == "nav"]
    spine = [paths[i.attrib["idref"]] for i in package.findall("{*}spine/{*}itemref")]
    require(0 < len(spine) <= 100 and len(set(spine)) == len(spine))
    require(
        {
            paths[i.get("id")]
            for i in items
            if i.get("media-type") == "application/xhtml+xml"
        }
        == set(spine) | {nav}
    )
    (toc,) = [
        n
        for n in xml(data[nav]).iter("{*}nav")
        if n.get("{http://www.idpf.org/2007/ops}type") == "toc"
    ]
    links = toc.findall("./{*}ol/{*}li/{*}a")
    require(len(links) == len(spine) == len(toc.findall(".//{*}a")))
    styles = {}
    if decoded:
        for item in items:
            if item.get("media-type") == "text/css":
                css = data[paths[item.get("id")]].decode()
                for name, body in re.findall(r"\.([\w-]+)\s*\{([^{}]*)\}", css):
                    styles[name] = {
                        k
                        for k, v in (
                            ("strong", "font-weight: bold"),
                            ("em", "font-style: italic"),
                        )
                        if v in body
                    }
    chapters = []
    for href, link in zip(spine, links, strict=True):
        target, _, fragment = link.attrib["href"].partition("#")
        require(resolve(nav, target) == href)
        body = xml(data[href]).find("{*}body")
        require(body is not None and len(body) >= 2 and not (body.text or "").strip())
        require(not fragment or body[0].get("id") == fragment)
        rows = []
        for index, block in enumerate(body):
            tag = ET.QName(block).localname
            require(tag == ("p" if decoded or index else "h1"))
            require(not (block.tail or "").strip())
            marks = set()
            node = block
            while True:
                if decoded:
                    for name in node.get("class", "").split():
                        marks.update(styles.get(name, set()))
                if not len(node):
                    break
                require(len(node) == 1 and not node.text and not node[0].tail)
                node = node[0]
                tag = ET.QName(node).localname
                if decoded and tag == "span":
                    continue
                require(tag in ("strong", "em"))
                marks.add(tag)
            require(node.text and node.text.strip())
            rows.append((node.text, sorted(marks)))
        require(link.text == rows[0][0])
        chapters.append((link.text, rows))
    return metadata, chapters


def run_worker(stage, folder):
    subprocess.run(
        [str(PYTHON), "-I", str(WORKER), stage],
        cwd=folder,
        check=True,
        timeout=60,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )


def add_kfx(epub, output, report):
    """Only publish after a separate reader matches the checked EPUB inventory."""
    epub, output = Path(epub), Path(output)
    if (
        report.get("epubcheck") != "passed"
        or not report.get("checks")
        or not report["checks"][-1].get("passed")
    ):
        raise ValueError("KFX requires a passing EPUB")
    result = {
        "epub": {"status": "ready"},
        "kfx": {"profile": PROFILE, "status": "failed"},
    }
    report.pop("outputWarning", None)
    report["outputs"] = result
    kfx = result["kfx"]

    def fallback(reason):
        kfx["reason"] = reason
        report["status"] = "partial"
        report["outputWarning"] = "KFX unavailable. The checked EPUB remains available."

    if output.suffix.lower() != ".kfx" or output.exists():
        return fallback("invalid-or-existing-destination")
    if (
        report.get("route") != "generated"
        or report.get("layout") == "fixed"
        or report.get("design") != "classic"
    ):
        return fallback("unsupported-profile")
    reason = "publication-failed"
    try:
        with TemporaryDirectory(dir=output.parent) as work:
            folder = Path(work)
            source = folder / "source.epub"
            reason = "checked-epub-changed"
            source.write_bytes(epub.read_bytes())
            if sha256(source.read_bytes()).hexdigest() != report.get("sha256"):
                raise ValueError("Checked EPUB changed")
            reason = "unsupported-profile"
            expected = inventory(source)
            if not PYTHON.is_file() or not WORKER.is_file():
                return fallback("worker-unavailable")
            reason = "generation-failed"
            run_worker("generate", folder)
            candidate = folder / "book.kfx"
            require(
                candidate.is_file()
                and not candidate.is_symlink()
                and 0 < candidate.stat().st_size <= 50_000_000
            )
            payload = candidate.read_bytes()
            require(payload.startswith(b"CONT"))
            reason = "verification-failed"
            run_worker("decode", folder)
            require(inventory(folder / "decoded.epub", decoded=True) == expected)
            require(candidate.read_bytes() == payload)
            reason = "publication-failed"
            os.link(candidate, output)
            kfx.update(
                status="ready",
                bytes=len(payload),
                sha256=sha256(payload).hexdigest(),
                chapters=len(expected[1]),
                blocks=sum(len(rows) for _, rows in expected[1]),
                generator="kfxgen 5.25.0",
                reader="KFX Input 2.36.0",
                verification="Metadata, ordered text, bold, italics and TOC targets matched after decoding. Template CSS and page numbers are not retained. Device review pending.",
            )
            report["status"] = "ready"
    except subprocess.TimeoutExpired:
        fallback("worker-timeout")
    except (
        OSError,
        subprocess.CalledProcessError,
        BadZipFile,
        ValueError,
        KeyError,
        IndexError,
        ET.XMLSyntaxError,
        TypeError,
        AttributeError,
    ):
        fallback(reason)
