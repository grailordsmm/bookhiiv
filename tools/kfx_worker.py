"""Separate generator and reader entry points for the pinned local environment."""

import logging
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / ".tools"


def main(stage):
    if stage == "generate":
        repo = TOOLS / "kfxgen"
        sys.path[:0] = [str(repo / "plugin"), str(repo)]
        from kfxgen import __version__, converter
        from tests.fixtures.oeb_shim import EpubAsOeb

        if __version__ != "5.25.0":
            raise ValueError("Unexpected generator version")
        oeb = EpubAsOeb(Path("source.epub").resolve())
        if not oeb.metadata.publisher:
            # Prevent the generator from adding its own name as publisher.
            oeb.metadata.publisher = [""]
        converter.convert_oeb_to_kfx(
            oeb, str(Path("book.kfx").resolve()), opts=None, log=logging.getLogger()
        )
    elif stage == "decode":
        reader = TOOLS / "kfx-input"
        sys.path[:0] = [str(reader), str(reader / "kfxlib/calibre-plugin-modules")]
        from kfxlib import YJ_Book

        book = YJ_Book(str(Path("book.kfx").resolve()))
        Path("decoded.epub").write_bytes(book.convert_to_epub())
    else:
        raise ValueError("Unexpected KFX stage")


if __name__ == "__main__":
    main(sys.argv[1])
