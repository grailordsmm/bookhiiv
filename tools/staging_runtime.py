"""Build a disposable read-only runtime for the Windows staging converter."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def prepare(target):
    root = Path(target).resolve()
    root.mkdir()
    base = Path(sys.base_prefix)
    for pattern in ("python.exe", "*.dll"):
        for p in base.glob(pattern):
            shutil.copy(p, root)
    for name in ("DLLs", "Lib"):
        shutil.copytree(
            base / name,
            root / name,
            ignore=shutil.ignore_patterns(
                "site-packages", "__pycache__", "test", "idlelib", "ensurepip"
            ),
        )
    site = Path(sys.prefix) / "Lib/site-packages"
    for name in (
        "docx",
        "lxml",
        "PIL",
        "pydantic",
        "pydantic_core",
        "annotated_types",
        "typing_inspection",
        "jinja2",
        "markupsafe",
    ):
        shutil.copytree(
            site / name,
            root / "Lib/site-packages" / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    shutil.copy(site / "typing_extensions.py", root / "Lib/site-packages")
    shutil.copytree(
        "backend",
        root / "backend",
        ignore=shutil.ignore_patterns("__pycache__", "api", "jobs"),
    )
    jar = Path(os.environ["EPUBCHECK_JAR"])
    (root / "checker").mkdir()
    shutil.copy(jar, root / "checker/epubcheck.jar")
    shutil.copytree(jar.parent / "lib", root / "checker/lib")
    subprocess.run(
        ["icacls", str(root), "/grant", "*S-1-15-2-1:(OI)(CI)RX"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return root


if __name__ == "__main__":
    prepare(sys.argv[1])
