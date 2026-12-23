"""Bounded EPUB repair on private copies. Never rewrite manuscript prose."""

import json
import os
import posixpath
import subprocess
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from lxml import etree as E

from .reasons import Refusal
from .scratch import scratch

MIME = b"application/epub+zip"


def xml(data):
    node = E.fromstring(data, E.XMLParser(resolve_entities=False, no_network=True))
    if (
        node.getroottree().docinfo.internalDTD
        and node.getroottree().docinfo.internalDTD.entities()
    ):
        raise ValueError("Review XML entities")
    return node


def archive(source):
    if source.stat().st_size > 50_000_000:
        raise Refusal("epub_too_large", "EPUB exceeds input limit")
    with ZipFile(source) as z:
        from .packages import inspect_package

        try:
            inspect_package(z)
        except ValueError as exc:
            raise Refusal("epub_protected", "Review locked or unsafe EPUB") from exc
        if len(z.filelist) > 2000 or sum(i.file_size for i in z.filelist) > 100_000_000:
            raise Refusal("epub_too_large", "EPUB exceeds expansion limits")
        data = {}
        for i in z.filelist:
            key = i.filename
            if (
                key.startswith("/")
                or "\\" in key
                or ".." in key.split("/")
                or i.flag_bits & 1
                or key in data
                or key == "META-INF/encryption.xml"
            ):
                raise Refusal("epub_protected", "Review locked or unsafe EPUB")
            if not i.is_dir():
                data[key] = z.read(i)
        container = xml(data["META-INF/container.xml"])
        roots = container.findall(".//{*}rootfile")
        if len(roots) != 1 or "META-INF/signatures.xml" in data:
            raise Refusal("epub_protected", "Review signed or multiple-rendition EPUB")
        opf = roots[0].get("full-path")
        version = xml(data[opf]).get("version")
        if version not in ("2.0", "3.0"):
            raise Refusal("epub_version", "Unsupported EPUB version")
        return data, opf, version


def validate(path, folder):
    jar = os.getenv("EPUBCHECK_JAR")
    if not jar or not Path(jar).is_file():
        raise ValueError("Set EPUBCHECK_JAR to epubcheck.jar")
    report = folder / (path.stem + ".json")
    proc = subprocess.run(
        ["java", "-jar", jar, str(path), "--json", str(report)],
        capture_output=True,
        timeout=90,
        check=False,
    )
    if not report.exists():
        raise ValueError("EPUBCheck did not produce a report")
    raw = json.loads(report.read_text(encoding="utf-8"))
    messages = raw["messages"]
    if proc.returncode and not any(
        m["severity"].upper() in ("ERROR", "FATAL") for m in messages
    ):
        raise ValueError("EPUBCheck could not complete")
    return {
        "checker": raw["checker"].get("checkerVersion"),
        "messages": messages,
        "passed": proc.returncode == 0,
    }


def resolve(base, href):
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(href)))


def repair(data, opf, path):
    changes = []
    with ZipFile(path) as z:
        if (
            data.get("mimetype") != MIME
            or z.namelist()[0] != "mimetype"
            or z.getinfo("mimetype").compress_type != ZIP_STORED
        ):
            data["mimetype"] = MIME
            changes.append("Restore first uncompressed mimetype")
    package = xml(data[opf])
    manifest = package.find("{*}manifest")
    if manifest is None:
        raise ValueError("Review missing manifest")
    known = set()
    navigation = set()
    dirty = False
    for item in manifest:
        if not item.get("href"):
            continue
        key = resolve(opf, item.get("href"))
        known.add(key)
        if "nav" in item.get("properties", "").split() or key.endswith(".ncx"):
            navigation.add(key)
        if key in data:
            mime = image_type(data[key])
            if (
                key.endswith(".xhtml")
                and xml(data[key]).tag == "{http://www.w3.org/1999/xhtml}html"
            ):
                mime = "application/xhtml+xml"
            if mime and mime != item.get("media-type"):
                item.set("media-type", mime)
                dirty = True
                changes.append("Correct media type for " + key)
    for key in sorted(navigation & data.keys()):
        nav = xml(data[key])
        changed = False
        for link in nav.iter():
            if not isinstance(link.tag, str):
                continue
            attr = {"a": "href", "content": "src"}.get(E.QName(link).localname)
            if not attr or not link.get(attr):
                continue
            href = urlsplit(link.get(attr))
            if not href.path or href.scheme or href.netloc or href.query:
                continue
            target = resolve(key, href.path)
            if target in data:
                continue
            options = [
                k for k in known if k in data and k.casefold() == target.casefold()
            ]
            if len(options) != 1:
                continue
            match = options[0]
            if href.fragment and not xml(data[match]).xpath(
                "//*[@id=$v]", v=unquote(href.fragment)
            ):
                continue
            link.set(
                attr,
                posixpath.relpath(match, posixpath.dirname(key))
                + ("#" + href.fragment if href.fragment else ""),
            )
            changes.append(f"Resolve navigation case {target} to {match}")
            changed = True
        if changed:
            data[key] = E.tostring(nav.getroottree(), encoding="utf-8")
    for key in sorted(data.keys() - known):
        mime = image_type(data[key])
        if not mime or key.startswith("META-INF/"):
            continue
        if any(
            resolve(name, src) == key
            for name in known
            if name.endswith(".xhtml") and name in data
            for src in xml(data[name]).xpath('//*[local-name()="img"]/@src')
        ):
            identifier = "asset" + str(len(manifest))
            while package.xpath("//*[@id=$v]", v=identifier):
                identifier += "x"
            E.SubElement(
                manifest,
                manifest.tag.replace("}manifest", "}item"),
                id=identifier,
                href=posixpath.relpath(key, posixpath.dirname(opf)),
                attrib={"media-type": mime},
            )
            changes.append("Register referenced image " + key)
            dirty = True
    if dirty:
        data[opf] = E.tostring(package.getroottree(), encoding="utf-8")
    return changes


