"""Phase 14. Exercise the real private gateway, workers and artifact delivery."""

import hashlib
import json
import os
import platform
import ssl
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from threading import Event
from zipfile import ZipFile

import httpx2
import psutil
from docx import Document
from redis import Redis

from backend.epub import build
from backend.word import extract
from tests.test_phases import epub2

from .production_report import write_summary
from .qualify_jobs import service

ROOT = Path("out/production-qualification")
ROUTES = {"docx", "epub"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass
class Case:
    name: str
    path: Path
    design: str
    sections: list[list[str]]
    repair: bool = False

    @property
    def route(self):
        return self.path.suffix[1:]


def fixtures(folder):
    folder.mkdir()
    books = {}
    for label, chapters, paragraphs in [("short", 3, 3), ("large", 25, 40)]:
        doc = Document()
        doc.core_properties.title = "The Harbour Clock"
        doc.core_properties.author = "Lee Shore"
        sections = []
        for chapter in range(1, chapters + 1):
            title = f"Chapter {chapter}"
            doc.add_heading(title, 1)
            lines = [title]
            for i in range(paragraphs):
                sentence = (
                    f"At buoy {chapter}.{i + 1}, the keeper turned the brass key. "
                )
                rest = "A gull circled the harbour as the tide came in."
                if label == "large":
                    rest += " The lamp cast a ribbon of light across the water." * 4
                lines.append(sentence + rest)
                p = doc.add_paragraph(sentence)
                p.add_run(rest).italic = i == 0
            sections.append(lines)
        path = folder / (label + ".docx")
        doc.save(path)
        native = path.with_suffix(".epub")
        build(extract(path, language="en"), "modern", native)
        books[label] = (path, native, sections)
    short, native, lines = books["short"]
    large, big, volume = books["large"]
    old = folder / "water.epub"
    epub2(old)
    damaged = folder / "missing-mime.epub"
    with ZipFile(native) as src, ZipFile(damaged, "x") as dst:
        for name in src.namelist():
            if name != "mimetype":
                dst.writestr(name, src.read(name))
    return [
        [Case("classic", short, "classic", lines)],
        [Case("native3", native, "native", lines)],
        [
            Case("modern", short, "modern", lines),
            Case("repair2", old, "native", [["Water"]], True),
            Case("preserve", short, "preserve", lines),
            Case("repair3", damaged, "native", lines, True),
        ],
        [
            Case("large-docx", large, "modern", volume),
            Case("large-epub", big, "native", volume),
            Case("elegant", short, "elegant", lines),
            Case("repeat3", native, "native", lines),
        ],
        [
            Case(f"word-{design}", short, design, lines)
            for design in ("classic", "modern", "elegant", "preserve")
        ],
        [Case(f"native-{index}", native, "native", lines) for index in range(4)],
    ]


def save(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf8")


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def exercise(case, origin, cert, folder):
    source = case.path.read_bytes()
    started = time.perf_counter()
    with httpx2.Client(
        base_url=origin,
        verify=ssl.create_default_context(cafile=str(cert)),
        timeout=180,
        trust_env=False,
        headers={"Origin": origin},
    ) as client:

        def get(path, **kwargs):
            return client.get("/api/" + path, **kwargs).raise_for_status()

        def post(path, **kwargs):
            return client.post("/api/" + path, **kwargs).raise_for_status().json()

        caps = get("capabilities").json()
        require(
            set(caps["inputs"]) == ROUTES and caps["outputs"] == ["epub"],
            "Update qualification matrix",
        )
        client.headers["X-CSRF-Token"] = caps["csrfToken"]
        key = post(
            "upload",
            files={"file": (case.path.name, source, "application/octet-stream")},
            data={"turnstileToken": "synthetic-success", "allowExternalAi": "false"},
        )["id"]
        job = "jobs/" + key
        try:
            cursor = 1
            timing = {}
            for stage, terminal in [
                ("analyze", "awaiting_configuration"),
                ("convert", "ready"),
            ]:
                payload = {"id": key, "revision": 0}
                if stage == "convert":
                    payload.update(mode="preserve_formatting", outputs=["epub"])
                    if case.route == "docx":
                        payload.update(
                            metadata={
                                "title": "The Harbour Clock",
                                "author": "Lee Shore",
                                "language": "en",
                            }
                        )
                        if case.design != "preserve":
                            payload.update(mode="apply_template", template=case.design)
                    else:
                        payload["toc"] = "preserve"
                start = time.perf_counter()
                post(stage, json=payload, headers={"Idempotency-Key": stage})
                events = get(
                    job + "/events", headers={"Last-Event-ID": str(cursor)}
                ).text
                states = [
                    json.loads(line[6:])
                    for line in events.splitlines()
                    if line.startswith("data: ")
                ]
                require(
                    states and states[-1]["state"] == terminal,
                    f"{case.name} {stage} failed: {states[-1]['state'] if states else 'empty'}",
                )
                require(
                    [s["sequence"] for s in states]
                    == list(range(cursor + 1, cursor + 1 + len(states))),
                    "Event gap",
                )
                cursor = states[-1]["sequence"]
                timing[stage] = round(time.perf_counter() - start, 3)
            files = {}
            for kind in ("epub", "report"):
                ticket = post(job + "/ticket", json={"kind": kind, "revision": 1})
                files[kind] = get(
                    "download/" + key,
                    params={"kind": kind},
                    headers={"Authorization": "Bearer " + ticket["token"]},
                ).content
            elapsed = time.perf_counter() - started
            require(
                key.encode() not in files["report"],
                "Private job identifier in QA report",
            )
            qa = json.loads(files["report"])
            require(
                qa["version"] == ("2.0" if case.name == "repair2" else "3.0"),
                "EPUB version changed",
            )
            (folder / (case.name + ".epub")).write_bytes(files["epub"])
            save(folder / (case.name + ".qa.json"), qa)
            require(
                qa["epubcheck"] == "passed"
                and qa["checks"][-1]["passed"]
                and qa["inputFormat"] == case.route,
                "Final QA failed",
            )
            require(qa["sha256"] == fingerprint(files["epub"]), "Download integrity")
            require(bool(qa["repairs"]) == case.repair, "Unexpected repair status")
            if case.route == "epub" and not case.repair:
                require(files["epub"] == source, "Unexpected change to valid EPUB")
            require(case.path.read_bytes() == source, "Source changed")
            return {
                "id": case.name,
                "route": case.route,
                "inputBytes": len(source),
                "inputSha256": fingerprint(source),
                "outputBytes": len(files["epub"]),
                "outputSha256": qa["sha256"],
                "seconds": round(elapsed, 3),
                "stageSeconds": timing,
                "validator": qa["checks"][-1]["checker"],
                "repairs": qa["repairs"],
            }
        finally:
            client.delete("/api/session/" + key).raise_for_status()
            require(client.get("/api/" + job).status_code == 410, "Revocation failed")


def monitor(stop, owner, root, db, peak):
    while not stop.is_set():
        rss = 0
        for child in owner.children(recursive=True):
            try:
                rss += child.memory_info().rss
            except psutil.NoSuchProcess:
                pass
        size = 0
        for path in (root / "jobs").rglob("*"):
            try:
                size += path.stat().st_size
            except FileNotFoundError:
                pass
        peak["rssBytes"] = max(peak["rssBytes"], rss)
        peak["scratchBytes"] = max(peak["scratchBytes"], size)
        peak["waiting"] = max(peak["waiting"], db.llen("rq:queue:bookhiiv-standard"))
        peak["samples"] += 1
        stop.wait(0.2)


def measure(batch, origin, cert, folder, root, url):
    peak = {"rssBytes": 0, "scratchBytes": 0, "waiting": 0, "samples": 0}
    stop = Event()
    with ThreadPoolExecutor(max_workers=len(batch) + 1) as pool:
        sampler = pool.submit(
            monitor, stop, psutil.Process(), root, Redis.from_url(url), peak
        )
        started = time.perf_counter()
        try:
            tasks = [
                pool.submit(exercise, case, origin, cert, folder) for case in batch
            ]
            results = [task.result() for task in tasks]
        finally:
            stop.set()
            sampler.result()
    elapsed = time.perf_counter() - started
    require(not list((root / "jobs").iterdir()), "Scratch not purged")
    require(
        peak["samples"] and peak["scratchBytes"] and peak["rssBytes"],
        "Missing resource samples",
    )
    return {
        "concurrency": len(batch),
        "seconds": round(elapsed, 3),
        "jobsPerMinute": round(60 * len(batch) / elapsed, 3),
        "peak": peak,
        "jobs": results,
    }


def run():
    # Restrict this disposable process and its descendants, never a running service.
    proc = psutil.Process()
    affinity = proc.cpu_affinity()
    require(len(affinity) >= 4, "Four logical processors required")
    proc.cpu_affinity(affinity[:4])
    os.environ["BOOKHIIV_QUEUE_LIMIT"] = "4"
    os.environ["BOOKHIIV_MIN_FREE"] = "8589934592"
    folder = ROOT / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    batches = fixtures(folder / "inputs")
    data = {
        "environment": "private Windows staging",
        "publicAdmission": False,
        "versions": {
            "python": platform.python_version(),
            "os": platform.platform(),
            "caddy": subprocess.check_output(["caddy", "version"], text=True).split()[
                0
            ],
            **{
                p: version(p)
                for p in ("ebooklib", "playwright", "rq", "python-docx", "psutil")
            },
        },
        "logicalCpu": psutil.cpu_count(),
        "affinity": proc.cpu_affinity(),
        "queueLimit": 4,
        "minFreeBytes": 8589934592,
        "physicalMemoryBytes": psutil.virtual_memory().total,
        "workers": 1,
        "batches": [],
    }
    print(folder, flush=True)
    with service(staging=True) as (origin, _, cert, root, url):
        from .qualify_staging import isolation

        print("Checking isolated runtime and EPUBCheck", flush=True)
        started = time.perf_counter()
        parts = isolation(root)
        data["sandboxPreflightSeconds"] = round(time.perf_counter() - started, 3)
        parts["launchAndTeardown"] = round(
            data["sandboxPreflightSeconds"] - sum(parts.values()), 3
        )
        data["sandboxBreakdownSeconds"] = parts
        print("Sandbox ready", data["sandboxPreflightSeconds"], flush=True)
        data["versions"]["redis"] = Redis.from_url(url).info("server")["redis_version"]
        uploads = 0
        data["cooldownSeconds"] = 0
        for batch in batches:
            # One loopback IP has 12 uploads per 60-second admission window.
            if uploads + len(batch) > 12:
                print("Waiting for staging upload budget", flush=True)
                time.sleep(61)
                data["cooldownSeconds"] += 61
                uploads = 0
            measured = measure(batch, origin, cert, folder, root, url)
            uploads += len(batch)
            data["batches"].append(measured)
            save(folder / "load.json", data)
            print([case.name for case in batch], measured["seconds"], flush=True)
    proc.cpu_affinity(affinity)
    from .production_reader import review

    save(
        folder / "readers.json",
        review(folder, [case for batch in batches for case in batch]),
    )
    write_summary(folder)
    return folder


if __name__ == "__main__":
    run()
