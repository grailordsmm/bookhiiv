"""Isolation, profile and failure checks independent of installed converters."""

import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend import kfx
from backend.epub import build, convert
from examples.qualify_kfx import prose


@pytest.fixture
def job(tmp_path):
    path = tmp_path / "primary.epub"
    build(prose(tmp_path / "sample.docx"), "classic", path)
    return (
        path,
        tmp_path / "copy.kfx",
        {
            "route": "generated",
            "epubcheck": "passed",
            "design": "classic",
            "checks": [{"passed": True}],
            "sha256": sha256(path.read_bytes()).hexdigest(),
        },
    )


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("timeout", "worker-timeout"),
        ("missing", "worker-unavailable"),
        ("bad-header", "generation-failed"),
        ("exception", "generation-failed"),
        ("bad-reader", "verification-failed"),
        ("drift", "verification-failed"),
        ("changed", "checked-epub-changed"),
        ("native", "unsupported-profile"),
        ("fixed", "unsupported-profile"),
        ("design", "unsupported-profile"),
        ("existing", "invalid-or-existing-destination"),
    ],
)
def test_fallback(job, mode, reason, monkeypatch):
    epub, dest, report = job
    monkeypatch.setattr(
        kfx, "PYTHON", Path(sys.executable) if mode != "missing" else dest
    )
    if mode == "existing":
        dest.write_bytes(b"keep")
    if mode == "changed":
        report["sha256"] = "bad"
    if mode == "native":
        report["route"] = "native"
    if mode == "fixed":
        report["layout"] = "fixed"
    if mode == "design":
        report["design"] = "preserve"
    original = epub.read_bytes()
    before = set(epub.parent.iterdir())

    def run(stage, folder):
        if mode == "timeout":
            raise subprocess.TimeoutExpired("private", 1)
        if mode == "exception":
            raise subprocess.CalledProcessError(1, "private")
        if stage == "generate":
            assert mode in ("bad-header", "bad-reader", "drift")
            (folder / "book.kfx").write_bytes(
                b"broken" if mode == "bad-header" else b"CONTstub"
            )
        elif mode == "bad-reader":
            (folder / "decoded.epub").write_bytes(b"broken")
        else:
            (folder / "decoded.epub").write_bytes(original)

    monkeypatch.setattr(kfx, "run_worker", run)
    kfx.add_kfx(epub, dest, report)
    assert (
        report["status"] == "partial" and report["outputs"]["kfx"]["reason"] == reason
    )
    assert report["outputs"]["epub"]["status"] == "ready"
    assert epub.read_bytes() == original and set(epub.parent.iterdir()) == before
    if mode == "existing":
        assert dest.read_bytes() == b"keep"


def test_unchecked(job):
    epub, dest, report = job
    report["checks"][-1]["passed"] = False
    with pytest.raises(ValueError, match="passing EPUB"):
        kfx.add_kfx(epub, dest, report)
    assert not dest.exists()


@pytest.mark.parametrize(
    "old,new",
    [
        (b'xml:lang="en"', b'xml:lang="en"'),
        (b"Chapter 1", b"Chapter X"),
        (b"Hold fast.", b"Not here."),
        (b"<em>", b"<strong>"),
    ],
)
def test_round_trip_inventory(job, old, new):
    epub, dest, _ = job
    decoded = dest.with_suffix(".epub")
    with ZipFile(epub) as src, ZipFile(decoded, "w") as out:
        for name in src.namelist():
            data = src.read(name)
            if name.endswith(".xhtml") and "nav" not in name:
                data = (
                    data.replace(b"<h1 ", b"<p ")
                    .replace(b"</h1>", b"</p>")
                    .replace(old, new)
                )
                if old == b"<em>":
                    data = data.replace(b"</em>", b"</strong>")
            out.writestr(name, data)
    if old == b"Chapter 1":
        with pytest.raises(ValueError):
            kfx.inventory(decoded, decoded=True)
    else:
        assert (kfx.inventory(epub) == kfx.inventory(decoded, decoded=True)) == (
            old == new
        )


@pytest.mark.skipif(
    not os.getenv("EPUBCHECK_JAR") or not kfx.PYTHON.exists(),
    reason="Optional KFX and EPUBCheck tools required",
)
def test_real_worker(tmp_path):
    epub = tmp_path / "checked.epub"
    dest = tmp_path / "book.kfx"
    report = convert(prose(tmp_path / "story.docx"), "classic", epub)
    kfx.add_kfx(epub, dest, report)
    assert report["status"] == "ready"
    assert report["outputs"]["kfx"]["blocks"] == 6
    assert sha256(dest.read_bytes()).hexdigest() == report["outputs"]["kfx"]["sha256"]
