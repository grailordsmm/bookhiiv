"""Read-only comparison of readable EPUB spine markup. No text in reports."""

import argparse
import json
import posixpath
import re
import unicodedata
from itertools import zip_longest
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

from backend.packages import inspect_package
from backend.quality import xml


def inventory(path):
    if path.stat().st_size > 50_000_000:
        raise ValueError("EPUB exceeds audit input limit")
    with ZipFile(path) as z:
        inspect_package(z)
        roots = xml(z.read("META-INF/container.xml")).findall(".//{*}rootfile")
        if len(roots) != 1:
            raise ValueError("Expected one package")
        root = roots[0].attrib["full-path"]
        opf = xml(z.read(root))
        items = {
            item.attrib["id"]: item.attrib["href"]
            for item in opf.findall("./{*}manifest/{*}item")
        }
        refs = opf.findall("./{*}spine/{*}itemref")
        if not refs or len(refs) > 1000:
            raise ValueError("Unsupported spine length")
        seen = set()
        for ref in refs:
            name = posixpath.normpath(
                posixpath.join(
                    posixpath.dirname(root), unquote(items[ref.attrib["idref"]])
                )
            )
            if name in seen:
                raise ValueError("Repeated spine resource")
            seen.add(name)
            body = xml(z.read(name)).find("{*}body")
            if body is None:
                raise ValueError("Expected readable XHTML spine")
            text = "".join(body.itertext())
            # Diagnostic only. Ignore print rules, case and whitespace.
            compact = re.sub(
                r"\s+|_{3,}", "", unicodedata.normalize("NFKC", text).casefold()
            )
            yield (
                compact,
                {
                    "paragraphs": len(body.findall(".//{*}p")),
                    "images": len(body.findall(".//{*}img")),
                    "characters": len(text),
                },
            )


def compare_spines(reference, candidate):
    rows = []
    for i, (a, b) in enumerate(
        zip_longest(inventory(reference), inventory(candidate)), 1
    ):
        rows.append(
            {
                "position": i,
                "reference": a[1] if a else None,
                "candidate": b[1] if b else None,
                "normalizedMatch": bool(a and b and a[0] == b[0]),
            }
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare_spines(args.reference, args.candidate), indent=2))
