"""Provision only the optional local KFX tools under .tools/."""

import os
import subprocess
import sys
import venv
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parents[1] / ".tools"
REVISION = "840c5901fd96a7e83e53864caee8fea4df827e91"
DIGEST = "b314bd111ddcc50b52ec727b3cde330950df1ba50c04f3a2ad22c8bae1c25adb"


def main():
    TOOLS.mkdir(exist_ok=True)
    repo = TOOLS / "kfxgen"
    if not repo.exists():
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                repo,
                "fetch",
                "--depth=1",
                "https://github.com/jloutsch/kfxgen.git",
                REVISION,
            ],
            check=True,
        )
        subprocess.run(
            ["git", "-C", repo, "checkout", "--detach", REVISION], check=True
        )
    if subprocess.check_output(
        ["git", "-C", repo, "rev-parse", "HEAD"], text=True
    ).strip() != REVISION or subprocess.check_output(
        ["git", "-C", repo, "status", "--porcelain"]
    ):
        sys.exit("Expected a clean, pinned kfxgen checkout.")
    archive = TOOLS / "kfx-input.zip"
    if not archive.exists():
        with urlopen(
            "https://plugins.calibre-ebook.com/291290.zip", timeout=45
        ) as response:
            payload = response.read(20_000_000)
        if sha256(payload).hexdigest() != DIGEST:
            sys.exit(
                "KFX Input release changed. Supply the pinned 2.36.0 archive for qualification."
            )
        archive.write_bytes(payload)
    if sha256(archive.read_bytes()).hexdigest() != DIGEST:
        sys.exit("Unexpected KFX Input archive.")
    reader = TOOLS / "kfx-input"
    with ZipFile(archive) as z:
        if not reader.exists():
            z.extractall(reader)
        for entry in z.infolist():
            if not entry.is_dir() and (reader / entry.filename).read_bytes() != z.read(
                entry
            ):
                sys.exit("Installed KFX Input differs from the pinned archive.")
    env = TOOLS / "kfx-env"
    if not env.exists():
        venv.create(env, with_pip=True)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            python,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            Path(__file__).with_name("requirements-kfx.txt"),
        ],
        check=True,
    )
    subprocess.run([python, "-m", "pip", "check"], check=True)


if __name__ == "__main__":
    main()
