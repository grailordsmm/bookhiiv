"""Summarize one complete private Phase 14 run without starting services."""

import argparse
import hashlib
import json
import math
from pathlib import Path

DESIGNS = ("classic", "modern", "elegant", "preserve")
MATRIX = [
    ["classic"],
    ["native3"],
    ["modern", "repair2", "preserve", "repair3"],
    ["large-docx", "large-epub", "elegant", "repeat3"],
    ["word-" + design for design in DESIGNS],
    [f"native-{i}" for i in range(4)],
]


def latency(values):
    ordered = sorted(values)
    if any(not math.isfinite(v) or v < 0 for v in ordered):
        raise ValueError("Invalid duration")
    return {
        f"p{p}": ordered[math.ceil(len(ordered) * p / 100) - 1] for p in (50, 95, 99)
    }


def reader_passed(check):
    views = check["views"]
    return (
        check["sections"] > 0
        and check["blocks"] >= check["sections"]
        and set(views) == {"390", "768"}
        and all(
            page["visible"]
            and page["fits"]
            and page["width"] > 0
            and (check["sections"] == 1 or page["css"])
            for view in views.values()
            for page in (view["first"], view["last"])
        )
    )


def summarize(folder, hourly=None, per_gb=None):
    def read(name):
        return json.loads((folder / name).read_text(encoding="utf8"))

    if (hourly is None) != (per_gb is None) or any(
        x is not None and (not math.isfinite(x) or x < 0) for x in (hourly, per_gb)
    ):
        raise ValueError("Supply both finite nonnegative rates or neither")
    load = read("load.json")
    parts = load.get("sandboxBreakdownSeconds")
    # Runs before the startup optimization recorded only the total.
    if parts is not None and (
        set(parts)
        != {
            "importsAndCanaries",
            "buildAndRemainingImports",
            "epubcheck",
            "launchAndTeardown",
        }
        or any(not math.isfinite(v) or v < 0 for v in parts.values())
        or not math.isclose(
            sum(parts.values()), load["sandboxPreflightSeconds"], abs_tol=0.001
        )
    ):
        raise ValueError("Invalid sandbox preflight measurements")
    batches = load["batches"]
    checks = read("readers.json")["checks"]
    ids = [[j["id"] for j in b["jobs"]] for b in batches]
    if ids != MATRIX or set(checks) != {i for group in MATRIX for i in group}:
        raise ValueError("Incomplete fixture or reader matrix")
    routes = {}
    for batch in batches:
        jobs = batch["jobs"]
        seconds = batch["seconds"]
        if (
            batch["concurrency"] != len(jobs)
            or not math.isfinite(seconds)
            or seconds <= 0
            or batch["peak"]["samples"] < 1
        ):
            raise ValueError("Invalid batch measurements")
        for job in jobs:
            name = job["id"]
            route = (
                "docx"
                if name in DESIGNS or name.startswith(("word-", "large-docx"))
                else "epub"
            )
            qa = read(name + ".qa.json")
            raw = (folder / (name + ".epub")).read_bytes()
            if (
                job["route"] != route
                or qa["inputFormat"] != route
                or qa["epubcheck"] != "passed"
                or not qa["checks"][-1]["passed"]
                or len(raw) != job["outputBytes"]
                or not hashlib.sha256(raw).hexdigest()
                == qa["sha256"]
                == job["outputSha256"]
                or bool(qa["repairs"]) != name.startswith("repair")
                or qa["repairs"] != job["repairs"]
                or not reader_passed(checks[name])
            ):
                raise ValueError(f"Evidence mismatch for {name}")
            routes.setdefault(route, []).append(job)

    report = {
        "publicAdmission": False,
        "sandboxPreflightSeconds": load.get("sandboxPreflightSeconds"),
        "sandboxBreakdownSeconds": parts,
        "cooldownSeconds": load.get("cooldownSeconds", 0),
        "activeBatchSeconds": sum(b["seconds"] for b in batches),
        "ratesUsd": None if hourly is None else {"hostHour": hourly, "epubGB": per_gb},
        "routes": {},
    }
    for route, jobs in routes.items():
        # Mixed batches cannot attribute process-tree memory to a single route.
        dedicated = [b for b in batches if all(j["route"] == route for j in b["jobs"])]
        count = sum(len(b["jobs"]) for b in dedicated)
        seconds = sum(b["seconds"] for b in dedicated)
        size = sum(j["outputBytes"] for b in dedicated for j in b["jobs"])
        report["routes"][route] = {
            "jobs": len(jobs),
            "repairs": sum(bool(j["repairs"]) for j in jobs),
            "latencySeconds": latency([j["seconds"] for j in jobs]),
            "stageSeconds": {
                s: latency([j["stageSeconds"][s] for j in jobs])
                for s in ("analyze", "convert")
            },
            "dedicatedBatches": {
                "jobs": count,
                "jobsPerActiveMinute": round(count * 60 / seconds, 3),
                "peak": {
                    k: max(b["peak"][k] for b in dedicated)
                    for k in ("rssBytes", "scratchBytes", "waiting")
                },
                "estimatedUsdPerJob": None
                if hourly is None
                else (hourly * seconds / 3600 + per_gb * size / 1e9) / count,
            },
        }
    return report


def write_summary(folder, hourly=None, per_gb=None):
    report = summarize(folder, hourly, per_gb)
    path = folder / "summary.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--host-usd-hour", type=float)
    parser.add_argument("--epub-usd-gb", type=float)
    args = parser.parse_args()
    print(write_summary(args.folder, args.host_usd_hour, args.epub_usd_gb))
