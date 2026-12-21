"""Worker readiness is published only after a real synthetic EPUBCheck run."""

import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from .. import epub, quality, word


def smoke():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "probe.docx"
        book = root / "probe.epub"
        doc = Document()
        doc.add_heading("Chapter One", level=1)
        doc.add_paragraph("Synthetic readiness check.")
        doc.save(source)
        epub.build(
            word.extract(source, language="en", title="Probe", author="BookHiiv"),
            "classic",
            book,
        )
        if not quality.validate(book, root)["passed"]:
            raise RuntimeError("EPUBCheck smoke failed")


def heartbeat(store):
    from redis.exceptions import RedisError

    if (
        os.name != "nt"
        or not (Path(os.environ["BOOKHIIV_RUNTIME"]) / "python.exe").is_file()
    ):
        raise RuntimeError("Staging sandbox unavailable")
    smoke()

    def pulse():
        while True:
            try:
                store.db.set("bh:standard", os.getpid(), ex=12)
            except RedisError:
                pass
            threading.Event().wait(3)

    threading.Thread(target=pulse, daemon=True).start()
