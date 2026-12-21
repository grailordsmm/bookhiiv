"""Fetch pinned Apache POI components from Maven Central for local DOC import."""

import json
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
target = root / ".tools" / "poi"
target.mkdir(parents=True, exist_ok=True)
lock = Path(__file__).with_name("poi.json")
for coordinate, digest in json.loads(lock.read_text()).items():
    group, artifact, version = coordinate.split(":")
    name = f"{artifact}-{version}.jar"
    dest = target / name
    url = f"https://repo.maven.apache.org/maven2/{group.replace('.', '/')}/{artifact}/{version}/{name}"
    data = dest.read_bytes() if dest.exists() else urlopen(url, timeout=40).read()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {name}")
    if not dest.exists():
        dest.write_bytes(data)
