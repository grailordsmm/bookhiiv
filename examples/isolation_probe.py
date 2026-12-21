"""Run inside the exact converter sandbox using only synthetic canaries."""

import os
import socket
import sys
from pathlib import Path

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
with socket.socket() as sock:
    sock.settimeout(2)
    result = sock.connect_ex(("127.0.0.1", int((work / "port").read_text())))
    (work / "result").write_text(str(result))
    assert result in (10013, 10035, 10060)
