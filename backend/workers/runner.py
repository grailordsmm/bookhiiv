"""RQ supervisor. Never trust a delivery to own a revision without its live lease."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
from redis.exceptions import RedisError
from rq import SimpleWorker
from rq.serializers import JSONSerializer

from .. import reasons
from ..jobs.store import (
    NEXT,
    Problem,
    Store,
    digest,
    error,
    stop_process,
    token,
    transition,
)


def owns(j, revision, task, lease):
    return bool(
        j
        and j["revision"] == revision
        and j["task"] == task
        and j["lease"] == lease
        and j["state"] in NEXT
        and j["deadline"] > time.time()
    )


def failure(work):
    """Read the worker's reason code. Nothing else from the worker is repeated."""
    try:
        with (work / "failure.json").open("rb") as f:
            return json.loads(f.read(200))["code"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def complete(j, work, code):
    if code:
        if code == 10 and (j.get("config") or {}).get("autoRepair"):
            j["error"] = error(
                "invalid_input",
                "We couldn’t safely fix this file. Please upload a corrected copy.",
                j["state"],
                False,
            )
            transition(j, "failed")
        elif code == 10 and j["state"] in ("validating_epub", "repairing"):
            j["repairReview"] = True
            j["warnings"] = [
                {
                    "code": "epub_review",
                    "message": "EPUBCheck could not approve this revision. Review the repair setting or upload a corrected file.",
                }
            ]
            transition(j, "awaiting_configuration")
        else:
            j["error"] = error(
                "invalid_input" if code == 11 else "conversion_failed",
                reasons.message(failure(work))
                if code == 11
                else "Something went wrong on our side. Try again in a moment.",
                j["state"],
                code != 11,
            )
            j["adjustable"] = j["action"] == "convert" and (
                j["format"] != "epub"
                or (j.get("config") or {}).get("mode") == "apply_template"
            )
            transition(j, "failed")
    elif j["action"] == "analyze" and j["state"] == "analyzing":
        info = json.loads((work / "analysis.json").read_bytes())
        baseline = work / "book.json"
        trimmed = work / "book-trimmed.json"
        j.update(
            baseline=work.name,
            analysisHash=digest((work / "analysis.json").read_bytes()),
            warnings=info["warnings"],
            modelHash=digest(baseline.read_bytes()) if baseline.exists() else None,
            trimmedHash=digest(trimmed.read_bytes()) if trimmed.exists() else None,
        )
        transition(j, "awaiting_configuration")
    elif j["action"] == "convert" and j["state"] == "quality_checking":
        report = json.loads((work / "report.json").read_bytes())
        if (
            report["sha256"] != digest((work / "book.epub").read_bytes())
            or report["revision"] != j["revision"]
            or report["epubcheck"] != "passed"
            or not (work / "preview.html").is_file()
        ):
            raise ValueError("Invalid publication")
        j.update(
            published=work.name,
            warnings=[
                w if isinstance(w, dict) else {"code": "layout", "message": w}
                for w in report.get("warnings", [])
            ],
            artifacts=[
                {
                    "kind": kind,
                    "sizeBytes": (work / name).stat().st_size,
                    "revision": j["revision"],
                }
                for kind, name in (("epub", "book.epub"), ("report", "report.json"))
            ],
        )
        transition(j, "ready")
    else:
        raise ValueError("Unexpected terminal stage")
    j.update(task=None, lease=None, process=None)


def execute(key, revision, task):
    store = Store()
    lease = token()
    work = store.root / key / lease
    proc = None
    retained = False
    with store.lock(key):
        j = store.load(key)
        if not owns(j, revision, task, None):
            return
        j.update(lease=lease, heartbeat=time.time())
        store.save(j)
    try:
        with store.lock(key):
            j = store.load(key)
            if not owns(j, revision, task, lease):
                return
            work.mkdir()
            (work / "input.json").write_text(
                json.dumps(
                    {
                        k: j.get(k)
                        for k in (
                            "format",
                            "revision",
                            "action",
                            "config",
                            "covers",
                            "checksum",
                            "baseline",
                            "modelHash",
                            "trimmedHash",
                            "language",
                        )
                    }
                ),
                encoding="utf8",
            )
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in (
                    "PATH",
                    "SYSTEMROOT",
                    "WINDIR",
                    "USERPROFILE",
                    "HOME",
                    "JAVA_HOME",
                    "EPUBCHECK_JAR",
                    "BOOKHIIV_TESSDATA",
                    "BOOKHIIV_DOCLING_ARTIFACTS",
                    "HF_HUB_OFFLINE",
                    "LANG",
                    "LOCALAPPDATA",
                    "APPDATA",
                )
            }
            env.update(TEMP=str(work), TMP=str(work), TMPDIR=str(work), PYTHONUTF8="1")
            command = [sys.executable, "-m", "backend.workers.engine", str(work)]
            if os.getenv("BOOKHIIV_PROFILE") == "staging":
                command = [
                    sys.executable,
                    "-m",
                    "backend.workers.windows",
                    str(work),
                    os.environ["BOOKHIIV_RUNTIME"],
                ]
            with (work / "progress").open("wb") as log:
                proc = subprocess.Popen(
                    command,
                    cwd=Path(__file__).resolve().parents[2],
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.DEVNULL,
                )
            j["process"] = [proc.pid, psutil.Process(proc.pid).create_time()]
            store.save(j)
        started = time.monotonic()
        consumed = 0
        while True:
            time.sleep(0.15)
            with store.lock(key):
                j = store.load(key)
                if not owns(j, revision, task, lease):
                    return
                if time.monotonic() - started > 300:
                    j["error"] = error(
                        "timeout",
                        "This file took too long to convert. Try again, or split it into smaller parts.",
                        j["state"],
                        True,
                    )
                    store.interrupt(j, "failed")
                    return
                code = proc.poll()
                steps = (work / "progress").read_text(encoding="utf8").splitlines()
                for step in steps[consumed:]:
                    if step not in NEXT[j["state"]]:
                        raise ValueError("Invalid transition")
                    transition(j, step)
                    consumed += 1
                j["heartbeat"] = time.time()
                if code is not None:
                    (work / "input.json").unlink()
                    complete(j, work, code)
                    store.save(j)
                    retained = code == 0
                    if code == 11 and j["action"] == "analyze":
                        (work.parent / ("source." + j["format"])).unlink(
                            missing_ok=True
                        )
                    return
                store.save(j)
    except (OSError, ValueError, KeyError, psutil.Error, subprocess.SubprocessError):
        with store.lock(key):
            j = store.load(key)
            if owns(j, revision, task, lease):
                j["error"] = error(
                    "worker_failed",
                    "Something went wrong on our side. Try again in a moment.",
                    j["state"],
                    True,
                )
                store.interrupt(j, "failed")
    finally:
        if proc and proc.poll() is None:
            try:
                stop_process(
                    {"process": [proc.pid, psutil.Process(proc.pid).create_time()]}
                )
            except psutil.NoSuchProcess:
                pass
        if not retained:
            store.purge(work)


def main():
    store = Store()
    if sys.argv[1:] == ["cleanup"]:
        while True:
            try:
                store.sweep()
                store.db.set("bh:cleanup", "ok", ex=12)
            except (RedisError, OSError, Problem):
                print("Cleanup unavailable. Retrying.", file=sys.stderr)
            time.sleep(2)
    elif sys.argv[1:] in (["standard"], ["heavy"]):
        if os.getenv("BOOKHIIV_PROFILE") == "staging":
            from .health import heartbeat

            if sys.argv[1] != "standard":
                sys.exit("Heavy routes disabled on staging")
            heartbeat(store)
        SimpleWorker(
            [store.queue(sys.argv[1] == "heavy")],
            connection=store.db,
            serializer=JSONSerializer,
            log_job_description=False,
            worker_ttl=17,
        ).work()
    else:
        sys.exit("Expected standard, heavy or cleanup")


if __name__ == "__main__":
    main()
