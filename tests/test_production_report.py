import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from examples.production_report import MATRIX, latency, summarize, write_summary


class ProductionReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.checks = {}
        batches = []
        for group in MATRIX:
            jobs = []
            for name in group:
                raw = b"sample"
                sha = hashlib.sha256(raw).hexdigest()
                route = (
                    "epub"
                    if name.startswith(("native", "repair", "repeat", "large-epub"))
                    else "docx"
                )
                repairs = ["repair"] if name.startswith("repair") else []
                (self.folder / (name + ".epub")).write_bytes(raw)
                self.save(
                    name + ".qa.json",
                    {
                        "inputFormat": route,
                        "epubcheck": "passed",
                        "sha256": sha,
                        "checks": [{"passed": True}],
                        "repairs": repairs,
                    },
                )
                page = {"visible": True, "fits": True, "width": 300, "css": True}
                self.checks[name] = {
                    "sections": 3,
                    "blocks": 12,
                    "views": {
                        w: {"first": page.copy(), "last": page.copy()}
                        for w in ("390", "768")
                    },
                }
                jobs.append(
                    {
                        "id": name,
                        "route": route,
                        "repairs": repairs,
                        "seconds": 2,
                        "stageSeconds": {"analyze": 0.5, "convert": 1},
                        "outputBytes": len(raw),
                        "outputSha256": sha,
                    }
                )
            mixed = len({j["route"] for j in jobs}) > 1
            batches.append(
                {
                    "jobs": jobs,
                    "concurrency": len(group),
                    "seconds": 10,
                    "peak": {
                        "samples": 3,
                        "rssBytes": 500 if mixed else 100,
                        "scratchBytes": 10,
                        "waiting": 1,
                    },
                }
            )
        self.save(
            "load.json",
            {"batches": batches, "cooldownSeconds": 61, "sandboxPreflightSeconds": 123},
        )
        self.save("readers.json", {"checks": self.checks})

    def save(self, name, data):
        (self.folder / name).write_text(json.dumps(data), encoding="utf8")

    def test_attribution(self):
        report = json.loads(write_summary(self.folder).read_text())
        self.assertEqual(report["activeBatchSeconds"], 60)
        self.assertEqual(report["sandboxPreflightSeconds"], 123)
        self.assertEqual(report["routes"]["epub"]["repairs"], 2)
        for route in report["routes"].values():
            self.assertEqual(route["jobs"], 9)
            dedicated = route["dedicatedBatches"]
            self.assertEqual(dedicated["jobs"], 5)
            self.assertEqual(dedicated["peak"]["rssBytes"], 100)
            self.assertEqual(dedicated["jobsPerActiveMinute"], 15)
            self.assertIsNone(dedicated["estimatedUsdPerJob"])
        priced = summarize(self.folder, 3.6, 1)
        self.assertAlmostEqual(
            priced["routes"]["docx"]["dedicatedBatches"]["estimatedUsdPerJob"],
            0.004000006,
            places=10,
        )

    def test_missing_view(self):
        del self.checks["repair2"]["views"]["390"]
        self.save("readers.json", {"checks": self.checks})
        with self.assertRaisesRegex(ValueError, "repair2"):
            summarize(self.folder)

    def test_preflight_breakdown(self):
        load = json.loads((self.folder / "load.json").read_text())
        times = {
            "importsAndCanaries": 80,
            "buildAndRemainingImports": 23,
            "epubcheck": 10,
            "launchAndTeardown": 10,
        }
        load["sandboxBreakdownSeconds"] = times
        self.save("load.json", load)
        self.assertEqual(summarize(self.folder)["sandboxBreakdownSeconds"], times)
        for invalid in (-1, 2, float("nan")):
            times["launchAndTeardown"] = invalid
            self.save("load.json", load)
            with self.assertRaisesRegex(ValueError, "preflight"):
                summarize(self.folder)

    def test_clipped_page(self):
        self.checks["modern"]["views"]["768"]["last"]["fits"] = False
        self.save("readers.json", {"checks": self.checks})
        with self.assertRaisesRegex(ValueError, "modern"):
            summarize(self.folder)

    def test_changed_download(self):
        (self.folder / "classic.epub").write_bytes(b"change")
        with self.assertRaisesRegex(ValueError, "classic"):
            summarize(self.folder)

    def test_missing_batch(self):
        self.save("load.json", {"batches": []})
        with self.assertRaisesRegex(ValueError, "matrix"):
            summarize(self.folder)

    def test_rates(self):
        for rate in (None, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                summarize(self.folder, 1, rate)

    def test_nearest_rank(self):
        self.assertEqual(latency(range(100, 0, -1)), {"p50": 50, "p95": 95, "p99": 99})