def image_type(data):
    for signature, kind in [
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF8", "image/gif"),
    ]:
        if data.startswith(signature):
            return kind
    return None


def audit(before, after, opf):
    if before.keys() - {"mimetype"} != after.keys() - {"mimetype"}:
        raise ValueError("Resource inventory mismatch")
    for name, data in before.items():
        if name == "mimetype" or data == after[name]:
            continue
        # libxml2 canonicalizes a document wrongly when it has a DOCTYPE.
        a, b = (E.fromstring(E.tostring(xml(d))) for d in (data, after[name]))
        if name == opf:
            for root in (a, b):
                root.remove(root.find("{*}manifest"))
        else:
            for root in (a, b):
                for el in root.xpath('//*[local-name()="a" or local-name()="content"]'):
                    el.attrib.pop("href", None)
                    el.attrib.pop("src", None)
        if E.tostring(a, method="c14n") != E.tostring(b, method="c14n"):
            raise ValueError("Content or formatting mismatch in " + name)


class ReviewRequired(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__("Unresolved EPUB errors require review")


def qualify(source, output, *, verify=None, auto=True, stage=None):
    source, output = Path(source), Path(output)
    if output.exists():
        raise FileExistsError(output)
    if source.suffix.lower() != ".epub" or output.suffix.lower() != ".epub":
        raise ValueError("Expected EPUB paths")
    if source.stat().st_size > 50_000_000:
        raise ValueError("EPUB exceeds input limit")
    with scratch(output.parent) as temp:
        folder = Path(temp)
        candidate = folder / "initial.epub"
        candidate.write_bytes(source.read_bytes())
        data, opf, version = archive(candidate)
        baseline = data.copy()
        result = {
            "version": version,
            "route": "generated" if verify else "native",
            "checks": [],
            "repairs": [],
        }
        for attempt in range(3):
            if stage:
                stage("validating_epub")
            check = validate(candidate, folder)
            result["checks"].append(check)
            if check["passed"]:
                break
            if not auto or attempt == 2:
                raise ReviewRequired(result)
            if stage:
                stage("repairing")
            changes = repair(data, opf, candidate)
            if not changes:
                raise ReviewRequired(result)
            result["repairs"].extend(changes)
            candidate = folder / f"pass{attempt + 1}.epub"
            with ZipFile(candidate, "x", compression=ZIP_DEFLATED) as z:
                z.writestr("mimetype", MIME, compress_type=ZIP_STORED)
                for name, content in data.items():
                    if name != "mimetype":
                        z.writestr(name, content)
        if stage:
            stage("quality_checking")
        final, package, revision = archive(candidate)
        if (package, revision) != (opf, version):
            raise ValueError("Unexpected package or version change")
        audit(baseline, final, opf)
        if verify:
            verify(candidate)
        result["gates"] = {
            "technical": "EPUBCheck passed",
            "content": "compared ordered model text and marks"
            if verify
            else "original XML content and asset inventory retained",
            "formatting": "checked stylesheet, tags, tables and lists"
            if verify
            else "original styling retained",
            "compatibility": "package and version checked, device review pending",
        }
        result["sha256"] = sha256(candidate.read_bytes()).hexdigest()
        os.link(candidate, output)
    return {
        **result,
        "epubcheck": "passed",
        "bytes": output.stat().st_size,
        "resources": len(final),
    }
