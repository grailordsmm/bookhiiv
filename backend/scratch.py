"""Inherit the per-attempt AppContainer ACL in staging subdirectories."""

import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


@contextmanager
def scratch(parent):
    if os.getenv("BOOKHIIV_APPCONTAINER") != "1":
        with TemporaryDirectory(dir=parent) as folder:
            yield Path(folder)
        return
    path = Path(parent) / uuid4().hex
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path)
