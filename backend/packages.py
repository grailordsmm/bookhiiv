"""Shared preflight before expanding untrusted packages."""

import stat
import unicodedata
from zipfile import ZIP_DEFLATED, ZIP_STORED


def inspect_package(z, *, opaque=None):
    entries = z.infolist()
    if len(entries) > 2000 or sum(e.file_size for e in entries) > 100_000_000:
        raise ValueError("Package exceeds expansion limits")
    seen = set()
    for e in entries:
        name = unicodedata.normalize("NFC", e.filename).casefold().removesuffix("/")
        parts = name.split("/")
        if (
            e.orig_filename != e.filename
            or name in seen
            or ":" in name
            or "\\" in name
            or len(parts) > 20
            or any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts)
            or stat.S_IFMT(e.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
            or e.flag_bits & 1
            or e.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or e.file_size > max(65536, e.compress_size * 200)
            or not (opaque and name.startswith(opaque))
            and name.endswith(
                (".zip", ".docx", ".epub", ".idml", ".jar", ".exe", ".vba", ".js")
            )
        ):
            raise ValueError("Unsafe archive member")
        seen.add(name)
        if opaque and name.startswith(opaque):
            continue
        with z.open(e) as part:
            if part.read(4) in (b"PK\x03\x04", b"PK\x05\x06"):
                raise ValueError("Nested package")
