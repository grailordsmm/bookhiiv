"""Run inside the exact converter sandbox using only synthetic canaries."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

entered = time.perf_counter()
work = Path(sys.argv[1])
assert not any(
    k in os.environ
    for k in ("TURNSTILE_SECRET", "BOOKHIIV_REDIS", "BOOKHIIV_LOCAL_TOKEN")
)
assert (work.parent / "source.docx").read_bytes() == b"probe"
for path, mode in [
    (work.parent.parent / "neighbor" / "private", "rb"),
    (work.parent / "source.docx", "r+b"),
]:
    try:
        with path.open(mode):
            raise AssertionError("Unexpected access")
    except PermissionError:
        pass
# Windows can spend tens of seconds on each first native module load in
# a fresh runtime. Overlap independent imports under the same AppContainer
# and Job Object. Only fixed modules, no job data or user-provided code.
groups = (
    "ssl",
    "_hashlib,_bz2,_lzma",
    "lxml.etree,docx",
    "PIL.Image,_decimal,_uuid",
    "pydantic_core,markupsafe",
)
children = [
    subprocess.Popen([sys.executable, "-B", "-c", "import " + group])
    for group in groups
]

import socket

with socket.socket() as sock:
    sock.settimeout(2)
    result = sock.connect_ex(("127.0.0.1", int((work / "port").read_text())))
    (work / "result").write_text(str(result))
    assert result in (10013, 10035, 10060)

codes = [child.wait() for child in children]
if any(codes):
    raise RuntimeError("Sandbox dependency check failed")
loaded = time.perf_counter()

# Exercise the disposable runtime before accepting timed work. Native imports
# in a newly copied Windows runtime can take longer than a client request.
from docx import Document

from backend import word
from backend.workers import engine

doc = Document()
doc.add_heading("Chapter One", 1)
doc.add_paragraph("Synthetic sandbox readiness check.")
source = work / "startup.docx"
doc.save(source)
book = word.extract(source, language="en", title="Probe", author="BookHiiv")
output = work / "startup.epub"
engine.epub.build(book, "classic", output)
built = time.perf_counter()
if not engine.quality.validate(output, work)["passed"]:
    raise RuntimeError("Sandbox EPUBCheck failed")
validated = time.perf_counter()
(work / "timings.json").write_text(
    json.dumps(
        {
            "importsAndCanaries": round(loaded - entered, 3),
            "buildAndRemainingImports": round(built - loaded, 3),
            "epubcheck": round(validated - built, 3),
        }
    )
)
